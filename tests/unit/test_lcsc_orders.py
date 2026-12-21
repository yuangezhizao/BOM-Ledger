from decimal import Decimal

import openpyxl
import pytest
import xlwt

from bom_ledger.lcsc_orders import CANCELLED, read_order_file, read_order_files
from tests.conftest import ORDER_HEADER, order_row

SIGNED_AT = "2026/10/10 11:13"


def _sheet(path, *rows):
    wb = openpyxl.Workbook()
    for row in rows:
        wb.active.append(row)
    wb.save(path)
    return path


def test_missing_header_row_names_the_file(tmp_path):
    path = _sheet(tmp_path / "not-an-order-export.xlsx", ["合计", "￥9.99"], ["C88000000001", 10])
    with pytest.raises(ValueError, match=r"not-an-order-export\.xlsx：前 10 行中没有含「订单编号」的表头行"):
        read_order_file(path)


def test_missing_column_names_the_file(tmp_path):
    path = _sheet(tmp_path / "truncated.xlsx", ["订单编号", "订单状态"])
    with pytest.raises(ValueError, match=r"truncated\.xlsx：表头行缺少列 下单时间、商品编号、.*、签收日期"):
        read_order_file(path)


def test_reads_item_rows_and_drops_total_and_fee_rows(order_file):
    lines = read_order_file(order_file)
    assert [line.c_code for line in lines] == ["C88000000001", "C88000000002", "C88000000003", "C88000000004"]
    first = lines[0]
    assert (first.order_no, first.status, first.ordered_at) == ("SO-T1", "已发货", "2026/09/04 23:39")
    assert (first.brand, first.category, first.model, first.package) == ("FOJAN(富捷)", "贴片电阻", "FRC0603F1001TS", "0603")
    assert first.name == "1kΩ ±1% 100mW 厚膜电阻 编带"
    assert first.quantity == 200
    assert first.unit_price == Decimal("0.00818")
    assert first.received_at == SIGNED_AT
    assert lines[2].received_at is None
    assert (lines[3].order_no, lines[3].status) == ("SO-T3", CANCELLED)


def test_xls_export_reads_the_same_as_xlsx(order_file, tmp_path):
    book = xlwt.Workbook()
    sheet = book.add_sheet("Sheet1")
    for r, row in enumerate(openpyxl.load_workbook(order_file).active.iter_rows(values_only=True)):
        for c, value in enumerate(row):
            if value is not None:
                sheet.write(r, c, value)
    path = tmp_path / "orders.xls"
    book.save(str(path))
    assert read_order_file(path) == read_order_file(order_file)


def test_ragged_short_row_reads_missing_trailing_cells_as_empty(tmp_path, monkeypatch):
    row = order_row("SO-T5", "开始打包", "C88000000005", "B", "C", "N", 0, "0603", 10, 0.1)
    short = row[: ORDER_HEADER.index("单价（人民币含税）") + 1]
    monkeypatch.setattr("bom_ledger.lcsc_orders.read_rows", lambda path: [[None, "￥1.00"], ORDER_HEADER, short])
    [line] = read_order_file(tmp_path / "ragged.xlsx")
    assert (line.order_no, line.status, line.c_code, line.quantity) == ("SO-T5", "开始打包", "C88000000005", 10)
    assert line.model == "0"
    assert line.received_at is None


@pytest.mark.parametrize(("column", "title"), [(0, "订单编号"), (1, "订单状态")])
def test_item_row_without_order_number_or_status_names_the_file(make_order_file, column, title):
    row = list(_line("开始打包"))
    row[column] = "  " if column else None
    path = make_order_file("blank-status.xlsx", row)
    with pytest.raises(ValueError, match=rf"blank-status\.xlsx：商品编号 C88000000009 的行缺少{title}"):
        read_order_file(path)


def test_overlapping_exports_are_deduplicated(order_file):
    assert len(read_order_files([order_file, order_file])) == 4


@pytest.mark.parametrize(("quantity", "price"), [(None, 0.1), ("十", 0.1), (0, 0.1), (10.5, 0.1), (10, None), (10, "abc"), (10, "NaN"), (10, -0.1)])
def test_bad_quantity_or_price_names_the_file_and_part(make_order_file, quantity, price):
    row = list(_line("已发货"))
    row[8], row[9] = quantity, price
    path = make_order_file("bad-number.xlsx", tuple(row))
    with pytest.raises(ValueError, match=r"bad-number\.xlsx：商品编号 C88000000009 的订购数量不是正整数或单价不是非负数"):
        read_order_files([path])


def test_zero_price_is_accepted(make_order_file):
    row = list(_line("已发货"))
    row[9] = 0
    [line] = read_order_files([make_order_file("free.xlsx", tuple(row))])
    assert line.unit_price == 0


def _line(status, received=None):
    return ("SO-T9", status, "C88000000009", "B", "C", "N", "M", "0603", 10, 0.1, received)


@pytest.mark.parametrize(
    ("stale", "fresh"),
    [
        pytest.param(_line("开始打包"), _line("已发货"), id="shipped-beats-unshipped"),
        pytest.param(_line("已发货"), _line("已发货", SIGNED_AT), id="signed-beats-shipped"),
        pytest.param(_line("开始打包"), _line(CANCELLED), id="cancelled-beats-unshipped"),
        pytest.param(_line("已发货"), _line(CANCELLED), id="cancelled-beats-shipped"),
        pytest.param(_line(CANCELLED), _line("已发货", SIGNED_AT), id="signed-beats-cancelled"),
    ],
)
@pytest.mark.parametrize("fresh_last", [True, False], ids=["fresh-last", "fresh-first"])
def test_overlapping_exports_keep_the_furthest_along_line(make_order_file, stale, fresh, fresh_last):
    stale_path = make_order_file("stale.xlsx", stale)
    fresh_path = make_order_file("fresh.xlsx", fresh)
    paths = [stale_path, fresh_path] if fresh_last else [fresh_path, stale_path]
    [line] = read_order_files(paths)
    assert (line.status, line.received_at) == (fresh[1], fresh[10])


def test_rows_with_the_same_key_in_one_export_are_all_kept(make_order_file):
    path = make_order_file("orders.xlsx", _line("已发货"), _line("已发货"))
    assert len(read_order_files([path])) == 2


def test_overlapping_exports_pair_rows_with_the_same_key_by_occurrence(make_order_file):
    stale = make_order_file("stale.xlsx", _line("已发货"), _line("已发货"))
    fresh = make_order_file("fresh.xlsx", _line("已发货", SIGNED_AT), _line("已发货", SIGNED_AT))
    assert [line.received_at for line in read_order_files([fresh, stale])] == [SIGNED_AT, SIGNED_AT]


def test_overlapping_exports_with_equal_progress_take_the_later_file(make_order_file):
    first = make_order_file("first.xlsx", _line("立创商城处理中"))
    second = make_order_file("second.xlsx", _line("开始打包"))
    assert [line.status for line in read_order_files([first, second])] == ["开始打包"]
    assert [line.status for line in read_order_files([second, first])] == ["立创商城处理中"]
