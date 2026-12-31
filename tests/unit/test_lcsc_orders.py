from decimal import Decimal

import openpyxl
import pytest
import xlwt

from bom_ledger.lcsc_orders import CANCELLED, read_order_file, read_order_files
from tests.conftest import ORDER_HEADER, fee_row, order_row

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
    assert (first.brand, first.category, first.model, first.package) == (
        "FOJAN(富捷)",
        "贴片电阻",
        "FRC0603F1001TS",
        "0603",
    )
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


@pytest.mark.parametrize(
    ("quantity", "price"),
    [(None, 0.1), ("十", 0.1), (0, 0.1), (10.5, 0.1), (10, None), (10, "abc"), (10, "NaN"), (10, -0.1)],
)
def test_bad_quantity_or_price_names_the_file_and_part(make_order_file, quantity, price):
    row = list(_line("已发货"))
    row[8], row[9] = quantity, price
    path = make_order_file("bad-number.xlsx", tuple(row))
    with pytest.raises(
        ValueError, match=r"bad-number\.xlsx：商品编号 C88000000009 的订购数量不是正整数或单价不是非负数"
    ):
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
        pytest.param(_line(CANCELLED), _line("已发货", SIGNED_AT), id="invoiced-beats-cancelled"),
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


@pytest.mark.parametrize("fresh_last", [True, False], ids=["fresh-last", "fresh-first"])
def test_overlapping_exports_take_the_whole_order_from_the_furthest_along_file(make_order_file, fresh_last):
    """在途时部分退款或缺货：新导出的数量变小、少一行，旧导出的行都不留下。"""

    def row(c_code, quantity, status, received=None):
        return ("SO-T9", status, c_code, "B", "C", "N", "M", "0603", quantity, 0.1, received)

    stale = make_order_file("stale.xlsx", row("C1", 100, "开始打包"), row("C2", 5, "开始打包"))
    fresh = make_order_file("fresh.xlsx", row("C1", 17, "已发货", SIGNED_AT))
    paths = [stale, fresh] if fresh_last else [fresh, stale]
    assert [(line.c_code, line.quantity) for line in read_order_files(paths)] == [("C1", 17)]


@pytest.mark.parametrize("fresh_last", [True, False], ids=["fresh-last", "fresh-first"])
@pytest.mark.parametrize(
    "fresh",
    [
        pytest.param([("C1", 17, "已发货")], id="shipped"),
        pytest.param([("C1", 17, "已发货"), ("C2", 5, CANCELLED)], id="shipped-with-the-cancelled-line"),
        pytest.param([("C1", 100, CANCELLED), ("C2", 5, CANCELLED)], id="cancelled-as-a-whole"),
    ],
)
def test_a_partly_cancelled_order_is_not_ahead_of_a_newer_export(make_order_file, fresh, fresh_last):
    """只取消了部分商品的订单仍在进行，进度看没取消的商品。"""

    def rows(lines):
        return [
            ("SO-T9", status, c_code, "B", "C", "N", "M", "0603", quantity, 0.1, None)
            for c_code, quantity, status in lines
        ]

    stale_path = make_order_file("stale.xlsx", *rows([("C1", 100, "开始打包"), ("C2", 5, CANCELLED)]))
    fresh_path = make_order_file("fresh.xlsx", *rows(fresh))
    paths = [stale_path, fresh_path] if fresh_last else [fresh_path, stale_path]
    assert [(line.c_code, line.quantity, line.status) for line in read_order_files(paths)] == fresh


def test_a_partly_signed_order_names_the_file_and_the_order(make_order_file):
    path = make_order_file("mixed.xlsx", _line("已发货", SIGNED_AT), _line("已发货"))
    with pytest.raises(ValueError, match=r"mixed\.xlsx：订单 SO-T9 .*签收"):
        read_order_file(path)


def test_a_cancelled_line_does_not_count_as_unsigned(make_order_file):
    path = make_order_file("partly-cancelled.xlsx", _line("已发货", SIGNED_AT), _line(CANCELLED))
    assert [line.status for line in read_order_file(path)] == ["已发货", CANCELLED]


@pytest.mark.parametrize("cancelled_last", [True, False], ids=["cancelled-last", "cancelled-first"])
@pytest.mark.parametrize(("received", "invoice"), [(None, "2695"), (SIGNED_AT, None)], ids=["unsigned", "uninvoiced"])
def test_a_cancelled_order_beats_one_that_is_not_both_signed_and_invoiced(
    make_order_file, received, invoice, cancelled_last
):
    """还没收货的订单整单取消时，与以前的导出一起传也要取消，否则一直显示在途。"""
    paths = [
        make_order_file("before.xlsx", _line("已发货", received), 发票号=invoice),
        make_order_file("cancelled.xlsx", _line(CANCELLED)),
    ]
    [line] = read_order_files(paths if cancelled_last else paths[::-1])
    assert line.status == CANCELLED


@pytest.mark.parametrize("invoiced_last", [True, False], ids=["invoiced-last", "invoiced-first"])
def test_an_export_with_the_invoice_beats_one_without(tmp_path, invoiced_last):
    """否则先读新导出、后读旧导出时，订单会一直等发票。发票号可以只在后面的行。"""
    paths = []
    for name, invoice in (("without", None), ("invoiced", "2695")):
        paths.append(tmp_path / f"{name}.xlsx")
        rows = [order_row(*_line("已发货", SIGNED_AT), 发票号=no) for no in (None, invoice)]
        _sheet(paths[-1], ORDER_HEADER, *rows)
    lines = read_order_files(paths if invoiced_last else paths[::-1])
    assert [line.invoice_no for line in lines] == ["", "2695"]


def test_overlapping_exports_with_equal_progress_take_the_later_file(make_order_file):
    first = make_order_file("first.xlsx", _line("立创商城处理中"))
    second = make_order_file("second.xlsx", _line("开始打包"))
    assert [line.status for line in read_order_files([first, second])] == ["开始打包"]
    assert [line.status for line in read_order_files([second, first])] == ["立创商城处理中"]


def test_fee_row_is_freight_of_the_order_just_before_it(order_file):
    lines = read_order_file(order_file)
    assert {line.order_no: line.freight for line in lines} == {"SO-T1": Decimal(3), "SO-T2": 0, "SO-T3": 0}
    assert all(isinstance(line.freight, Decimal) for line in lines)


def test_new_columns_are_read_as_text(make_order_file):
    row = (*_line("已发货", SIGNED_AT),)
    path = make_order_file("cols.xlsx", row)
    wb = openpyxl.load_workbook(path)
    values = {
        "商品单位": "个",
        "小计金额（人民币含税）": 1,
        "发货日期": "2026/10/08 15:27",
        "快递公司": "顺丰微小件",
        "快递单号": "SF0000000000001",
        "发票号": "26957000000211217591",
        "开票时间": "2026/10/20 10:00",
        "bom标识": "运费已退",
    }
    for title, value in values.items():
        wb.active.cell(3, ORDER_HEADER.index(title) + 1, value)
    wb.save(path)
    [line] = read_order_file(path)
    assert (
        line.unit,
        line.subtotal,
        line.shipped_at,
        line.courier,
        line.tracking_no,
        line.invoiced_at,
        line.bom_tag,
    ) == ("个", "1", "2026/10/08 15:27", "顺丰微小件", "SF0000000000001", "2026/10/20 10:00", "运费已退")
    assert line.invoice_no == "26957000000211217591"


def test_paid_amount_column_wins_for_fee_rows(tmp_path):
    header = [*ORDER_HEADER, "实付金额"]
    item = order_row("SO-T7", "已发货", "C88000000007", "B", "C", "N", "M", "0603", 10, 0.1) + [1.0]
    path = _sheet(tmp_path / "paid.xlsx", [None, "￥1"], header, item, fee_row(2, header, column="实付金额"))
    assert [line.freight for line in read_order_file(path)] == [Decimal(2)]


def test_fee_rows_of_one_order_add_up(tmp_path):
    item = order_row("SO-T7", "已发货", "C88000000007", "B", "C", "N", "M", "0603", 10, 0.1)
    path = _sheet(tmp_path / "two-fees.xlsx", [None, "￥1"], ORDER_HEADER, item, fee_row(1), fee_row(0.5))
    assert [line.freight for line in read_order_file(path)] == [Decimal("1.5")]


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        pytest.param([fee_row(1)], "出现在第一个商品行之前", id="fee-before-items"),
        pytest.param(["item", fee_row(None)], "没有非负的金额", id="fee-without-amount"),
        pytest.param(["item", fee_row(1, name="价外费用（包装费）")], "不是已知的费用行", id="unknown-fee"),
    ],
)
def test_bad_fee_rows_name_the_file(tmp_path, rows, message):
    item = order_row("SO-T7", "已发货", "C88000000007", "B", "C", "N", "M", "0603", 10, 0.1)
    rows = [item if r == "item" else r for r in rows]
    path = _sheet(tmp_path / "bad-fee.xlsx", [None, "￥1"], ORDER_HEADER, *rows)
    with pytest.raises(ValueError, match=rf"bad-fee\.xlsx：.*{message}"):
        read_order_file(path)


def test_overlapping_exports_keep_the_freight_of_the_chosen_file(make_order_file, tmp_path):
    item = order_row("SO-T7", "已发货", "C88000000007", "B", "C", "N", "M", "0603", 10, 0.1, None)
    charged = _sheet(tmp_path / "charged.xlsx", [None, "￥1"], ORDER_HEADER, item, fee_row(9))
    signed = order_row("SO-T7", "已发货", "C88000000007", "B", "C", "N", "M", "0603", 10, 0.1, SIGNED_AT)
    refunded = _sheet(tmp_path / "refunded.xlsx", [None, "￥1"], ORDER_HEADER, signed)
    for paths in ([charged, refunded], [refunded, charged]):
        [line] = read_order_files(paths)
        assert (line.received_at, line.freight) == (SIGNED_AT, 0)
