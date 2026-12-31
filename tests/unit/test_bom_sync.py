from dataclasses import replace
from decimal import Decimal

import pytest

from bom_ledger.boards import Board, PcbOrder
from bom_ledger.bom_sync import read_parts, sync_bom
from bom_ledger.inventree_client import Client, InvenTreeError
from tests.unit.test_bom_lines import row

LCSC = 7
NAMES = {1: "甲", 2: "乙"}
BOARD = Board(
    ipn="P29-V1.3.1",
    name="掌机",
    revision="260131",
    board="V1.3.1",
    link="https://oshwhub.com/b",
    jira="https://j.test/2",
    orders=(
        PcbOrder("2026-01-31 23:12:00", 5, 1, "Y35", "4", "0.8", "绿色", "沉金", Decimal(8)),
        PcbOrder("2026-06-01 00:05:00", 10, 2, "Y4", "4", "1.0", "绿色", "有铅喷锡", Decimal("2.5")),
    ),
    pieces=15,
)


class Interrupted(Exception):
    pass


class FakeInvenTree:
    """内存中的 InvenTree，只实现导入 BOM 用到的接口，行为与实测一致（spec §2.8）。

    替代料不能与主料相同，也不能重复；增删行、改数量或位号后 BOM 变回未验证，改备注与替代料不会。
    验证状态由后台任务改：background 为列表时先放进去，每等一次执行一个，后提交的先完成，模拟几个任务同时运行。
    """

    def __init__(self):
        self.rows = {
            path: []
            for path in (
                "part/",
                "part/category/",
                "company/",
                "company/part/",
                "bom/",
                "bom/substitute/",
                "parameter/template/",
                "parameter/",
                "note/",
                "attachment/",
                "order/po-line/",
            )
        }
        self.rows["company/"].append({"pk": LCSC, "name": "立创商城", "is_supplier": True})
        self.writes = []
        self.next_pk = 100
        self.interrupt_at = None
        self.ignored = set()
        self.background = None

    def _content(self, part):
        return sorted((r["sub_part"], r["quantity"], r["reference"]) for r in self.find("bom/", part=part))

    def _submit(self, func, part, *args):
        """后台任务。check_bom_valid 按保存的校验值重新检查，BOM 改回原来的内容时会恢复成已验证。"""

        def task():
            [board] = self.find("part/", pk=part)
            if func == "validate_bom":
                board["bom_checksum"] = str(self._content(part)) if args[0] else ""
            board["bom_validated"] = board["bom_checksum"] == str(self._content(part))

        if self.background is None:
            task()
        else:
            values = ", ".join(map(str, (part, *args)))
            self.background.append(({"func": f"part.tasks.{func}", "args": f"({values}{'' if args else ','})"}, task))

    def sleep(self, seconds):
        if self.background:
            self.background.pop()[1]()

    def part(self, ipn, stock=0, ordering=0, link=None, sku=None):
        part = self._add("part/", {"IPN": ipn, "in_stock": stock, "ordering": ordering, "link": link})
        if sku or ipn.startswith("C"):
            self._add("company/part/", {"part": part["pk"], "supplier": LCSC, "SKU": sku or ipn})
        return part["pk"]

    def _add(self, path, data):
        self.next_pk += 1
        defaults = {
            "part/": {
                "revision": "",
                "assembly": False,
                "bom_validated": False,
                "bom_checksum": "",
                "image": None,
                "link": None,
            }
        }.get(path, {})
        self.rows[path].append({"pk": self.next_pk, **defaults, **data})
        return self.rows[path][-1]

    def find(self, path, **values):
        return [r for r in self.rows[path] if all(r.get(k) == v for k, v in values.items())]

    def list(self, path, **params):
        if path == "background-task/pending/":
            # 别的任务与别的板的任务一直都有，不必等它们
            others = [
                {"func": func, "args": f"({pk},)"}
                for part in self.rows["part/"]
                for func, pk in (
                    ("part.tasks.notify_low_stock_if_required", part["pk"]),
                    ("part.tasks.check_bom_valid", f"{part['pk']}0"),
                )
            ]
            return others + [task for task, _ in self.background or []]
        params.pop("substitutes", None)
        found = [dict(r) for r in self.find(path, **params)]
        if path == "bom/":
            for r in found:
                r["substitutes"] = [dict(s) for s in self.find("bom/substitute/", bom_item=r["pk"])]
        return found

    find_one = Client.find_one

    def get(self, path, **params):
        if path.endswith("/bom-validate/"):
            [part] = self.find("part/", pk=int(path.split("/")[1]))
            return {key: part[key] for key in ("bom_validated", "bom_checksum")}
        base, pk = path.rsplit("/", 2)[0] + "/", int(path.rsplit("/", 2)[1])
        return dict(self.find(base, pk=pk)[0])

    def _write(self, method, path, change):
        """interrupt_at 为奇数时在这次写入之前中断，为偶数时在写入之后中断。"""
        step = 2 * len(self.writes) + 1
        if self.interrupt_at == step:
            raise Interrupted
        self.writes.append((method, path))
        result = change()
        if self.interrupt_at == step + 1:
            raise Interrupted
        return result

    def post(self, path, data):
        if path == "bom/substitute/":
            assert not self.find(path, **data), "替代料不能重复"
            assert self.find("bom/", pk=data["bom_item"])[0]["sub_part"] != data["part"], "替代料不能与主料相同"
        if path == "part/":
            assert not self.find(path, **{k: data[k] for k in ("IPN", "name", "revision")}), "三项都相同"
        kept = self._kept(path, data)

        def change():
            added = self._add(path, kept)
            if path == "bom/":
                self._submit("check_bom_valid", data["part"])
            return added

        return dict(self._write("POST", path, change))

    def _kept(self, path, data):
        """BOM 行与零件的文字，InvenTree 保存时去掉换行与首尾的空白。"""
        kept = {k: v for k, v in data.items() if k not in self.ignored}
        if path in ("bom/", "part/"):
            kept = {k: v.replace("\n", "").strip() if isinstance(v, str) else v for k, v in kept.items()}
        return kept

    def patch(self, path, data):
        if path.endswith("/bom-validate/"):
            self._write("PATCH", path, lambda: self._submit("validate_bom", int(path.split("/")[1]), data["valid"]))
            return {"pending": True}
        base, pk = path.rsplit("/", 2)[0] + "/", int(path.rsplit("/", 2)[1])
        target = self.find(base, pk=pk)[0]
        kept = self._kept(base, data)

        def change():
            if base == "bom/" and data.keys() & {"quantity", "reference"}:
                target.update(kept)
                self._submit("check_bom_valid", target["part"])
            target.update(kept)

        self._write("PATCH", path, change)
        return dict(target)

    def delete(self, path):
        base, pk = path.rsplit("/", 2)[0] + "/", int(path.rsplit("/", 2)[1])
        target = self.find(base, pk=pk)[0]

        def change():
            self.rows[base] = [r for r in self.rows[base] if r["pk"] != pk]
            if base == "bom/":
                self._submit("check_bom_valid", target["part"])
                self.rows["bom/substitute/"] = [r for r in self.rows["bom/substitute/"] if r["bom_item"] != pk]

        self._write("DELETE", path, change)

    def upload(self, path, field, name, content):
        [part] = self.find("part/", pk=int(path.split("/")[1]))
        self._write("UPLOAD", path, lambda: part.update({field: f"/media/{name}", "content": content}))
        return dict(part)

    def attach(self, model_type, model_id, name, content, comment):
        assert model_type == "part", "写成 part.part 时 InvenTree 返回 400"
        owner = {"model_type": model_type, "model_id": model_id}
        data = {**owner, "filename": name, "content": content, "comment": comment}
        return dict(self._write("POST", "attachment/", lambda: self._add("attachment/", data)))

    def board(self, ipn=BOARD.ipn, revision=BOARD.revision):
        [part] = self.find("part/", IPN=ipn, revision=revision)
        return part

    def bom(self, part=None):
        """主料编号到（数量, 位号, 备注, 替代料编号）。"""
        ipn = {r["pk"]: r["IPN"] for r in self.rows["part/"]}
        found = {}
        for r in self.find("bom/", part=part or self.board()["pk"]):
            assert ipn[r["sub_part"]] not in found, "同一颗料有两行"
            substitutes = sorted(ipn[s["part"]] for s in self.find("bom/substitute/", bom_item=r["pk"]))
            found[ipn[r["sub_part"]]] = (r["quantity"], r["reference"], r["note"], substitutes)
        return found

    def parameters(self):
        names = {t["pk"]: t["name"] for t in self.rows["parameter/template/"]}
        return {names[p["template"]]: p["data"] for p in self.find("parameter/", model_id=self.board()["pk"])}

    def notes(self):
        return {n["title"]: n["content"] for n in self.find("note/", model_id=self.board()["pk"])}


@pytest.fixture
def inv():
    client = FakeInvenTree()
    client.part("C1", stock=20)
    client.part("C2", stock=3, ordering=4)
    client.part("TB-3", stock=0)
    return client


ROWS = [
    row(design="C1", chosen=("C2",), quantity=2, designators=("R1", "R2"), comment="1k"),
    row(design="C9", chosen=("TB-3",), designators=("U1",), comment="屏"),
    row(design="C8", model="AO<3400>", designators=("Q1",), comment="MOS", remark="A\xa0&\r\nB"),
]


def sync(client, rows=ROWS, board=BOARD, sets=5, images=None):
    return sync_bom(client, read_parts(client), board, rows, sets, NAMES, images)


def test_a_new_board(inv):
    result = sync(inv)
    part = inv.board()
    assert (result.part, result.created, result.lines, result.added) == (part["pk"], True, 2, 2)
    assert {k: part[k] for k in ("name", "link", "assembly", "component", "purchaseable")} == {
        "name": "掌机",
        "link": "https://oshwhub.com/b",
        "assembly": True,
        "component": False,
        "purchaseable": False,
    }
    assert part["description"] == "V1.3.1；还有 1 行没有买过，见备注"
    [category] = inv.rows["part/category/"]
    assert (category["name"], category["parent"], part["category"]) == ("项目", None, category["pk"])
    assert inv.bom() == {"C1": (2, "R1,R2", "1k", ["C2"]), "TB-3": (1, "U1", "屏；设计料 C9", [])}
    assert inv.parameters() == {
        "项目号": "29",
        "板子": "V1.3.1",
        "PCB 下单": "2026-01-31 23:12:00 ×5（甲 Y35）、2026-06-01 00:05:00 ×10（乙 Y4）",
        "PCB 片数": "15",
        "PCB 实付": "10.5",
        "板子层数": "4、4",
        "成品板厚": "0.8、1.0",
        "阻焊颜色": "绿色、绿色",
        "焊盘喷镀": "沉金、有铅喷锡",
        "收货人": "甲、乙",
        "没买过的料": "1",
        "Jira": "https://j.test/2",
        "OSHWHub": "https://oshwhub.com/b",
    }
    assert [(s.line.main, s.short) for s in result.short] == [("TB-3", 5)]
    assert (result.buildable, [u.code for u in result.unbought]) == (0, ["C8"])


def test_importing_again_writes_nothing(inv):
    sync(inv)
    inv.writes.clear()
    result = sync(inv)
    assert inv.writes == []
    assert (result.created, result.lines, result.added, result.changed, result.removed) == (False, 2, 0, 0, 0)


def test_the_part_is_found_by_the_lcsc_number(inv):
    """IPN 可以在网页中改，立创商城供应商零件的 SKU 不变。"""
    pk = inv.part("改过的编号", stock=5, sku="C77")
    sync(inv, [row(design="C77")])
    assert [r["sub_part"] for r in inv.rows["bom/"]] == [pk]


def test_two_numbers_of_one_part_share_its_stock(inv):
    """IPN 与立创编号不同时，两个编号都能查到同一个零件，库存只能算一次。"""
    pk = inv.part("改过", stock=5, ordering=1, sku="C77")
    inv.part("C5")
    for rows in (
        [row(design="C77"), row(design="改过", designators=("R2",))],
        [row(design="C77", chosen=("改过",), quantity=2)],
        [row(design="C77"), row(design="C5", chosen=("改过",), designators=("R2",))],
        [row(design="C5", chosen=("改过", "C77"), quantity=2)],
    ):
        result = sync(inv, rows)
        assert (sum(s.short for s in result.short), result.buildable) == (4, 2)
    sync(inv, [row(design="C77", chosen=("改过",))])
    [line] = inv.find("bom/", part=result.part)
    assert (line["sub_part"], inv.find("bom/substitute/", bom_item=line["pk"])) == (pk, [])


def test_the_sheet_decides_which_number_to_buy(inv):
    """零件的 IPN 改过时，仍提示整理表中的编号；改过的在商城中买不到，还可能是别的料。"""
    inv.part("C500", sku="C77")
    for rows in ([row(design="C77")], [row(design="C9", chosen=("C77",))]):
        [short] = sync(inv, rows).short
        assert short.line.buy == "C77"
    with pytest.raises(ValueError, match="第 2、3 行都用 C77"):
        sync(inv, [row(design="C77", chosen=("C1",)), row(row=3, design="C77")])


def test_a_part_that_cannot_be_in_a_bom(inv):
    pk = inv.part("C77")
    inv.find("part/", pk=pk)[0]["component"] = False
    with pytest.raises(ValueError, match="C77 在 InvenTree 中关掉了「组件」"):
        sync(inv, [row(design="C1", chosen=("C77",))])
    assert inv.writes == []


def test_orders_not_placed_yet_are_not_on_order(inv):
    """InvenTree 的在途数量包括待下单与暂挂的采购单。"""
    pk = inv.part("C77", stock=5, ordering=12)
    [supplier_part] = inv.find("company/part/", part=pk)
    supplier_part["pack_quantity_native"] = 2
    for status, quantity, received in ((10, 2, 0.5), (25, 1, 0), (20, 9, 0), (10, 3, 3), (10, 3, 5)):
        line = {"part": supplier_part["pk"], "internal_part": pk, "quantity": quantity, "received": received}
        inv._add("order/po-line/", {**line, "order_status": status})
    [short] = sync(inv, [row(design="C77", quantity=3)]).short
    assert (short.ordering, short.short) == (7, 3)


def test_a_part_that_is_not_an_assembly_is_left_alone(inv):
    inv._add("part/", {"IPN": BOARD.ipn, "name": "别的", "revision": BOARD.revision})
    with pytest.raises(ValueError, match="P29-V1.3.1 的零件不是装配件"):
        sync(inv)
    assert inv.writes == []


def test_conflicts_name_the_board(inv):
    with pytest.raises(ValueError, match="P29-V1.3.1：整理表第 2、3 行都用 C1"):
        sync(inv, [row(design="C1", chosen=("C2",)), row(row=3, design="C1")])
    assert inv.writes == []


def test_an_existing_part_is_taken_over(inv):
    category = inv.post("part/category/", {"name": "别处", "parent": None})["pk"]
    old = inv.post(
        "part/",
        {"IPN": BOARD.ipn, "name": "旧名", "revision": BOARD.revision, "assembly": True, "category": category},
    )["pk"]
    result = sync(inv)
    part = inv.board()
    assert (result.part, result.created, part["name"], part["category"]) == (old, False, "掌机", category)


def test_a_new_revision_links_to_the_last_one(inv):

    first = sync(inv).part
    second = sync(inv, board=replace(BOARD, revision="270101")).part
    third = sync(inv, board=replace(BOARD, revision="280101")).part
    assert [inv.board(revision=r).get("revision_of") for r in ("260131", "270101", "280101")] == [None, first, second]
    assert len(inv.bom(first)) == len(inv.bom(third)) == 2


def test_changes_follow_the_sheet(inv):
    sync(inv)
    result = sync(inv, [row(design="C1", chosen=("TB-3",), quantity=5, designators=("R1",), comment="1k")])
    assert inv.bom() == {"C1": (5, "R1", "1k", ["TB-3"])}
    assert (result.added, result.changed, result.removed) == (0, 1, 1)


def test_duplicate_rows_of_one_part_are_reduced_to_one(inv):
    sync(inv)
    [r] = inv.find("bom/", reference="R1,R2")
    inv.post("bom/", {"part": r["part"], "sub_part": r["sub_part"], "quantity": 9, "reference": "", "note": ""})
    assert sync(inv).removed == 1
    assert inv.bom()["C1"][0] == 2


def test_the_note(inv):
    pk = sync(inv).part
    inv.post("note/", {"model_type": "part.part", "model_id": pk, "title": "我的", "content": "<p>x</p>"})
    [title] = [t for t in inv.notes() if t != "我的"]
    assert title == "还没有买过的料（1 行）"
    assert "<td><p>AO&lt;3400&gt;</p></td><td><p>C8</p></td><td><p>Q1</p></td>" in inv.notes()[title]
    assert "<td><p>A &amp; B</p></td>" in inv.notes()[title]
    inv.part("C8")
    sync(inv)
    assert inv.notes() == {"我的": "<p>x</p>"}
    assert inv.board()["description"] == "V1.3.1"
    assert inv.parameters()["没买过的料"] == "0"


def test_notes_of_the_author_are_never_touched(inv):
    """标题只是开头相同的，是作者自己写的。"""
    pk = sync(inv).part
    mine = [
        inv._add("note/", {"model_type": "part.part", "model_id": pk, "title": t, "content": "我的"})
        for t in ("还没有买过的料：价格", "还没有买过的料（1 行）的采购计划")
    ]
    inv.rows["note/"].reverse()
    for rows in (ROWS, COMPLETE):
        sync(inv, rows)
        assert [note["content"] for note in mine] == ["我的", "我的"]
        assert all(note in inv.rows["note/"] for note in mine)


def test_text_is_saved_as_inventree_keeps_it(inv):
    """整理表的备注可以换行；截断后的末尾可能是空格。"""
    board = replace(BOARD, name="名" * 99 + " 字")
    rows = [row(design="C1", remark="第一行\n第二行"), row(design="C2", comment="长" * 499 + " 尾")]
    sync(inv, rows, board)
    assert sync(inv, rows, board).changed == 0
    assert inv.bom()["C1"][2] == "x；第一行 第二行"
    assert (len(inv.bom()["C2"][2]), len(inv.board()["name"])) == (499, 99)


def test_validation(inv):
    pk = sync(inv).part
    assert not inv.board()["bom_validated"]
    inv.part("C8")
    sync(inv)
    assert inv.board()["bom_validated"]
    sync(inv, [*ROWS[:2], row(design="C8", quantity=3)])
    assert inv.board()["bom_validated"]
    sync(inv, [*ROWS[:2], row(design="C999")])
    assert not inv.board()["bom_validated"]
    assert ("PATCH", f"part/{pk}/bom-validate/") in inv.writes


COMPLETE = ROWS[:2]
CHANGED = [ROWS[0], row(design="TB-3", quantity=4)]


@pytest.fixture
def slow(inv, monkeypatch):
    """后台任务要等一会儿才做，后提交的先做。"""
    monkeypatch.setattr("bom_ledger.bom_sync.sleep", inv.sleep)
    inv.background = []
    return inv


def settled(inv):
    while inv.background:
        inv.sleep(1)
    return inv.board()["bom_validated"]


def test_validation_waits_for_tasks_still_running(slow):
    """改动后的「变回未验证」晚于标记完成时会把标记盖掉（spec §2.8）。"""
    for rows, expected in ((COMPLETE, True), (CHANGED, True), (ROWS, False), (COMPLETE, True)):
        sync(slow, rows)
        assert (slow.board()["bom_validated"], settled(slow)) == (expected, expected)


@pytest.mark.parametrize(
    ("before", "after"), [(COMPLETE, CHANGED), (COMPLETE, ROWS), (ROWS, COMPLETE), (None, COMPLETE)]
)
def test_validation_after_an_interruption(before, after, monkeypatch):
    """中断后立即再运行，上一次留下的任务还没有做完。"""

    def prepared():
        client = FakeInvenTree()
        for code in ("C1", "C2", "TB-3"):
            client.part(code)
        monkeypatch.setattr("bom_ledger.bom_sync.sleep", client.sleep)
        if before:
            sync(client, before)
        client.background = []
        client.writes.clear()
        return client

    whole = prepared()
    sync(whole, after)
    for step in range(1, 2 * len(whole.writes) + 1):
        client = prepared()
        client.interrupt_at = step
        with pytest.raises(Interrupted):
            sync(client, after)
        client.interrupt_at = None
        for rows in (after, ROWS, after):
            sync(client, rows)
            assert settled(client) == (rows is not ROWS), step


def test_going_back_to_the_validated_content_does_not_bring_the_mark_back(slow):
    """校验值还在时，改回原来的数量或位号，InvenTree 会恢复成已验证。"""
    sync(slow, COMPLETE)
    [line] = slow.find("bom/", reference="U1")
    for change in ({"quantity": 9}, {"reference": "U9"}):
        slow.patch(f"bom/{line['pk']}/", change)
        assert not settled(slow)
        sync(slow, ROWS)
        assert not settled(slow)
        sync(slow, COMPLETE)
        assert settled(slow)


def test_an_unfinished_board_is_never_shown_as_validated(inv):
    """在每一次写入的前后中断，只要写了还没有买过的料，就不能还显示已验证。"""
    sync(inv, COMPLETE)
    saved = {path: [dict(r) for r in rows] for path, rows in inv.rows.items()}
    for step in range(1, 40):
        inv.rows = {path: [dict(r) for r in rows] for path, rows in saved.items()}
        inv.writes.clear()
        inv.interrupt_at = step
        try:
            sync(inv, ROWS)
        except Interrupted:
            if "没有买过" in inv.board()["description"] or inv.notes() or inv.parameters()["没买过的料"] != "0":
                assert not inv.board()["bom_validated"], step
        else:
            break
    assert 6 < step < 39


def test_nothing_is_written_while_a_mark_is_running(slow):
    """标记的任务会把 BOM 行整行保存，改了数量后才做完时，会写回旧的数量。"""
    sync(slow, COMPLETE)
    slow.patch(f"part/{slow.board()['pk']}/bom-validate/", {"valid": True})
    pending = []
    write = slow._write
    slow._write = lambda *args: (pending.append(len(slow.background)), write(*args))[1]
    sync(slow, CHANGED)
    assert pending[0] == 0
    assert settled(slow)


def test_a_mark_still_running_is_revoked(slow):
    """标记的任务还没有做完时中断，马上改用没有买齐的整理表。"""
    sync(slow, ROWS)
    sync(slow, COMPLETE)
    slow.patch(f"part/{slow.board()['pk']}/bom-validate/", {"valid": False})
    settled(slow)
    slow.patch(f"part/{slow.board()['pk']}/bom-validate/", {"valid": True})
    sync(slow, ROWS)
    assert not settled(slow)


def test_validation_is_revoked_before_anything_can_fail(inv, tmp_path):
    sync(inv, COMPLETE)
    (tmp_path / PICTURES[1]).write_bytes(b"1")
    inv.attach = lambda *args: {"filename": "坏了"}
    with pytest.raises(InvenTreeError):
        sync(inv, images=tmp_path)
    assert not inv.board()["bom_validated"]


def test_notes_and_substitutes_do_not_touch_the_validation(slow):
    sync(slow, COMPLETE)
    slow.writes.clear()
    sync(slow, [replace(ROWS[0], chosen=(), remark="换了供应商"), ROWS[1]])
    assert not [path for _, path in slow.writes if "bom-validate" in path]
    assert slow.board()["bom_validated"]


def test_the_background_worker_is_down(inv, monkeypatch):
    inv.part("C8")
    inv.background = []
    monkeypatch.setattr("bom_ledger.bom_sync.sleep", lambda seconds: None)
    with pytest.raises(InvenTreeError, match="inventree-worker"):
        sync(inv)


def test_a_mark_that_does_not_stick(inv, monkeypatch):
    monkeypatch.setattr(inv, "_submit", lambda *args: None)
    with pytest.raises(InvenTreeError, match="没有更新 BOM 的验证状态"):
        sync(inv, COMPLETE)


def test_an_empty_bom_is_not_validated(inv):
    sync(inv, [row(design="C999")])
    assert not inv.board()["bom_validated"]


def test_datasheets_fill_empty_links_only(inv):
    mine = inv.part("C5", link="https://mine")
    rows = [
        row(design="C1", datasheet="https://x.test/1.pdf"),
        row(design="C5", datasheet="https://x.test/5.pdf"),
        row(design="C2", datasheet="2022/a b.pdf"),
        row(design="TB-3", datasheet="https://x.test/a b.pdf"),
    ]
    assert sync(inv, rows).links == 1
    links = {r["IPN"]: r["link"] for r in inv.rows["part/"] if r["IPN"] != BOARD.ipn}
    assert links == {"C1": "https://x.test/1.pdf", "C2": None, "TB-3": None, "C5": "https://mine"}
    assert inv.find("part/", pk=mine)[0]["link"] == "https://mine"


@pytest.mark.parametrize(
    "text", ["https://atta.szlcsc.comnull", "https://badhost", "http://?", "https://x.test/" + "a" * 2000]
)
def test_datasheets_that_are_not_addresses_are_skipped(inv, text):
    assert sync(inv, [row(design="C1", datasheet=text)]).links == 0


def test_a_link_filled_in_during_the_import_is_kept(inv):
    pk = inv.part("C77")
    parts = read_parts(inv)
    inv.find("part/", pk=pk)[0]["link"] = "https://mine"
    rows = [row(design="C77", datasheet="https://x.test/a.pdf")]
    assert sync_bom(inv, parts, BOARD, rows, 5, NAMES).links == 0
    assert inv.find("part/", pk=pk)[0]["link"] == "https://mine"


def test_the_first_datasheet_wins_across_boards(inv):
    pk = inv.part("C77")
    parts = read_parts(inv)
    for name in ("a", "b"):
        board = replace(BOARD, ipn=f"P29-{name}", board=name)
        sync_bom(inv, parts, board, [row(design="C77", datasheet=f"https://x.test/{name}.pdf")], 5, NAMES)
    assert inv.find("part/", pk=pk)[0]["link"] == "https://x.test/a.pdf"


PICTURES = [f"P29-V1.3.1_{order}_{side}.png" for order in ("260131_Y35", "260601_Y4") for side in ("顶视图", "底视图")]


def test_every_order_attaches_both_sides_and_the_first_top_is_the_picture(inv, tmp_path):
    for name in PICTURES:
        (tmp_path / name).write_bytes(name.encode())
    result = sync(inv, images=tmp_path)
    assert (result.pictures, result.missing_pictures) == (5, [])
    assert (inv.board()["image"], inv.board()["content"]) == (f"/media/{PICTURES[0]}", PICTURES[0].encode())
    found = inv.find("attachment/", model_type="part", model_id=inv.board()["pk"])
    assert [a["content"] for a in found] == [name.encode() for name in PICTURES]
    assert [a["filename"] for a in found] == [
        f"P29_{order}_{side}.png" for order in ("260131_Y35", "260601_Y4") for side in ("top", "bottom")
    ]
    assert [a["comment"] for a in found[1:3]] == [
        "底视图，2026-01-31 23:12:00 ×5（甲 Y35），4层 0.8mm 绿色 沉金，实付 8",
        "顶视图，2026-06-01 00:05:00 ×10（乙 Y4），4层 1.0mm 绿色 有铅喷锡，实付 2.5",
    ]


def test_pictures_already_there_are_kept(inv, tmp_path):
    (tmp_path / PICTURES[0]).write_bytes(b"1")
    first = sync(inv, images=tmp_path)
    assert (first.pictures, first.missing_pictures) == (2, PICTURES[1:])
    (tmp_path / PICTURES[0]).write_bytes(b"2")
    inv.writes.clear()
    assert sync(inv, images=tmp_path).pictures == 0
    assert (inv.board()["content"], inv.writes) == (b"1", [])


def test_a_deleted_picture_comes_back_without_a_second_attachment(inv, tmp_path):
    for name in PICTURES:
        (tmp_path / name).write_bytes(name.encode())
    sync(inv, images=tmp_path)
    inv.board()["image"] = None
    assert sync(inv, images=tmp_path).pictures == 1
    assert inv.board()["content"] == PICTURES[0].encode()
    assert len(inv.rows["attachment/"]) == len(PICTURES)


def test_an_attachment_saved_under_another_name(inv, tmp_path, monkeypatch):
    """同名的文件还在磁盘上时，InvenTree 会给新文件加后缀；不报错的话每次导入都会再传一份。"""
    (tmp_path / PICTURES[1]).write_bytes(b"1")
    attach = inv.attach
    monkeypatch.setattr(inv, "attach", lambda *args: {**attach(*args), "filename": "P29_x7Yz.png"})
    with pytest.raises(InvenTreeError, match="没有保存 filename"):
        sync(inv, images=tmp_path)


def test_the_bottom_is_never_the_picture(inv, tmp_path):
    (tmp_path / PICTURES[1]).write_bytes(b"1")
    assert sync(inv, images=tmp_path).pictures == 1
    assert inv.board()["image"] is None


def test_without_a_directory_pictures_are_not_mentioned(inv):
    result = sync(inv)
    assert (result.pictures, result.missing_pictures) == (0, [])


def test_an_account_without_a_name(inv):
    with pytest.raises(ValueError, match="没有给出账号 2 的收货人，加上 --account 2=<名字>"):
        sync_bom(inv, read_parts(inv), BOARD, ROWS, 5, {1: "甲"})
    assert inv.writes == []


def test_a_field_that_is_not_saved(inv):
    """InvenTree 忽略不认识的字段，照样返回成功（spec §3.7）。"""
    inv.ignored = {"note"}
    with pytest.raises(InvenTreeError, match="没有保存 note"):
        sync(inv)


def test_an_interruption_can_be_resumed(inv):
    """在每一次写入的前后各中断一次，再运行的结果与不中断时相同。"""

    def prepared():
        client = FakeInvenTree()
        client.part("C1", stock=20)
        client.part("C2", stock=3)
        client.part("TB-3")
        sync(client, [row(design="C1", chosen=("TB-3",)), row(design="C2", chosen=("C1",))])
        client.writes.clear()
        return client

    def state(client):
        return client.bom(), client.parameters(), client.notes(), client.board()["bom_validated"]

    rows = [ROWS[0], row(design="TB-3", quantity=4), ROWS[2]]
    whole = prepared()
    sync(whole, rows)
    steps = 2 * len(whole.writes)
    assert steps > 10
    for step in range(1, steps + 1):
        client = prepared()
        client.interrupt_at = step
        with pytest.raises(Interrupted):
            sync(client, rows)
        client.interrupt_at = None
        sync(client, rows)
        assert state(client) == state(whole), step
