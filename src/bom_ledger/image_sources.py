"""取商品图存进本机目录：立创按 C 编号，淘宝按商品与款式（docs/superpowers/specs/2026-12-27-product-images-design.md §3.2、§3.3）。

不连接 InvenTree。取图的结果有三种：图片的路径；None 是明确没有图；Unavailable 是没取到，下次再试，不能当作没有图。
"""

import csv
import io
import time
from pathlib import Path

import requests
from PIL import Image

from bom_ledger.eda_search import USER_AGENT
from bom_ledger.taobao_orders import TaobaoLine

PHONE = "https://so.szlcsc.com/phone/p/product/search"
SITE = "https://so.szlcsc.com/query/product"
INTERNATIONAL = "https://wmsc.lcsc.com/ftps/wm/product/detail"
INTERVAL = 1.0
# 立创国内站的图会间歇超时，多在十几秒内恢复（spec §2.2）
RETRY_WAITS = (2, 5, 10)
# 国内站网页用的接口查十几到三十次后返回 411，过几分钟恢复（spec §2.1）
LIMITED = 411
LIMIT_WAIT = 130
TIMEOUT = 15
MAX_FAILURES = 5
SUFFIXES = {"JPEG": ".jpg", "MPO": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}
# 立创图片的文件名结尾，与两个站的域名一致
SZLCSC, LCSC = "_szlcsc", "_lcsc"
INDEX = "index.csv"
INDEX_COLUMNS = ["文件", "商品 ID", "型号款式", "原地址"]


class Unavailable(Exception):
    """重试后仍没有取到。"""


class _Limited(ValueError):
    """查得太多，网站要求过一会再查。"""


class _Pace:
    """几个查询接口共用：每两次请求（重试也算）至少隔 INTERVAL 秒。"""

    def __init__(self):
        self._next = 0.0

    def wait(self) -> None:
        wait = self._next - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._next = time.monotonic() + INTERVAL


class _Site:
    """一个来源的请求：失败时重试，连续几次都失败后本次运行不再请求它。"""

    def __init__(self, pace: _Pace | None = None):
        self._pace = pace
        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        self._failures = 0

    @property
    def stopped(self) -> bool:
        return self._failures >= MAX_FAILURES

    def picture(self, url: str) -> tuple[str, bytes] | None:
        """下载图片，返回扩展名与内容；图片已被删去（404）时返回 None。"""
        return self.fetch(url, _picture, deleted=True)

    def fetch(self, url: str, read, method: str = "GET", deleted: bool = False, **request):
        """返回 read(响应)。只有下载图片时 404 表示已删去，返回 None；查询接口返回 404 是接口变了，算没取到。

        read 抛出 ValueError 等表示内容不对，与断网一样重试。"""
        if self.stopped:
            raise Unavailable(url)
        for wait in (*RETRY_WAITS, None):
            if self._pace:
                self._pace.wait()
            try:
                response = self._session.request(method, url, timeout=TIMEOUT, **request)
                if deleted and response.status_code == 404:
                    result = None
                else:
                    response.raise_for_status()
                    result = read(response)
                self._failures = 0
                return result
            except _Limited:
                if wait is None:
                    # 等了几次仍被限流，不让后面的每个零件再等一遍
                    self._failures = MAX_FAILURES
                pause = LIMIT_WAIT
            except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
                pause = wait
            if wait is not None:
                time.sleep(pause)
        self._failures += 1
        raise Unavailable(url)


class LcscImages:
    """立创的商品图：国内站的原图，明确没有时用国际站的；已在目录中的不再请求。

    国内站先查手机版接口，它会漏掉一部分缺货的商品，这时再查网页用的接口。文件名标明来自哪个站，如 C1_szlcsc.jpg。
    """

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        pace = _Pace()
        self._phone, self._site, self._international = _Site(pace), _Site(pace), _Site(pace)
        # 图片服务器单独计数：查询一直成功时，它的连续失败才数得出来
        self._domestic_images, self._international_images = _Site(), _Site()

    def __call__(self, c_code: str) -> Path | None:
        for stem in (c_code + SZLCSC, c_code + LCSC):
            for suffix in dict.fromkeys(SUFFIXES.values()):
                if (saved := self.folder / f"{stem}{suffix}").exists():
                    return saved
        on_site = {"keyword": c_code, "currentPage": 1, "pageSize": 10}
        for site, images, url, read, request, ending in (
            (self._phone, self._domestic_images, PHONE, _phone_picture, {"params": {"keyword": c_code}}, SZLCSC),
            (self._site, self._domestic_images, SITE, _site_picture, {"method": "POST", "json": on_site}, SZLCSC),
            (
                self._international,
                self._international_images,
                INTERNATIONAL,
                _international_picture,
                {"params": {"productCode": c_code}},
                LCSC,
            ),
        ):
            if site.stopped or images.stopped:
                raise Unavailable(url)
            picture = site.fetch(url, lambda response, read=read: read(response.json(), c_code), **request)
            if picture and (found := images.picture(picture)):
                return _save(self.folder, c_code + ending, *found)
        return None


class TaobaoImages:
    """淘宝的商品图：目录中 index.csv 已有的，以及给出的订单行中有、目录中还没有的（取用时才下载）。"""

    def __init__(self, folder: Path, lines: list[TaobaoLine]):
        self.folder = Path(folder)
        self._index = self.folder / INDEX
        self._rows: list[dict[str, str]] = []
        if self._index.exists():
            with self._index.open(encoding="utf-8-sig", newline="") as f:
                self._rows = list(csv.DictReader(f))
        self._saved: dict[str, list[str]] = {}
        for row in self._rows:
            # 店家删了图的没有文件
            if row["文件"]:
                self._saved.setdefault(sku_key(row["商品 ID"], row["型号款式"]), []).append(row["文件"])
        # 同一款式买过几次时，各订单中的地址可能不同
        self._lines: dict[str, list[TaobaoLine]] = {}
        for line in lines:
            same = self._lines.setdefault(sku_key(line.item_id, line.style), []) if line.picture else []
            if line.picture not in [other.picture for other in same]:
                same.append(line)
        self._site = _Site()

    def __call__(self, sku: str) -> Path | None:
        # 同一商品有几行时取第一个文件还在的
        for name in self._saved.get(sku, []):
            if (path := self.folder / name).exists():
                return path
        for line in self._lines.get(sku, []):
            if found := self._site.picture(line.picture):
                return self._keep(sku, line, *found)
        return None

    def _keep(self, sku: str, line: TaobaoLine, suffix: str, content: bytes) -> Path:
        # 目录中的也算：上次可能存了图，还没写进索引就中断了
        names = [row["文件"] for row in self._rows] + [p.name for p in self.folder.glob("*")]
        numbers = [int(stem) for name in names if (stem := Path(name).stem).isdigit()]
        path = _save(self.folder, f"{max(numbers, default=-1) + 1:04d}", suffix, content)
        self._add(line, path.name)
        self._saved.setdefault(sku, []).append(path.name)
        return path

    def _add(self, line: TaobaoLine, name: str) -> None:
        entry = dict(zip(INDEX_COLUMNS, (name, line.item_id, line.style, line.picture), strict=True))
        # 没有文件，或文件已丢失的那一行改成新的
        for row in self._rows:
            if (row["商品 ID"], row["型号款式"]) == (line.item_id, line.style) and not self._has_file(row):
                row.update(entry)
                break
        else:
            self._rows.append(entry)
        text = io.StringIO()
        writer = csv.DictWriter(text, INDEX_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(self._rows)
        _write(self._index, text.getvalue().encode())

    def _has_file(self, row: dict[str, str]) -> bool:
        return bool(row["文件"]) and (self.folder / row["文件"]).exists()


def sku_key(item_id: str, style: str) -> str:
    """与淘宝供应商零件的 SKU 相同（taobao_sync.sku_of）。"""
    return (f"{item_id}/{style}" if style else item_id)[:100]


def _phone_picture(payload: dict, c_code: str) -> str | None:
    products = _list(_result(payload)["productList"], null=True)
    return _original(next((product["image"] for product in products if product["code"] == c_code), None))


def _site_picture(payload: dict, c_code: str) -> str | None:
    products = [record["productVO"] for record in _list(_result(payload)["searchResult"]["productRecordList"])]
    return _original(next((product["bigImageUrl"] for product in products if product["productCode"] == c_code), None))


def _original(url: str | None) -> str | None:
    """国内站返回的是 224 像素的图，把地址中的 middle 换成 source 即为原图（spec §2.1）。"""
    return url.replace("/product/middle/", "/product/source/") if url else None


def _international_picture(payload: dict, c_code: str) -> str | None:
    product = _result(payload)
    if product is None:
        return None
    pictures = _list(product["productImages"], null=True)
    return next(iter(pictures), None) if product["productCode"] == c_code else None


def _result(payload: dict) -> dict | None:
    """两个站出错时也返回 200，要看返回中的 code。

    查不到时的样子（2026-12-28 实测）：手机版的 productList 为 null，网页用的接口为空列表，国际站的 result 为 null。
    国际站有商品而没有图的没有遇到过，productImages 为 null 或空列表都算没有图。
    别的样子当作没取到：由调用处取字段时抛出 KeyError、TypeError。
    """
    if payload["code"] == LIMITED:
        raise _Limited(payload.get("msg"))
    if payload["code"] != 200:
        raise ValueError(payload.get("msg"))
    return payload["result"]


def _list(value, null: bool = False) -> list:
    if null and value is None:
        return []
    if not isinstance(value, list):
        raise TypeError(f"不是列表：{value!r}")
    return value


def _picture(response: requests.Response) -> tuple[str, bytes]:
    """核对内容是完整的图片，返回扩展名与原内容；不是图片时抛出 ValueError。"""
    try:
        # verify 查得出缺结尾的 PNG，load 查得出半张 JPEG；verify 之后要重新打开
        with Image.open(io.BytesIO(response.content)) as image:
            image.verify()
        with Image.open(io.BytesIO(response.content)) as image:
            image.load()
            return SUFFIXES[image.format or ""], response.content
    except (OSError, SyntaxError, LookupError, Image.DecompressionBombError) as exc:
        raise ValueError(f"不是图片：{exc}") from None


def _save(folder: Path, stem: str, suffix: str, content: bytes) -> Path:
    path = folder / f"{stem}{suffix}"
    _write(path, content)
    return path


def _write(path: Path, content: bytes) -> None:
    """先写临时文件再改名，中断时不留下半个文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.part")
    temporary.write_bytes(content)
    temporary.replace(path)
