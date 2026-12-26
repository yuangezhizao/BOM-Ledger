import csv
from dataclasses import replace

import pytest

from bom_ledger.taobao_archive import COLUMNS, archive_taobao
from tests.unit.test_taobao_sync import line, order, row

ROWS = [row("1", pack="100"), row("2", action="跳过", code="", 商品名称="私人商品2"), row("3", code="TB-3")]
ORDERS = [
    order("1009", lines=[line("1")], at="2026-05-01 00:00:00"),
    order(
        "1001",
        lines=[line("1", 2, "5.00"), line("2", price="30.00")],
        paid="43.00",
        freight="3.00",
        platform="天猫",
        total="50.00",
        discount="7.00",
    ),
    order("1002", lines=[line("2")]),
    order("1003", "卖家已发货", tracking_no="78001"),
    order("1004", "交易关闭"),
    order("1005", lines=[line("1"), line("9")], paid="2.00"),
]


def read(path):
    return list(csv.reader(path.read_text(encoding="utf-8").splitlines()))


def test_one_file_per_account_in_the_order_of_purchase(tmp_path):
    r = archive_taobao(ORDERS, ROWS, "1", tmp_path)
    assert (r.written, r.unchanged) == (2, 0)
    assert sorted(p.name for p in tmp_path.rglob("*.*")) == ["account-1.csv", "parts.csv"]
    header, first, second = read(tmp_path / "account-1.csv")
    assert dict(zip(header, first, strict=True)) == {
        "订单号": "1001",
        "订单提交时间": "2026-04-07 12:00:00",
        "订单状态": "交易成功",
        "店铺名称": "测试电子",
        "商品名称": "商品1",
        "商品链接": "https://detail.tmall.com/item.htm?id=1",
        "型号款式": "",
        "商品数量": "2",
        "商品金额": "5.00",
        "实付金额": "43.00",
        "运费": "3.00",
        "物流公司": "",
        "平台": "天猫",
        "总价": "50.00",
        "优惠": "7.00",
        "优惠前单价": "",
        "商品 ID": "1",
        "skuId": "",
        "子订单号": "",
        "编号": "C81",
        "每件个数": "100",
        "入库数量": "200",
        "入账金额": "10.00",
    }
    assert second[:2] == ["1009", "2026-05-01 00:00:00"]


def test_the_first_columns_are_those_of_the_export_in_order():
    """淘宝导出的 13 列中只有物流单号不归档。"""
    exported = [
        "订单号",
        "订单提交时间",
        "订单状态",
        "店铺名称",
        "商品名称",
        "商品链接",
        "型号款式",
        "商品数量",
        "商品金额",
        "实付金额",
        "运费",
        "物流公司",
        "物流单号",
    ]
    assert COLUMNS[:12] == exported[:12]
    assert "物流单号" not in COLUMNS


def test_parts_are_listed_once_over_all_accounts_by_first_purchase(tmp_path):
    archive_taobao(
        [
            order("1", lines=[line("1")], at="2026-01-02 00:00:00"),
            order("2", lines=[line("3")], at="2026-01-03 00:00:00"),
        ],
        ROWS,
        "1",
        tmp_path,
    )
    archive_taobao([order("3", lines=[line("3", 5)], at="2025-01-01 00:00:00")], ROWS, "2", tmp_path)
    assert [(p[0], p[1], p[-3], p[-2]) for p in read(tmp_path / "parts.csv")[1:]] == [
        ("2025-01-01 00:00:00", "TB-3", "2", "6"),
        ("2026-01-02 00:00:00", "C81", "1", "100"),
    ]


@pytest.mark.parametrize(
    ("changed", "first"),
    [
        ({}, {"lines": [replace(line("1"), refund="退款成功")]}),
        ({}, {"status": "交易关闭"}),
        ({"处理": "跳过", "编号": ""}, {}),
        ({"处理": ""}, {}),
    ],
)
def test_an_archived_order_that_is_no_longer_booked_is_reported(tmp_path, changed, first):
    """商品 1 与 3 用同一个编号，只看 parts.csv 发现不了。"""
    rows, other = [row("1"), row("3")], order("1002", lines=[line("3")])
    archive_taobao([order("1001"), other], rows, "1", tmp_path)
    before = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="account-1.csv：订单 1001 已归档的内容与本次不同"):
        archive_taobao([order("1001", **first), other], [rows[0] | changed, rows[1]], "1", tmp_path)
    assert {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()} == before


def test_an_older_record_of_an_archived_order_is_ignored(tmp_path):
    archive_taobao([order()], [row()], "1", tmp_path)
    r = archive_taobao([order(status="卖家已发货")], [row()], "1", tmp_path)
    assert (r.written, r.unchanged, len(read(tmp_path / "account-1.csv"))) == (0, 0, 2)


@pytest.mark.parametrize("empty", ["1", "2"])
def test_parts_take_blank_details_from_other_rows(tmp_path, empty):
    rows = [row(i, **({"型号": "", "品牌": "", "封装": ""} if i == empty else {})) for i in ("1", "2")]
    archive_taobao([order(lines=[line("1"), line("2")], paid="2.00")], rows, "1", tmp_path)
    assert [p[1:7] for p in read(tmp_path / "parts.csv")[1:]] == [
        ["C81", "MC81", "B(乙)", "SOP-8", "音频接口芯片", "编解码器"]
    ]


def test_parts_tell_the_shops(tmp_path):
    def bought(no, shop):
        return replace(order(no, lines=[line("1"), line("3")]), shop=shop)

    archive_taobao([bought("1", "甲店"), bought("2", "乙店"), bought("3", "乙店")], ROWS, "1", tmp_path)
    assert [p[-1] for p in read(tmp_path / "parts.csv")[1:]] == ["乙店×2；甲店×1"] * 2


def test_amounts_of_the_whole_order_are_written_once(tmp_path):
    archive_taobao(
        [order(lines=[line("1"), line("3")], paid="5.00", freight="3.00", total="6.00", discount="1.00")],
        ROWS,
        "1",
        tmp_path,
    )
    header, *lines = read(tmp_path / "account-1.csv")
    assert [
        [dict(zip(header, r, strict=True))[name] for name in ("订单号", "实付金额", "运费", "总价", "优惠", "入账金额")]
        for r in lines
    ] == [["1001", "5.00", "3.00", "6.00", "1.00", "1.00"], ["1001", "", "", "", "", "1.00"]]


def test_nothing_private_is_written(tmp_path):
    archive_taobao(ORDERS, ROWS, "1", tmp_path)
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.csv"))
    for secret in ("商品2", "id=2", "mi_id", "78001"):
        assert secret not in text


def test_rerun_changes_nothing_and_new_orders_are_merged(tmp_path):
    archive_taobao(ORDERS, ROWS, "1", tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.csv")}
    assert archive_taobao(ORDERS, ROWS, "1", tmp_path).unchanged == 2
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.csv")} == before
    archive_taobao([order("1000", at="2020-01-01 00:00:00")], ROWS, "1", tmp_path)
    assert [r[0] for r in read(tmp_path / "account-1.csv")[1:]] == ["1000", "1001", "1009"]


def test_a_changed_order_is_not_overwritten(tmp_path):
    archive_taobao(ORDERS, ROWS, "1", tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.csv")}
    with pytest.raises(ValueError, match="订单 1009 已归档的内容与本次不同"):
        archive_taobao(ORDERS, [row("1", pack="50"), *ROWS[1:]], "1", tmp_path)
    with pytest.raises(ValueError, match="C81 不在对应表中"):
        archive_taobao([], [row("1", code="C82")], "2", tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.csv")} == before
