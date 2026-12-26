"""淘宝商品到物料编号的对应表（docs/superpowers/specs/2026-12-24-taobao-orders-design.md §3.2）。

每种「商品 ID + 型号款式」一行，由命令预填、作者核对。商品 ID 与 skuId 以商品链接中的为准：
表格软件会把 12 位以上的纯数字改成科学计数法，保存后就丢失精度，这两列因此只供查看，每次运行时重写。
"""

import csv
import io
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from bom_ledger.eda_search import Candidate
from bom_ledger.taobao_orders import CLOSED, REFUNDED, TOP_UP, TaobaoLine, TaobaoOrder, item_id_of, sku_id_of

BOOK, SKIP = "入账", "跳过"
EXACT, SEVERAL, PREFIX, NOT_FOUND, NO_MODEL, FAILED = (
    "完全一致",
    "多个候选",
    "只对上前缀",
    "查不到",
    "没有型号",
    "查询失败",
)
DETAIL_COLUMNS = ["型号", "品牌", "封装", "分类", "描述"]
# 作者填写或确认的列在前，核对时不用来回滚动
AUTHOR_COLUMNS = ["处理", "编号", "每件个数", "库位", *DETAIL_COLUMNS]
COLUMNS = [*AUTHOR_COLUMNS, "匹配", "候选", "购买", "店铺名称", "商品名称", "型号款式", "商品链接", "商品 ID", "skuId"]
IPN = re.compile(r"^(C\d+|TB-\d+(-(SKU|SUB)-\d+)?)$")

# 封装、接口、线规等看起来像型号的词
_NOT_MODEL = re.compile(
    r"^(SOT|SOP|SOIC|SO-?\d|QFN|DFN|WSON|LGA|LQFP|LQPF|QFP|MSOP|TSSOP|VSSOP|SSOP|WLCSP|TSOT|SMD|USON|UFDFN|VQFN|WQFN|XQFN|TDFN|TQFN|TSOP|ESOP"
    r"|TO-?\d{2,3}(-|$)|SC-?(70|89)|DIP|FFC|FPC|X[57]R|BLE|WI-?FI|USB|M\.2|IP6\d(?!\d)|[PSXZG]H\d\.\d|\d+AWG|(\d+P){2,}|\d+/)",
    re.IGNORECASE,
)
_UNIT = re.compile(
    r"^[\d./x*-]+(V|A|MA|MAH|UF|NF|PF|UH|NH|HZ|KHZ|MHZ|GHZ|W|PIN|P|K|KB|MB|GB|GBIT|MM|CM|DB|KG|G|MT|BIT|D)?$",
    re.IGNORECASE,
)
# 标题常写主控芯片的型号，查到的可能是芯片而不是这块板子，要看立创的分类
_BOARD = re.compile(r"模块|开发板|小系统|核心板|扩展板|转接|屏")
_BOARD_CATEGORY = re.compile(r"模块|开发板|树莓派|显示屏|评估板")
_PACK = re.compile(r"(?<![\d满])(\d+)\s*(?:个|只|条|颗|片|粒|枚|套|pcs)", re.IGNORECASE)

Search = Callable[[str], list[Candidate] | None]


@dataclass(frozen=True)
class MapResult:
    total: int
    added: int
    pending: int


def model_words(title: str, style: str) -> list[str]:
    """标题与款式中像型号的词，款式在前，最多 3 个。"""
    words = []
    for text in (style, title):
        for word in re.findall(r"(?<![A-Za-z0-9])[A-Z0-9][A-Za-z0-9]*(?:[-./,+][A-Za-z0-9.]+)*", text):
            word = word.rstrip(".")
            if (
                len(word) >= 5
                and re.search(r"[A-Z]", word)
                and re.search(r"\d", word)
                and not _NOT_MODEL.match(word)
                and not _UNIT.match(word)
            ):
                words.append(word)
    return list(dict.fromkeys(words))[:3]


def pack_size(title: str, style: str) -> str:
    """每件个数：款式与标题中「100个」这类写法；没有时为 1，出现不同的数时留空由作者填。"""
    sizes = set(_PACK.findall(style)) | set(_PACK.findall(title))
    return sizes.pop() if len(sizes) == 1 else "" if sizes else "1"


def _normalize(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def match(title: str, style: str, search: Search) -> tuple[str, list[Candidate]]:
    """返回 (匹配, 候选)；匹配为「完全一致」时候选只有一个，可以预填。"""
    words = model_words(title, style)
    if not words:
        return NO_MODEL, []
    similar: list[Candidate] = []
    for word in words:
        found = search(word)
        if found is None:
            return FAILED, []
        exact = [c for c in found if _normalize(c.model) == _normalize(word)]
        if exact:
            if _BOARD.search(f"{title} {style}"):
                boards = [c for c in exact if _BOARD_CATEGORY.search(c.category)]
                if not boards:
                    return SEVERAL, exact
                exact = boards
            if len(exact) > 1:
                named = [c for c in exact if _brand_in(c.brand, f"{title} {style}")]
                exact = named if len(named) == 1 else exact
            return (EXACT if len(exact) == 1 else SEVERAL), exact
        similar = similar or [c for c in found if _normalize(c.model).startswith(_normalize(word))]
    return (PREFIX, similar) if similar else (NOT_FOUND, [])


def _brand_in(brand: str, text: str) -> bool:
    """品牌写成「UMW(友台半导体)」，标题里出现其中任一种写法即可。"""
    names = [name.strip() for name in re.split(r"[()（）/]", brand) if len(name.strip()) >= 2]
    return any(re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text, re.IGNORECASE) for name in names)


def read_map(path: Path) -> list[dict[str, str]]:
    """表格软件另存的 CSV 可能是 GBK 编码，也能读。"""
    data = Path(path).read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("gb18030")
        except UnicodeDecodeError:
            raise ValueError(f"{path}：不是 UTF-8 或 GBK 编码的 CSV") from None
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows or [cell.strip() for cell in rows[0]] != COLUMNS:
        raise ValueError(f"{path}：表头与对应表的列不一致，不要增删或移动列")
    result = []
    for number, cells in enumerate(rows[1:], 2):
        if not any(cell.strip() for cell in cells):
            continue
        row = {name: " ".join(cells[i].split()) if i < len(cells) else "" for i, name in enumerate(COLUMNS)}
        item_id = item_id_of(row["商品链接"])
        if item_id is None:
            raise ValueError(f"{path}：第 {number} 行的商品链接「{row['商品链接']}」中没有商品 ID")
        result.append(row | {"商品 ID": item_id, "skuId": sku_id_of(row["商品链接"])})
    return result


def update_map(path: Path, orders: list[TaobaoOrder], search: Search) -> MapResult:
    """追加新商品并更新「购买」，作者填过的列不变；编号填 TB 的按商品与款式编号（见 _number_tb）。

    退款成功的行不算购买；全部退款的商品不进表。

    查询失败的行在下次运行时重查。
    """
    path = Path(path)
    rows = read_map(path) if path.exists() else []
    known = {(row["商品 ID"], row["型号款式"]): row for row in rows}
    bought: dict[tuple[str, str], list[tuple[TaobaoOrder, TaobaoLine]]] = defaultdict(list)
    for order in orders:
        if order.status not in (*CLOSED, TOP_UP):
            for line in (line for line in order.lines if line.refund != REFUNDED):
                bought[line.key].append((order, line))
    new = []
    for key, purchases in bought.items():
        order, line = max(purchases, key=lambda p: p[0].ordered_at)
        row = known.get(key)
        if row is None:
            row = {name: "" for name in COLUMNS} | {
                "每件个数": pack_size(line.title, line.style),
                "店铺名称": order.shop,
                "商品名称": line.title,
                "型号款式": line.style,
                "商品链接": line.link,
                "商品 ID": line.item_id,
                "skuId": line.sku_id,
                "匹配": FAILED,
            }
            new.append(row)
        if row["匹配"] == FAILED and row["处理"] != SKIP:
            _fill_match(row, *match(line.title, line.style, search))
        latest = next(
            (li for _, li in sorted(purchases, key=lambda p: p[0].ordered_at, reverse=True) if li.sku_id), line
        )
        if latest.sku_id or not row["skuId"]:
            row |= {"商品链接": latest.link, "skuId": latest.sku_id}
        first = min(o.ordered_at for o, _ in purchases)
        row["购买"] = (
            f"{len({o.order_no for o, _ in purchases})} 单 {sum(li.quantity for _, li in purchases)} 件，{first[:10]} 至 {order.ordered_at[:10]}"
        )
    rows += sorted(new, key=lambda row: (row["店铺名称"], row["匹配"], row["商品名称"]))
    _number_tb(
        rows, {key: min((o.ordered_at, li.sub_order_no) for o, li in purchases)[1] for key, purchases in bought.items()}
    )
    write_map(path, rows)
    return MapResult(total=len(rows), added=len(new), pending=sum(not decided(row) for row in rows))


def decided(row: dict[str, str]) -> bool:
    """已核对完：跳过，或入账且编号、每件个数都有效。"""
    return row["处理"] == SKIP or (
        row["处理"] == BOOK and bool(IPN.match(row["编号"])) and row["每件个数"].isdigit() and int(row["每件个数"]) > 0
    )


def part_details(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    """入账的编号到型号、品牌等。同一编号有几行时每列取靠前的非空值：作者往往只填其中一行。"""
    details: dict[str, dict[str, str]] = {}
    for row in rows:
        if row["处理"] == BOOK and decided(row):
            part = details.setdefault(row["编号"], dict.fromkeys(DETAIL_COLUMNS, ""))
            part.update({name: row[name] for name in DETAIL_COLUMNS if not part[name]})
    return details


def _fill_match(row: dict[str, str], result: str, candidates: list[Candidate]) -> None:
    row["匹配"] = result
    row["候选"] = "；".join(f"{c.c_code} {c.brand} {c.model}" for c in candidates[:5])
    if result == EXACT and not row["编号"]:
        c = candidates[0]
        found = {
            "编号": c.c_code,
            "型号": c.model,
            "品牌": c.brand,
            "封装": c.package,
            "分类": c.category,
            "描述": c.name,
        }
        # 查询失败后重查时，作者可能已经填了一部分，只填空着的列
        row |= {name: value for name, value in found.items() if not row[name]}


def _number_tb(rows: list[dict[str, str]], sub_orders: dict[tuple[str, str], str]) -> None:
    """编号只由商品与款式决定，与行的顺序无关：没有款式时为 TB-<商品 ID>，有款式时为 TB-<商品 ID>-SKU-<skuId>。

    已下架的商品没有 skuId，改用首次购买的子订单号，写成 TB-<商品 ID>-SUB-<子订单号>；手工加的行两者都没有时保留 TB。
    """
    for row in rows:
        if row["编号"].upper() == "TB":
            sub_order = sub_orders.get((row["商品 ID"], row["型号款式"]))
            if not row["型号款式"]:
                row["编号"] = f"TB-{row['商品 ID']}"
            elif row["skuId"]:
                row["编号"] = f"TB-{row['商品 ID']}-SKU-{row['skuId']}"
            elif sub_order:
                row["编号"] = f"TB-{row['商品 ID']}-SUB-{sub_order}"


def write_map(path: Path, rows: list[dict[str, str]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 先写临时文件再替换：中途失败不损坏作者填过的表；带 BOM 时 Excel 才按 UTF-8 打开
    part = path.with_name(path.name + ".part")
    with part.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(COLUMNS)
        writer.writerows([" ".join(row[name].split()) for name in COLUMNS] for row in rows)
    part.replace(path)
