import zipfile

import openpyxl
import pytest
import xlwt

from bom_ledger import sheets


def test_xlsx_workbook_is_closed_after_reading(tmp_path, monkeypatch):
    path = tmp_path / "rows.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["a", 1])
    wb.save(path)

    closed = []
    real_load = openpyxl.load_workbook

    def load_and_watch(*args, **kwargs):
        book = real_load(*args, **kwargs)
        real_close = book.close
        book.close = lambda: (closed.append(True), real_close())
        return book

    monkeypatch.setattr(sheets.openpyxl, "load_workbook", load_and_watch)
    assert sheets.read_rows(path) == [["a", 1]]
    assert closed == [True]


def test_xls_rows_come_from_the_first_sheet(tmp_path):
    book = xlwt.Workbook()
    first = book.add_sheet("first")
    first.write(0, 0, "订单编号")
    first.write(0, 2, 3)
    book.add_sheet("second").write(0, 0, "ignored")
    path = tmp_path / "rows.xls"
    book.save(str(path))
    assert sheets.read_rows(path) == [["订单编号", "", 3.0]]


@pytest.mark.parametrize(
    ("value", "expected"), [(None, True), ("", True), (" \t", True), (0, False), (0.0, False), ("0", False)]
)
def test_blank(value, expected):
    assert sheets.blank(value) is expected


@pytest.mark.parametrize("name", ["orders.xls", "orders.xlsx", "orders.csv"])
def test_a_file_that_is_not_a_workbook_names_the_file(tmp_path, name):
    path = tmp_path / name
    path.write_text("订单编号,订单状态\n")
    with pytest.raises(ValueError, match=rf"{name}：不是有效的 \.xls 或 \.xlsx 文件"):
        sheets.read_rows(path)


def _truncated_xls(path):
    path.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + b"truncated")


def _zip_without_workbook(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("readme.txt", "hi")


def _ooxml_without_workbook(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")


def _xlsx_with_truncated_sheet(path):
    whole = path.with_name("whole.xlsx")
    wb = openpyxl.Workbook()
    for i in range(50):
        wb.active.append(["订单编号", i])
    wb.save(whole)
    with zipfile.ZipFile(whole) as src, zipfile.ZipFile(path, "w") as out:
        for item in src.infolist():
            data = src.read(item.filename)
            out.writestr(item, data[: len(data) // 2] if item.filename == "xl/worksheets/sheet1.xml" else data)


@pytest.mark.parametrize(
    ("name", "make"),
    [
        ("orders.xls", _truncated_xls),
        ("orders.xlsx", _zip_without_workbook),
        ("other.xlsx", _ooxml_without_workbook),
        ("sheet.xlsx", _xlsx_with_truncated_sheet),
    ],
    ids=["truncated-xls", "zip", "ooxml-without-workbook", "truncated-sheet"],
)
def test_a_damaged_workbook_names_the_file(tmp_path, name, make):
    path = tmp_path / name
    make(path)
    with pytest.raises(ValueError, match=rf"{name}：不是有效的 \.xls 或 \.xlsx 文件"):
        sheets.read_rows(path)


def test_a_missing_file_is_not_reported_as_a_bad_workbook(tmp_path):
    with pytest.raises(FileNotFoundError):
        sheets.read_rows(tmp_path / "missing.xlsx")
