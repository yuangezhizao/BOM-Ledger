import csv
import io
from pathlib import Path

import pytest
import requests
from PIL import Image

from bom_ledger import image_sources
from bom_ledger.image_sources import LcscImages, TaobaoImages, Unavailable, sku_key
from bom_ledger.taobao_orders import read_har
from bom_ledger.taobao_sync import sku_of
from tests.taobao import item, order, write_har

HOME, SITE, INTL = "so.szlcsc.com/phone", "so.szlcsc.com/query", "wmsc.lcsc.com"
SMALL = "https://alimg.test/upload/public/product/middle/20230107/A.jpg"
ORIGINAL = "https://alimg.test/upload/public/product/source/20230107/A.jpg"
FRONT = "https://assets.test/900x900/B_front.jpg"


def picture(kind="JPEG", size=8):
    data = io.BytesIO()
    Image.new("RGB", (size, size), "red").save(data, kind)
    return data.getvalue()


def at_home(*products):
    return {"code": 200, "result": {"productList": [{"code": code, "image": url} for code, url in products] or None}}


def on_site(*products):
    """国内站网页用的接口：没有结果时列表为空。"""
    rows = [{"productVO": {"productCode": code, "bigImageUrl": url}} for code, url in products]
    return {"code": 200, "result": {"searchResult": {"productRecordList": rows}}}


def abroad(*urls, code="C1"):
    return {"code": 200, "result": {"productCode": code, "productImages": list(urls)} if urls else None}


class Response:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status
        self.content = body if isinstance(body, bytes) else b""

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        if self.content:
            raise ValueError("不是 JSON")
        return self.body


class Web:
    """按地址中的片段给出响应：值是响应、异常，或逐次取用的列表（最后一个一直沿用）。"""

    def __init__(self, monkeypatch, **answers):
        self.answers = answers
        self.calls = []
        self.requests = []
        self.waits = []
        monkeypatch.setattr(requests.Session, "request", lambda _, method, url, **kw: self.get(method, url, **kw))
        self.answers["pages"].setdefault(SITE, on_site())
        monkeypatch.setattr(image_sources.time, "sleep", self.waits.append)

    def get(self, method, url, **kwargs):
        self.calls.append(url)
        self.requests.append((method, url, kwargs.get("params") or kwargs.get("json")))
        answer = next(value for key, value in self.answers["pages"].items() if key in url)
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, Response) else Response(answer)

    def count(self, part):
        return sum(part in url for url in self.calls)


def test_the_original_from_the_domestic_site_is_saved_once(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={HOME: at_home(("C10", SMALL), ("C1", SMALL)), ORIGINAL: picture()})
    path = LcscImages(tmp_path)("C1")
    assert path == tmp_path / "C1_szlcsc.jpg"
    assert path.read_bytes() == picture()
    assert web.count(INTL) == 0
    assert LcscImages(tmp_path)("C1") == path
    assert len(web.calls) == 2
    assert [p.name for p in tmp_path.iterdir()] == ["C1_szlcsc.jpg"]


@pytest.mark.parametrize(
    "home",
    [at_home(), at_home(("C1", "")), at_home(("C10", SMALL))],
    ids=["没有这颗料", "没有图", "返回别的料"],
)
def test_the_international_site_is_used_only_when_the_domestic_one_has_no_picture(tmp_path, monkeypatch, home):
    web = Web(
        monkeypatch, pages={HOME: home, INTL: abroad(FRONT, "https://assets.test/back.jpg"), FRONT: picture("PNG")}
    )
    assert LcscImages(tmp_path)("C1") == tmp_path / "C1_lcsc.png"
    asked = len(web.calls)
    assert LcscImages(tmp_path)("C1") == tmp_path / "C1_lcsc.png"
    assert len(web.calls) == asked


def test_each_interface_is_asked_for_the_part_in_its_own_way(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={HOME: at_home(), INTL: abroad()})
    LcscImages(tmp_path)("C1")
    assert web.requests == [
        ("GET", f"https://{HOME}/p/product/search", {"keyword": "C1"}),
        ("POST", f"https://{SITE}/product", {"keyword": "C1", "currentPage": 1, "pageSize": 10}),
        ("GET", f"https://{INTL}/ftps/wm/product/detail", {"productCode": "C1"}),
    ]


def test_the_site_interface_finds_what_the_phone_one_leaves_out(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={HOME: at_home(), SITE: on_site(("C10", FRONT), ("C1", SMALL)), ORIGINAL: picture()})
    assert LcscImages(tmp_path)("C1") == tmp_path / "C1_szlcsc.jpg"
    assert web.count(INTL) == 0


def test_the_query_limit_is_waited_out(tmp_path, monkeypatch):
    limited = {"code": 411, "msg": "强制用户登录！！！", "result": None}
    pages = {HOME: at_home(), SITE: [limited, on_site(("C1", SMALL))], ORIGINAL: picture()}
    web = Web(monkeypatch, pages=pages)
    assert LcscImages(tmp_path)("C1") == tmp_path / "C1_szlcsc.jpg"
    assert [wait for wait in web.waits if wait > 1] == [130]


def test_a_lasting_query_limit_stops_the_queries_without_falling_back(tmp_path, monkeypatch):
    limited = {"code": 411, "msg": "强制用户登录！！！", "result": None}
    web = Web(monkeypatch, pages={HOME: at_home(), SITE: limited, INTL: abroad(FRONT), FRONT: picture()})
    images = LcscImages(tmp_path)
    for code in ("C1", "C2", "C3"):
        with pytest.raises(Unavailable):
            images(code)
    assert web.count(INTL) == 0
    # 等了几次仍被限流，本次不再查这个接口，不会每个零件都等一遍
    assert (web.count(HOME), web.count(SITE)) == (3, 4)


def test_no_picture_anywhere(tmp_path, monkeypatch):
    Web(monkeypatch, pages={HOME: at_home(), INTL: abroad()})
    assert LcscImages(tmp_path)("C1") is None


def test_an_answer_for_another_part_is_not_used(tmp_path, monkeypatch):
    Web(monkeypatch, pages={HOME: at_home(), INTL: abroad(FRONT, code="C2")})
    assert LcscImages(tmp_path)("C1") is None


def test_a_deleted_picture_counts_as_no_picture(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={HOME: at_home(("C1", SMALL)), ORIGINAL: Response(b"", 404), INTL: abroad()})
    assert LcscImages(tmp_path)("C1") is None
    assert web.count(ORIGINAL) == 1


def test_a_short_outage_is_retried(tmp_path, monkeypatch):
    down = requests.ReadTimeout("超时")
    web = Web(monkeypatch, pages={HOME: at_home(("C1", SMALL)), ORIGINAL: [down, down, down, picture()]})
    assert LcscImages(tmp_path)("C1") == tmp_path / "C1_szlcsc.jpg"
    assert [wait for wait in web.waits if wait > 1] == [2, 5, 10]


@pytest.mark.parametrize(
    "answer",
    [requests.ReadTimeout("超时"), Response(b"", 503), Response(b"", 404), b"<html>", {"code": 500, "result": None}],
    ids=["超时", "503", "接口不存在", "不是 JSON", "系统异常"],
)
def test_an_outage_does_not_fall_back_to_the_smaller_picture(tmp_path, monkeypatch, answer):
    web = Web(monkeypatch, pages={HOME: answer, INTL: abroad(FRONT), FRONT: picture()})
    with pytest.raises(Unavailable):
        LcscImages(tmp_path)("C1")
    assert (web.count(HOME), web.count(INTL)) == (4, 0)


@pytest.mark.parametrize(
    "body",
    [b"<html>", picture(size=400)[:-500], picture("PNG")[:-5], picture("PNG")[:33] + b"\0\0\0\0IEND"],
    ids=["网页", "半张图", "缺结尾的 PNG", "没有内容的 PNG"],
)
def test_only_complete_pictures_are_saved(tmp_path, monkeypatch, body):
    Web(monkeypatch, pages={HOME: at_home(("C1", SMALL)), ORIGINAL: body})
    with pytest.raises(Unavailable):
        LcscImages(tmp_path)("C1")
    assert list(tmp_path.iterdir()) == []


def test_a_site_is_given_up_after_five_failures_in_a_row(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={HOME: requests.ConnectionError("断网")})
    images = LcscImages(tmp_path)
    for n in range(8):
        with pytest.raises(Unavailable):
            images(f"C{n}")
    assert web.count(HOME) == 5 * 4


def answer_of(result):
    return {"code": 200, "result": result}


@pytest.mark.parametrize(
    ("site", "result"),
    [
        (HOME, False),
        (HOME, {"error": "timeout"}),
        (HOME, {"productList": False}),
        (SITE, None),
        (SITE, {"error": "timeout"}),
        (SITE, {"searchResult": {"error": "timeout"}}),
        (SITE, {"searchResult": {"productRecordList": False}}),
        (SITE, {"searchResult": {"productRecordList": None}}),
        (INTL, False),
        (INTL, {"error": "timeout"}),
    ],
)
def test_an_answer_of_an_unknown_shape_is_not_taken_for_no_picture(tmp_path, monkeypatch, site, result):
    pages = {HOME: at_home(), SITE: on_site(), INTL: abroad(FRONT), FRONT: picture(), site: answer_of(result)}
    web = Web(monkeypatch, pages=pages)
    with pytest.raises(Unavailable):
        LcscImages(tmp_path)("C1")
    assert (web.count(site), web.count(FRONT)) == (4, 0)


def test_retries_keep_queries_a_second_apart_too(tmp_path, monkeypatch):
    now, asked = [100.0], []
    web = Web(monkeypatch, pages={HOME: [requests.ReadTimeout(), at_home()], INTL: abroad()})
    monkeypatch.setattr(image_sources.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(image_sources.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    get = web.get
    web.get = lambda *args, **kwargs: asked.append(now[0]) or get(*args, **kwargs)
    LcscImages(tmp_path)("C1")
    assert asked == [100.0, 102.0, 103.0, 104.0]


def test_the_two_domestic_interfaces_share_one_image_server(tmp_path, monkeypatch):
    found = [(f"C{n}", SMALL) for n in range(8)]
    pages = {HOME: at_home(*found[::2]), SITE: on_site(*found[1::2]), ORIGINAL: requests.ReadTimeout()}
    web = Web(monkeypatch, pages=pages)
    images = LcscImages(tmp_path)
    for code, _ in found:
        with pytest.raises(Unavailable):
            images(code)
    assert web.count(ORIGINAL) == 5 * 4


def test_the_international_image_server_is_given_up_too(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={HOME: at_home(), FRONT: requests.ReadTimeout()})
    images = LcscImages(tmp_path)
    for n in range(8):
        web.answers["pages"][INTL] = abroad(FRONT, code=f"C{n}")
        with pytest.raises(Unavailable):
            images(f"C{n}")
    assert (web.count(INTL), web.count(FRONT)) == (5, 5 * 4)


def test_the_domestic_picture_is_preferred_when_both_are_saved(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={})
    for name in ("C1_lcsc.jpg", "C1_szlcsc.png"):
        (tmp_path / name).write_bytes(picture())
    assert LcscImages(tmp_path)("C1") == tmp_path / "C1_szlcsc.png"
    assert web.calls == []


def test_an_image_server_is_given_up_too(tmp_path, monkeypatch):
    web = Web(
        monkeypatch, pages={HOME: at_home(*((f"C{n}", SMALL) for n in range(8))), ORIGINAL: requests.ReadTimeout()}
    )
    images = LcscImages(tmp_path)
    for n in range(8):
        with pytest.raises(Unavailable):
            images(f"C{n}")
    # 图片服务器连续 5 次失败后，查询也不再发，不会每个零件空等
    assert (web.count(HOME), web.count(ORIGINAL)) == (5, 5 * 4)


def test_only_failures_in_a_row_count(tmp_path, monkeypatch):
    down = requests.ConnectionError("断网")
    web = Web(monkeypatch, pages={HOME: [*[down] * 16, at_home(), down], INTL: abroad()})
    images = LcscImages(tmp_path)
    results = []
    for n in range(9):
        try:
            results.append(images(f"C{n}"))
        except Unavailable:
            results.append("没取到")
    assert results == [*["没取到"] * 4, None, *["没取到"] * 4]
    assert web.count(HOME) == 4 * 4 + 1 + 4 * 4


def test_queries_are_a_second_apart(tmp_path, monkeypatch):
    now = [100.0]
    web = Web(monkeypatch, pages={HOME: at_home(), INTL: abroad()})
    monkeypatch.setattr(image_sources.time, "monotonic", lambda: now[0])
    LcscImages(tmp_path)("C1")
    assert web.waits == [1.0, 1.0]


def write_index(folder, *rows):
    folder.mkdir(exist_ok=True)
    with (folder / "index.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["文件", "商品 ID", "型号款式", "原地址"], *rows])


def read_index(folder):
    with (folder / "index.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.reader(f))[1:]


def lines(tmp_path, *items):
    return list(read_har(write_har(tmp_path / "a.har", order("1", "交易成功", items, "1.00")))[0].lines)


def test_saved_taobao_pictures_are_found_by_sku(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={})
    folder = tmp_path / "images"
    write_index(folder, ["0000.jpg", "11", "红", "u"], ["0001.jpg", "11", "红", "u2"], ["", "12", "", "u3"])
    (folder / "0000.jpg").write_bytes(picture())
    images = TaobaoImages(folder, [])
    assert images("11/红") == folder / "0000.jpg"
    assert [images(sku) for sku in ("11/蓝", "12", "13")] == [None] * 3
    assert web.calls == []


def test_a_new_product_is_downloaded_in_full_size_and_indexed(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={"img.test": picture("WEBP")})
    folder = tmp_path / "images"
    write_index(folder, ["0007.jpg", "11", "", "u"], ["", "12", "蓝", "old"])
    bought = lines(
        tmp_path,
        item("新", "红", item_id="21", pic="//img.test/a.jpg_200x200.jpg"),
        item("补", "蓝", item_id="12", pic="//img.test/b.jpg_200x200.jpg"),
        item("私人", "", item_id="99", pic="//img.test/private.jpg_200x200.jpg"),
        item("没有图", "", item_id="98"),
    )
    images = TaobaoImages(folder, bought)
    assert images("21/红") == folder / "0008.webp"
    assert images("12/蓝") == folder / "0009.webp"
    assert images("98") is None
    assert web.calls == ["https://img.test/a.jpg", "https://img.test/b.jpg"]
    assert read_index(folder) == [
        ["0007.jpg", "11", "", "u"],
        ["0009.webp", "12", "蓝", "https://img.test/b.jpg"],
        ["0008.webp", "21", "红", "https://img.test/a.jpg"],
    ]
    assert TaobaoImages(folder, [])("21/红") == folder / "0008.webp"


def test_a_number_left_by_an_interrupted_run_is_not_used_again(tmp_path, monkeypatch):
    Web(monkeypatch, pages={"img.test": picture("PNG")})
    (tmp_path / "0003.jpg").write_bytes(picture())  # 存了图，还没写进索引就中断
    images = TaobaoImages(tmp_path, lines(tmp_path, item("新", item_id="21", pic="//img.test/a.png")))
    assert images("21") == tmp_path / "0004.png"


def test_a_row_whose_file_is_lost_is_repaired(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={"img.test": picture()})
    folder = tmp_path / "images"
    write_index(folder, ["0000.jpg", "11", "", "u"], ["0001.jpg", "12", "", "u"], ["0002.jpg", "12", "", "u2"])
    (folder / "0002.jpg").write_bytes(picture())
    bought = lines(tmp_path, item("丢了", item_id="11", pic="//img.test/a.jpg"))
    assert TaobaoImages(folder, bought)("12") == folder / "0002.jpg"
    assert TaobaoImages(folder, bought)("11") == folder / "0003.jpg"
    assert TaobaoImages(folder, bought)("11") == folder / "0003.jpg"
    assert len(web.calls) == 1
    assert read_index(folder)[0] == ["0003.jpg", "11", "", "https://img.test/a.jpg"]
    assert len(read_index(folder)) == 3


def test_an_interrupted_write_leaves_the_index_as_it_was(tmp_path, monkeypatch):
    Web(monkeypatch, pages={"img.test": picture()})
    write_index(tmp_path, ["0000.jpg", "11", "", "u"])
    images = TaobaoImages(tmp_path, lines(tmp_path, item("新", item_id="21", pic="//img.test/a.jpg")))
    write = Path.write_bytes

    def stop_halfway(path, content):
        write(path, content[: len(content) // 2])
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "write_bytes", stop_halfway)
    with pytest.raises(KeyboardInterrupt):
        images("21")
    with pytest.raises(KeyboardInterrupt):
        images._add(images._lines["21"][0], "0001.jpg")
    assert read_index(tmp_path) == [["0000.jpg", "11", "", "u"]]
    assert not (tmp_path / "0001.jpg").exists()


@pytest.mark.parametrize("answer", [requests.ReadTimeout("超时"), Response(b"", 503), b"<html>"])
def test_an_outage_at_taobao_is_not_taken_for_no_picture(tmp_path, monkeypatch, answer):
    Web(monkeypatch, pages={"img.test": answer})
    with pytest.raises(Unavailable):
        TaobaoImages(tmp_path, lines(tmp_path, item("新", item_id="21", pic="//img.test/a.jpg")))("21")


def test_every_address_of_a_product_is_tried(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={"gone.jpg": Response(b"", 404), "good.jpg": picture()})
    bought = [item("款", item_id="21", pic=f"//img.test/{name}.jpg") for name in ("gone", "gone", "good", "gone")]
    images = TaobaoImages(tmp_path, lines(tmp_path, *bought))
    assert images("21") == tmp_path / "0000.jpg"
    assert read_index(tmp_path) == [["0000.jpg", "21", "", "https://img.test/good.jpg"]]
    assert images("21") == tmp_path / "0000.jpg"
    assert web.calls == ["https://img.test/gone.jpg", "https://img.test/good.jpg"]


def test_another_address_is_not_tried_when_the_first_could_not_be_fetched(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={"slow.jpg": requests.ReadTimeout(), "good.jpg": picture()})
    bought = [item("款", item_id="21", pic=f"//img.test/{name}.jpg") for name in ("slow", "good")]
    with pytest.raises(Unavailable):
        TaobaoImages(tmp_path, lines(tmp_path, *bought))("21")
    assert web.calls == ["https://img.test/slow.jpg"] * 4


def test_taobao_is_given_up_after_five_failures_in_a_row(tmp_path, monkeypatch):
    web = Web(monkeypatch, pages={"img.test": requests.ReadTimeout()})
    bought = [item(f"款{n}", item_id=str(n), pic=f"//img.test/{n}.jpg") for n in range(8)]
    images = TaobaoImages(tmp_path, lines(tmp_path, *bought))
    for n in range(8):
        with pytest.raises(Unavailable):
            images(str(n))
    assert len(web.calls) == 5 * 4


def test_the_first_taobao_picture_starts_an_index(tmp_path, monkeypatch):
    Web(monkeypatch, pages={"img.test": picture()})
    folder = tmp_path / "taobao" / "images"
    images = TaobaoImages(folder, lines(tmp_path, item("新", item_id="21", pic="https://img.test/a.jpg")))
    assert images("21") == folder / "0000.jpg"
    assert read_index(folder) == [["0000.jpg", "21", "", "https://img.test/a.jpg"]]


def test_a_picture_deleted_by_the_shop_is_no_picture(tmp_path, monkeypatch):
    Web(monkeypatch, pages={"img.test": Response(b"", 404)})
    assert TaobaoImages(tmp_path, lines(tmp_path, item("新", item_id="21", pic="//img.test/a.jpg")))("21") is None


def test_the_key_is_the_sku_of_the_supplier_part(tmp_path):
    for line in lines(tmp_path, item("甲", "红 " * 80, item_id="21"), item("乙", item_id="22")):
        assert sku_key(line.item_id, line.style) == sku_of(line)
