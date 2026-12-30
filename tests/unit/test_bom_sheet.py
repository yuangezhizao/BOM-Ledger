import json
from pathlib import Path

import openpyxl
import pytest

from bom_ledger.bom_sheet import CHOSEN, DEFAULT_COLUMNS, EXTRA_COLUMNS, REMARK, prepare_bom, read_bom
from tests.conftest import BOM_HEADER, bom_row


def cells(path):
    return [list(row) for row in openpyxl.load_workbook(path).worksheets[0].iter_rows(values_only=True)]


def test_reads_a_raw_export(make_sheet):
    [r] = read_bom(
        make_sheet([bom_row(2, "10uF", "C1,C2", **{"Supplier Part": "C96446", "Datasheet": "https://x/a.pdf"})])
    )
    assert (r.row, r.quantity, r.designators) == (2, 2, ("C1", "C2"))
    assert (r.comment, r.design, r.datasheet) == ("10uF", "C96446", "https://x/a.pdf")
    assert (r.chosen, r.remark, r.needed) == ((), "", True)


@pytest.mark.parametrize("text", ["C1\nTB-22", "C1,TB-22", "C1、TB-22", "C1；TB-22", " c1  tb-22 ", "C1 TB-22 C1"])
def test_several_chosen_numbers(make_sheet, text):
    assert read_bom(make_sheet([bom_row(1, "x", "R1", 选用=text)]))[0].chosen == ("C1", "TB-22")


@pytest.mark.parametrize("text", ["none", "KT0915", "", "C9900042517", "C9900183753", "C１２３"])
def test_other_supplier_parts_are_not_numbers(make_sheet, text):
    assert read_bom(make_sheet([bom_row(1, "x", "R1", **{"Supplier Part": text})]))[0].design is None


def test_not_needed(make_sheet):
    [r] = read_bom(make_sheet([bom_row(3, "Test-Point", "TP1,TP2,TP3", 选用="不需要")]))
    assert (r.needed, r.chosen) == (False, ())


def test_columns_are_found_by_name(make_bom, make_sheet):
    rows = [bom_row(1, "10k", "R1", 选用="C1", 备注="优惠券")]
    moved = make_bom(rows, "moved.xlsx", [*BOM_HEADER, REMARK, CHOSEN])
    assert read_bom(moved) == read_bom(make_sheet(rows))


def test_an_added_row_needs_only_quantity_and_chosen(make_sheet):
    [r] = read_bom(make_sheet([bom_row(1, 选用="TB-22-SKU-33")]))
    assert (r.designators, r.chosen) == ((), ("TB-22-SKU-33",))


def test_numbers_are_read_as_text(make_sheet):
    [r] = read_bom(make_sheet([bom_row(1, 301, "R1", Value=6.2)]))
    assert (r.comment, r.value) == ("301", "6.2")


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (bom_row(1, "x", "R1", 选用="富捷"), "「选用」中的「富捷」不是能买到的编号"),
        (bom_row(1, "x", "R1", 选用="不需要 C1"), "「选用」中的「不需要」不是能买到的编号"),
        (bom_row(1, "x", "R1", 选用="C9900042517"), "「选用」中的「C9900042517」不是能买到的编号"),
        (bom_row(0, "x", "R1"), "Quantity「0」不是正整数"),
        (bom_row("", "x", "R1"), "Quantity「」不是正整数"),
        (bom_row(1.5, "x", "R1"), "Quantity「1.5」不是正整数"),
        (bom_row(1, "", "R1"), "认不出是什么料"),
    ],
)
def test_errors_name_the_file_and_row(make_sheet, row, message):
    with pytest.raises(ValueError, match="P1-V1.xlsx 第 3 行") as error:
        read_bom(make_sheet([bom_row(1, "10k", "R9"), row]))
    assert message in str(error.value)


def test_missing_columns(make_bom):
    path = make_bom([bom_row(1, "x")], header=[c for c in BOM_HEADER if c not in ("Designator", "Supplier")])
    with pytest.raises(ValueError, match="缺列 Designator、Supplier"):
        read_bom(path)


def test_the_export_settings_give_the_columns_we_read():
    """docs/bom.md 让作者在嘉立创 EDA 中导入这份配置。"""
    settings = json.loads((Path(__file__).parents[2] / "docs/Config_BOM_2026-12-30.json").read_text(encoding="utf-8"))
    assert tuple(column["title"] for column in settings["BOM"]["ATTR"]) == (*DEFAULT_COLUMNS, *EXTRA_COLUMNS)


def test_adds_two_columns_after_comment(make_bom, tmp_path):
    raw = make_bom([bom_row(2, "10uF", "C1,C2", **{"Supplier Part": "C96446", "Description": "容值:10uF;"})])
    result = prepare_bom(raw, tmp_path / "out.xlsx")
    before, after = cells(raw), cells(tmp_path / "out.xlsx")
    assert after[0] == [*BOM_HEADER[:3], "选用", "备注", *BOM_HEADER[3:]]
    assert after[1][:3] + after[1][5:] == [value or None for value in before[1]]
    assert (len(after), result.rows, result.carried, result.lost) == (2, 1, 0, [])


def test_packages_stay_text(make_bom, tmp_path):
    """单元格格式为文本，在 Excel 中保存后不会变成 603。"""
    prepare_bom(make_bom([bom_row(1, "x", "R1", **{"Supplier Footprint": "0603"})]), tmp_path / "out.xlsx")
    cell = openpyxl.load_workbook(tmp_path / "out.xlsx").active.cell(2, 17)
    assert (cell.value, cell.number_format) == ("0603", "@")


def test_never_overwrites(make_bom, tmp_path):
    raw, out = make_bom([bom_row(1, "x", "R1")]), tmp_path / "out.xlsx"
    out.write_bytes(b"mine")
    with pytest.raises(ValueError, match="已存在，不覆盖"):
        prepare_bom(raw, out)
    assert out.read_bytes() == b"mine"


def test_a_filled_sheet_is_not_a_raw_export(make_bom, tmp_path):
    with pytest.raises(ValueError, match="已经是整理表"):
        prepare_bom(make_bom([bom_row(1, "x", "R1", 选用="C1")]), tmp_path / "out.xlsx")


def answers(path):
    return [(r.designators, r.chosen, r.remark) for r in read_bom(path)]


def test_carries_over_by_designator(make_bom, make_sheet, tmp_path):
    part = {"Supplier Part": "C96446"}
    old = make_sheet([bom_row(2, "10uF", "C1,C2", **part, 选用="C1525", 备注="优惠券")], "old.xlsx")
    raw = make_bom([bom_row(1, "10uF", "C1", **part), bom_row(2, "10uF", "C2,C3", **part)])
    result = prepare_bom(raw, tmp_path / "out.xlsx", old)
    assert answers(tmp_path / "out.xlsx") == [
        (("C1",), ("C1525",), "优惠券"),
        (("C2", "C3"), ("C1525",), "优惠券"),
    ]
    assert (result.carried, result.lost) == (2, [])


def test_reports_what_cannot_be_carried(make_bom, make_sheet, tmp_path):
    """位号没有了、同一行对应几种不同的选用、料换过了，都不带，逐条列出。"""
    old = make_sheet(
        [
            bom_row(1, "1k", "R1", 选用="C1"),
            bom_row(1, "2k", "R2", 选用="C2"),
            bom_row(1, "2k", "R3", 选用="C3"),
            bom_row(1, "3k", "R4", 选用="C4", 备注="淘宝"),
            bom_row(1, "4k", "R5"),
        ],
        "old.xlsx",
    )
    raw = make_bom([bom_row(2, "2k", "R2,R3"), bom_row(1, "33k", "R4"), bom_row(1, "4k", "R5")])
    result = prepare_bom(raw, tmp_path / "out.xlsx", old)
    assert [chosen for _, chosen, _ in answers(tmp_path / "out.xlsx")] == [(), (), ()]
    assert result.carried == 0
    assert result.lost == [
        "R1（1k）：选用 C1",
        "R2（2k）：选用 C2",
        "R3（2k）：选用 C3",
        "R4（3k）：选用 C4，备注 淘宝",
    ]


def test_added_rows_are_kept(make_bom, make_sheet, tmp_path):
    old = make_sheet([bom_row(1, "1k", "R1"), bom_row(1, 选用="TB-22", 备注="电池")], "old.xlsx")
    result = prepare_bom(make_bom([bom_row(1, "1k", "R1")]), tmp_path / "out.xlsx", old)
    assert answers(tmp_path / "out.xlsx") == [(("R1",), (), ""), ((), ("TB-22",), "电池")]
    assert (result.rows, result.carried, result.lost) == (2, 1, [])


def test_a_sheet_without_rows(make_bom, tmp_path):
    """空表会清空已有的 BOM。"""
    empty = make_bom([], header=[*BOM_HEADER, CHOSEN, REMARK])
    with pytest.raises(ValueError, match="P1-V1.xlsx：表头下面没有数据"):
        read_bom(empty)
    with pytest.raises(ValueError, match="没有数据"):
        prepare_bom(make_bom([]), tmp_path / "out.xlsx")


def test_two_columns_of_the_same_name(make_bom):
    path = make_bom([bom_row(1, "x", "R1", 选用="不需要")], header=[*BOM_HEADER, CHOSEN, REMARK, CHOSEN])
    with pytest.raises(ValueError, match="有几列都叫 选用"):
        read_bom(path)


def test_rows_shorter_than_the_header(tmp_path):
    """有的软件导出时不写表格的大小，也省略行尾的空单元格。"""
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet()
    ws.append([*BOM_HEADER[:3], CHOSEN, REMARK, *BOM_HEADER[3:]])
    ws.append([None, 1, None, "TB-22"])
    path = tmp_path / "short.xlsx"
    wb.save(path)
    [r] = read_bom(path)
    assert (r.quantity, r.chosen, r.design, r.designators) == (1, ("TB-22",), None, ())


def test_text_that_looks_like_a_formula(make_bom, make_sheet, tmp_path):
    old = make_sheet([bom_row(1, "=5V", "R1", 选用="C1", 备注="=优惠券")], "old.xlsx")
    wb = openpyxl.load_workbook(old)
    for cell in wb.active[2]:
        cell.data_type = "s" if isinstance(cell.value, str) else cell.data_type
    wb.save(old)
    raw = make_bom([bom_row(1, "=5V", "R1")])
    wb = openpyxl.load_workbook(raw)
    wb.active["C2"].data_type = "s"
    wb.save(raw)
    result = prepare_bom(raw, tmp_path / "out.xlsx", old)
    [r] = read_bom(tmp_path / "out.xlsx")
    assert (r.comment, r.remark, result.carried, result.lost) == ("=5V", "=优惠券", 1, [])


def test_short_numbers_that_start_alike_are_real(make_sheet):
    rows = [bom_row(1, "x", f"R{i}", **{"Supplier Part": code}) for i, code in enumerate(("C99000", "C99001234"))]
    assert [r.design for r in read_bom(make_sheet(rows))] == ["C99000", "C99001234"]


@pytest.mark.parametrize("answer", ["不需要", "C2"])
@pytest.mark.parametrize("value", ["1k", "10k"])
def test_merged_rows_are_not_answered_by_one_of_them(make_bom, make_sheet, tmp_path, answer, value):
    """R2 原来没有填过；合并后照搬 R1 的，会漏掉 R2 的料，或让它用没有确认过的料。"""
    old = make_sheet([bom_row(1, "1k", "R1", 选用=answer), bom_row(1, value, "R2")], "old.xlsx")
    result = prepare_bom(make_bom([bom_row(2, "1k", "R1,R2")]), tmp_path / "out.xlsx", old)
    [r] = read_bom(tmp_path / "out.xlsx")
    assert (r.needed, r.chosen, result.carried, result.lost) == (True, (), 0, [f"R1（1k）：选用 {answer}"])


def test_a_designator_filled_in_twice(make_bom, make_sheet, tmp_path):
    old = make_sheet([bom_row(1, "1k", "R1", 选用="C1"), bom_row(1, "1k", "R1", 选用="C2")], "old.xlsx")
    result = prepare_bom(make_bom([bom_row(1, "1k", "R1")]), tmp_path / "out.xlsx", old)
    assert (result.carried, result.lost) == (0, ["R1（1k）：选用 C1", "R1（1k）：选用 C2"])


@pytest.mark.parametrize("column", ["Comment", "Footprint", "Value", "Manufacturer Part", "Supplier Part"])
def test_a_changed_part_is_not_carried(make_bom, make_sheet, tmp_path, column):
    before = bom_row(1, "1k", "R1", **{"Footprint": "R0603", "Value": "1k", "Manufacturer Part": "M1"})
    old = make_sheet([{**before, "选用": "C1"}], "old.xlsx")
    result = prepare_bom(make_bom([{**before, column: "C7"}]), tmp_path / "out.xlsx", old)
    assert (result.carried, len(result.lost)) == (0, 1)


def test_a_number_that_does_not_match_the_value(make_sheet):
    """当作没有编号；作者可以在「选用」中填，编号本来就对时填同一个。"""
    part = {"Supplier Part": "C188363", "Description": "阻值:10kΩ;", "Datasheet": "https://x.test/a.pdf"}
    rows = [
        bom_row(2, "5.1k", "R1,R2", **part),
        bom_row(1, "10k", "R3", **part),
        bom_row(1, "5.1k", "R4", **part, 选用="C188363"),
        bom_row(1, "5.1k", "R5", **part, 选用="不需要"),
        bom_row(1, "", "R6", **part, Value="5.1k"),
        bom_row(1, "5.1k", "R7", **part, 选用="C25905"),
    ]
    found = read_bom(make_sheet(rows))
    assert [(r.design, bool(r.doubt), r.datasheet) for r in found] == [
        (None, True, ""),
        ("C188363", False, "https://x.test/a.pdf"),
        ("C188363", False, "https://x.test/a.pdf"),
        ("C188363", False, "https://x.test/a.pdf"),
        (None, True, ""),
        (None, False, ""),
    ]


def test_a_row_that_is_not_needed_still_disproves_the_others(make_sheet):
    """不需要的行只影响自己：它的值不同，说明这个编号仍不可信，填对过的行也不能换回去。"""
    part = {"Supplier Part": "C1653"}
    rows = [
        bom_row(1, "12pF", "C40", **part),
        bom_row(1, "12pF", "C42", **part, 选用="C1547"),
        bom_row(1, "1uF", "C41", **part, 选用="不需要"),
    ]
    found = read_bom(make_sheet(rows))
    reason = "编号 C1653 同时用在 12pF、1uF 上"
    assert [(r.design, r.chosen, r.doubt, r.needed) for r in found] == [
        (None, (), reason, True),
        (None, ("C1547",), "", True),
        ("C1653", (), "", False),
    ]


def test_a_raw_export_is_not_a_sheet(make_bom, tmp_path):
    raw = make_bom([bom_row(1, "x", "R1")], "raw.xlsx")
    with pytest.raises(ValueError, match="raw.xlsx：缺列 选用、备注"):
        read_bom(raw)
    with pytest.raises(ValueError, match="raw.xlsx：缺列 选用、备注"):
        prepare_bom(make_bom([bom_row(1, "x", "R1")]), tmp_path / "out.xlsx", raw)


@pytest.mark.parametrize("column", [CHOSEN, REMARK])
def test_a_sheet_without_the_columns_to_fill_in(make_bom, tmp_path, column):
    """列名改错时当成没有填，会删掉已经导入的行，--from 也会丢掉填过的。"""
    header = [name for name in (*BOM_HEADER, CHOSEN, REMARK) if name != column]
    path = make_bom([bom_row(1, "x", "R1")], "renamed.xlsx", [*header, "选料"])
    with pytest.raises(ValueError, match=f"renamed.xlsx：缺列 {column}"):
        read_bom(path)
    with pytest.raises(ValueError, match=f"renamed.xlsx：缺列 {column}"):
        prepare_bom(make_bom([bom_row(1, "x", "R1")]), tmp_path / "out.xlsx", path)


@pytest.mark.parametrize(("answer", "carried"), [("不需要", 0), ("C2", 1)])
def test_a_new_designator_is_not_ruled_out_with_the_old_one(make_bom, make_sheet, tmp_path, answer, carried):
    old = make_sheet([bom_row(1, "1k", "R1", 选用=answer)], "old.xlsx")
    result = prepare_bom(make_bom([bom_row(2, "1k", "R1,R2")]), tmp_path / "out.xlsx", old)
    [r] = read_bom(tmp_path / "out.xlsx")
    assert (r.needed, result.carried, len(result.lost)) == (True, carried, 1 - carried)
