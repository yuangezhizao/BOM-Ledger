import csv
from dataclasses import replace
from decimal import Decimal

import pytest
from click.testing import CliRunner

from bom_ledger.archive import INDEX_NAME, ITEM_COLUMNS, ORDER_COLUMNS, archive_orders
from bom_ledger.cli import main
from bom_ledger.lcsc_orders import CANCELLED, SHIPPED, OrderLine, read_order_file

SIGNED = "2026/12/01 10:00"
PRIVATE = {
    "收货人": "张三",
    "快递单号": "JDVC0000000001",
    "发票号": "26957000000000000001",
    "开票时间": "2026/12/02 10:00",
}


def line(
    order_no, c_code, received_at=SIGNED, status=SHIPPED, price="0.0005882353", subtotal="0.01", freight=0, quantity=17
):
    return OrderLine(
        order_no,
        status,
        "2026/11/27 11:11",
        c_code,
        "FOJAN(富捷)",
        "贴片电阻",
        "厚膜电阻 31.6kΩ",
        "FRC0603F3162TS",
        "0603",
        quantity,
        Decimal(price),
        received_at,
        unit="个",
        subtotal=subtotal,
        shipped_at="2026/11/28 15:27",
        courier="",
        tracking_no="JDVC0000000001",
        invoice_no="2695",
        invoiced_at="2026/12/02 10:00",
        bom_tag="运费已退",
        freight=Decimal(freight),
    )


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def test_signed_orders_are_written_with_export_column_names(tmp_path):
    lines = [
        line("SO-A", "C1", freight=3),
        line("SO-A", "C2", price="1E-7", subtotal="0.0000017"),
        line("SO-B", "C3", received_at=None),
        line("SO-C", "C4", status=CANCELLED, received_at=None),
    ]
    result = archive_orders(lines, tmp_path)
    assert (result.written, result.unchanged) == (1, 0)
    assert sorted(p.name for p in (tmp_path / "orders").iterdir()) == ["SO-A.csv"]
    assert read(tmp_path / "orders" / "SO-A.csv") == [
        ITEM_COLUMNS,
        [
            "C1",
            "FOJAN(富捷)",
            "贴片电阻",
            "厚膜电阻 31.6kΩ",
            "FRC0603F3162TS",
            "0603",
            "17",
            "个",
            "0.0005882353",
            "0.01",
        ],
        [
            "C2",
            "FOJAN(富捷)",
            "贴片电阻",
            "厚膜电阻 31.6kΩ",
            "FRC0603F3162TS",
            "0603",
            "17",
            "个",
            "0.0000001",
            "0.0000017",
        ],
    ]
    assert read(tmp_path / INDEX_NAME) == [
        ORDER_COLUMNS,
        ["SO-A", SHIPPED, "2026/11/27 11:11", "2026/11/28 15:27", "", SIGNED, "运费已退", "0.0100017", "3"],
    ]


def test_private_columns_never_reach_the_archive(order_file, tmp_path):
    import openpyxl

    from tests.conftest import ORDER_HEADER

    wb = openpyxl.load_workbook(order_file)
    for row in range(3, wb.active.max_row + 1):
        for title, value in PRIVATE.items():
            wb.active.cell(row, ORDER_HEADER.index(title) + 1, value)
    wb.save(order_file)
    archive_orders(read_order_file(order_file), tmp_path / "out")
    text = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "out").rglob("*.csv"))
    assert "SO-T1" in text
    for value in PRIVATE.values():
        assert value not in text


def test_second_run_is_unchanged_and_new_orders_are_added_to_the_index(tmp_path):
    archive_orders([line("SO-B", "C1")], tmp_path)
    before = (tmp_path / "orders" / "SO-B.csv").read_bytes()
    result = archive_orders([line("SO-A", "C2"), line("SO-B", "C1")], tmp_path)
    assert (result.written, result.unchanged) == (1, 1)
    assert (tmp_path / "orders" / "SO-B.csv").read_bytes() == before
    assert [row[0] for row in read(tmp_path / INDEX_NAME)[1:]] == ["SO-A", "SO-B"]
    assert b"\r" not in (tmp_path / INDEX_NAME).read_bytes()
    assert not (tmp_path / INDEX_NAME).read_bytes().startswith(b"\xef\xbb\xbf")


def test_changed_order_fails_without_writing_anything(tmp_path):
    archive_orders([line("SO-B", "C1")], tmp_path)
    snapshot = {p: p.read_bytes() for p in tmp_path.rglob("*.csv")}
    with pytest.raises(ValueError, match=r"SO-B\.csv：已归档的内容与本次导出不同"):
        archive_orders([line("SO-A", "C2"), line("SO-B", "C1", quantity=16)], tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.csv")} == snapshot


def test_changed_index_row_fails(tmp_path):
    archive_orders([line("SO-B", "C1")], tmp_path)
    with pytest.raises(ValueError, match=r"orders\.csv：订单 SO-B 的一行与本次导出不同"):
        archive_orders([line("SO-B", "C1", freight=1)], tmp_path)


def test_non_numeric_subtotal_is_a_one_line_error(tmp_path):
    with pytest.raises(ValueError, match="订单 SO-A 商品编号 C1 的小计金额「abc」不是数字"):
        archive_orders([line("SO-A", "C1", subtotal="abc")], tmp_path)
    assert not tmp_path.joinpath("orders").exists()


def test_cli_archives_without_connecting(order_file, tmp_path, monkeypatch):
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    monkeypatch.delenv("INVENTREE_API_TOKEN", raising=False)
    result = CliRunner().invoke(main, ["archive-orders", str(order_file), "--out", str(tmp_path / "lcsc")])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "已签收订单 1，新写入 1，已存在且相同 0"
    assert read(tmp_path / "lcsc" / INDEX_NAME)[1][-1] == "3"


def test_index_is_in_the_order_of_purchase(tmp_path):
    """订单编号的字符串顺序与下单时间不完全一致。"""

    def signed(order_no, ordered_at):
        return replace(line(order_no, "C1"), ordered_at=ordered_at)

    archive_orders([signed("SO-1", "2026/02/01 00:00"), signed("SO-2", "2026/01/01 00:00")], tmp_path / "lcsc")
    index = (tmp_path / "lcsc/orders.csv").read_text(encoding="utf-8").splitlines()
    assert [row.split(",")[0] for row in index[1:]] == ["SO-2", "SO-1"]
