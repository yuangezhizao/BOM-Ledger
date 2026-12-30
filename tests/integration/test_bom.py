import time
import uuid
from decimal import Decimal

import pytest
from PIL import Image

from bom_ledger.accounts import IMPORTER, ensure_accounts
from bom_ledger.boards import Board, PcbOrder, pictures
from bom_ledger.bom_sheet import read_bom
from bom_ledger.bom_sync import read_parts, sync_bom
from bom_ledger.inventree_client import Client
from bom_ledger.lcsc_orders import read_order_file
from bom_ledger.orders_sync import PART_MODEL, sync_orders
from tests.conftest import bom_row
from tests.unit.test_bom_lines import row

pytestmark = pytest.mark.integration
NAMES = {1: "甲", 2: "乙"}


@pytest.fixture
def importer(client):
    return Client.connect(client.api.base_url, ensure_accounts(client, "test-owner", new_token=True).token)


def wait_for_validation(client, part, expected):
    """标记由后台任务完成。"""
    for _ in range(60):
        if client.get(f"part/{part}/bom-validate/")["bom_validated"] is expected:
            return
        time.sleep(1)
    pytest.fail(f"60 秒后 bom_validated 仍不是 {expected}")


def state(client, part):
    owner = {"model_type": PART_MODEL, "model_id": part}
    lines = client.list("bom/", part=part, substitutes=True)
    return {
        "lines": sorted((r["pk"], r["sub_part"], r["quantity"], r["reference"], r["note"]) for r in lines),
        "substitutes": sorted((s["pk"], s["part"]) for r in lines for s in r["substitutes"]),
        "parameters": sorted((p["pk"], p["data"]) for p in client.list("parameter/", **owner)),
        "notes": sorted((n["pk"], n["title"], n["content"]) for n in client.list("note/", **owner)),
    }


def test_a_board_from_first_import_to_complete(client, importer, basics, make_sheet, make_order_file):
    run = uuid.uuid4().int % 10**9
    resistor, spare, late = (f"C97{run:09d}{i}" for i in range(3))
    board = Board(
        f"P{run}-V1",
        "测试板",
        "260131",
        "V1",
        "https://oshwhub.com/test",
        "https://example.com/browse/T-1",
        (
            PcbOrder("2026-01-31 23:12:00", 5, 1, "Y35", "2", "1.6", "哑黑色", "沉金", Decimal(8)),
            PcbOrder("2026-06-01 00:05:00", 5, 2, "Y35", "2", "1.6", "蓝色", "有铅喷锡", Decimal("2.5")),
        ),
        10,
    )

    def buy(order, code, quantity):
        path = make_order_file(
            f"{order}.xlsx",
            (f"SO-{order}-{run}", "已发货", code, "测试", "测试", "测试", f"M{code}", "0603", quantity, 0.1),
        )
        sync_orders(importer, basics, read_order_file(path))

    def sync(rows, target=board):
        return sync_bom(importer, read_parts(importer), target, read_bom(make_sheet(rows)), 5, NAMES)

    buy("B1", resistor, 12)
    buy("B2", spare, 3)
    rows = [
        bom_row(4, "1k", "R1,R2,R3,R4", **{"Supplier Part": resistor, "Datasheet": "https://x.test/r.pdf"}, 选用=spare),
        bom_row(1, "MOS <N> & P", "Q1", **{"Supplier Part": late, "Manufacturer Part": "AO3400"}, 备注="淘宝"),
        bom_row(3, "Test-Point", "TP1,TP2,TP3", 选用="不需要"),
    ]
    first = sync(rows)
    part = importer.get(f"part/{first.part}/")
    importer_pk = client.find_one("user/", "username", IMPORTER)["pk"]
    assert (first.created, part["creation_user"], part["full_name"]) == (
        True,
        importer_pk,
        f"P{run}-V1 | 测试板 | 260131",
    )
    assert part["description"] == "V1；还有 1 行没有买过，见备注"
    [shortage] = first.short
    assert (shortage.need, shortage.stock, shortage.short, first.buildable) == (20, 15, 5, 3)
    assert importer.get(f"part/{read_parts(importer)[resistor]['pk']}/")["link"] == "https://x.test/r.pdf"
    before = state(importer, first.part)
    assert [value for _, value in before["parameters"]] == [
        str(run),
        "V1",
        "2026-01-31 23:12:00 ×5（甲 Y35）、2026-06-01 00:05:00 ×5（乙 Y35）",
        "10",
        "10.5",
        "2、2",
        "1.6、1.6",
        "哑黑色、蓝色",
        "沉金、有铅喷锡",
        "甲、乙",
        "1",
        "https://example.com/browse/T-1",
        "https://oshwhub.com/test",
    ]
    assert len(before["lines"]) == len(before["substitutes"]) == len(before["notes"]) == 1
    wait_for_validation(importer, first.part, False)

    again = sync(rows)
    assert (again.part, again.created, again.added, again.changed, again.removed) == (first.part, False, 0, 0, 0)
    assert state(importer, first.part) == before

    buy("B3", late, 50)
    complete = sync(rows)
    assert (complete.added, complete.unbought) == (1, [])
    assert state(importer, first.part)["notes"] == []
    assert importer.get(f"part/{first.part}/")["description"] == "V1"
    wait_for_validation(importer, first.part, True)

    moved = sync([{**rows[0], "Designator": "R4,R3,R2,R1"}, *rows[1:]])
    assert (moved.changed, moved.added, moved.removed) == (1, 0, 0)

    changed = sync([bom_row(2, "1k", "R1,R2", **{"Supplier Part": resistor})])
    assert (changed.changed, changed.removed, changed.buildable) == (1, 1, 6)
    after = state(importer, first.part)
    assert [line[2:4] for line in after["lines"]] == [(2.0, "R1,R2")]
    assert after["substitutes"] == []
    # 后台任务都做完后仍是已验证
    time.sleep(5)
    wait_for_validation(importer, first.part, True)

    from dataclasses import replace

    newer = sync(
        rows,
        replace(
            board,
            revision="270101",
            orders=(PcbOrder("2027-01-01 09:00:00", 5, 1, "Y9", "2", "1.6", "蓝色", "沉金", Decimal(0)),),
            pieces=5,
        ),
    )
    assert importer.get(f"part/{newer.part}/")["revision_of"] == first.part
    assert len(state(importer, first.part)["lines"]) == 1


def test_boards_sort_by_project_number_and_have_pictures(importer, make_sheet, tmp_path):
    """编号按文字排时 P11 在 P2 前面；「项目号」是纯数字，InvenTree 按数值排。"""
    run = uuid.uuid4().int % 10**6
    rows = read_bom(make_sheet([bom_row(1, "x", "R1")]))
    numbers = (11, 2, 101)
    for number in numbers:
        order = (PcbOrder("2026-01-31 23:12:00", 5, 1, "Y1", "2", "1.6", "蓝色", "沉金", Decimal(0)),)
        board = Board(
            f"P{number}-（改 版）T{run}",
            "排序",
            "260131",
            f"（改 版）T{run}",
            "https://a.test/b",
            "https://a.test/j",
            order,
            5,
        )
        for picture in pictures(board, order[0]):
            Image.new("RGB", (40, 30), "green").save(tmp_path / picture.file)
        first, again = (sync_bom(importer, read_parts(importer), board, rows, 5, NAMES, tmp_path) for _ in range(2))
        assert (first.pictures, again.pictures, again.missing_pictures) == (3, 0, [])
        assert importer.get(f"part/{first.part}/")["image"].startswith("/media/part_images/")
        found = importer.list("attachment/", model_type="part", model_id=first.part)
        assert sorted(a["filename"] for a in found) == [f"P{number}_260131_Y1_{side}.png" for side in ("bottom", "top")]
    template = importer.find_one("parameter/template/", "name", "项目号", model_type=PART_MODEL)["pk"]
    for ordering, expected in ((f"parameter_{template}", [2, 11, 101]), (f"-parameter_{template}", [101, 11, 2])):
        found = [p["IPN"] for p in importer.list("part/", ordering=ordering) if (p["IPN"] or "").endswith(f"T{run}")]
        assert found == [f"P{number}-（改 版）T{run}" for number in expected]


@pytest.fixture
def board():
    run = uuid.uuid4().int % 10**9
    order = PcbOrder("2026-01-31 23:12:00", 5, 1, "Y1", "2", "1.6", "蓝色", "沉金", Decimal(0))
    return Board(f"P{run}-V1", "测试", "260131", "V1", "https://a.test/b", "https://a.test/j", (order,), 5)


@pytest.fixture
def new_part(client, basics):
    def make(name, stock=0):
        data = {"name": name, "IPN": name, "description": "x", "category": basics.component_root}
        part = client.post("part/", {**data, "component": True, "purchaseable": True})["pk"]
        if stock:
            client.post("stock/", {"part": part, "quantity": stock, "location": basics.inbox})
        return part

    return make


def test_validation_follows_the_sheet_even_after_an_interruption(client, importer, board, new_part, monkeypatch):
    """改动后的「变回未验证」要一两秒才生效；中断后立即再运行，也不能标错或丢掉标记。"""
    codes = [f"C{uuid.uuid4().int % 10**12}" for _ in range(2)]
    for code in codes:
        new_part(code)
    parts = read_parts(importer)
    done = [row(design=code, designators=(f"R{i}",)) for i, code in enumerate(codes)]
    missing = [*done, row(design="C999999999", designators=("U1",))]

    def run(rows):
        return sync_bom(importer, parts, board, rows, 5, NAMES).part

    def validated():
        return importer.get(f"part/{part}/bom-validate/")["bom_validated"]

    part = run(done)
    assert validated()
    run(missing)
    assert not validated()
    run(done)
    for rows in (missing, done):
        # 改了数量，写完 BOM 行后断网，再立即运行
        changed = [*rows[:1], row(design=codes[1], quantity=7, designators=("R1",)), *rows[2:]]
        with monkeypatch.context() as patch:
            patch.setattr("bom_ledger.bom_sync._write_parameters", lambda *args: 1 / 0)
            with pytest.raises(ZeroDivisionError):
                run(changed)
        run(changed)
        assert validated() is (rows is done)
        time.sleep(4)
        assert validated() is (rows is done)
        run(done)
    # 改了数量，再改回来并加上没有买过的：InvenTree 会按以前的校验值恢复成已验证
    [line] = [item for item in importer.list("bom/", part=part) if item["sub_part"] == parts[codes[1]]["pk"]]
    importer.patch(f"bom/{line['pk']}/", {"quantity": 9})
    run(missing)
    time.sleep(4)
    assert not validated()


def test_shortage_counts_each_part_once_and_only_placed_orders(client, importer, basics, board, new_part):
    run = uuid.uuid4().int % 10**9
    ipn, sku = f"X{run}", f"C98{run}"
    pk = new_part(ipn, stock=5)
    supplier_part = client.post("company/part/", {"part": pk, "supplier": basics.lcsc, "SKU": sku})["pk"]
    order = client.post("order/po/", {"supplier": basics.lcsc, "supplier_reference": f"T{run}"})["pk"]
    client.post("order/po-line/", {"order": order, "part": supplier_part, "quantity": 4})
    rows = [row(design=sku), row(design=ipn, designators=("R2",), remark="第一行\n第二行")]

    def short():
        result = sync_bom(importer, read_parts(importer), board, rows, 5, NAMES)
        return result.buildable, [(s.need, s.stock, s.ordering, s.short) for s in result.short]

    assert short() == (2, [(10, 5, 0, 5)])
    client.post(f"order/po/{order}/issue/", {})
    assert short() == (2, [(10, 5, 4, 1)])
    assert sync_bom(importer, read_parts(importer), board, rows, 5, NAMES).short[0].line.buy == sku


def test_what_the_author_wrote_is_kept(client, importer, board, new_part):
    code = f"C{uuid.uuid4().int % 10**12}"
    pk = new_part(code)
    parts = read_parts(importer)
    client.patch(f"part/{pk}/", {"link": "https://mine.test/"})
    known = row(design=code, datasheet="https://x.test/a.pdf")
    part = sync_bom(importer, parts, board, [known, row(design="C999999999")], 5, NAMES).part
    mine = {"model_type": PART_MODEL, "model_id": part, "title": "还没有买过的料：价格", "content": "<p>我的</p>"}
    note = client.post("note/", mine)["pk"]
    sync_bom(importer, parts, board, [known, row(design="C999999999", quantity=2)], 5, NAMES)
    sync_bom(importer, parts, board, [known], 5, NAMES)
    notes = importer.list("note/", model_type=PART_MODEL, model_id=part)
    assert [(n["pk"], n["content"]) for n in notes] == [(note, "<p>我的</p>")]
    assert importer.get(f"part/{pk}/")["link"] == "https://mine.test/"
