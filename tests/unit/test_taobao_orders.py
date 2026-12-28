from decimal import Decimal

import pytest

from bom_ledger.taobao_orders import read_har, read_hars
from tests.taobao import item, order, write_har


@pytest.mark.parametrize("jsonp", [False, True])
def test_read_har(tmp_path, jsonp):
    path = write_har(
        tmp_path / "a.har",
        order(
            "1001",
            "交易成功",
            [
                item("螺丝", "M2*3 \t(200粒)", 2, "3.50", "77", "5.00", sku="501", sub="9001"),
                item("屏", item_id="88", sub="9002", refund="退款成功"),
            ],
            "1,010.00",
            "3.00",
            tmall=True,
        ),
        order("1002", "卖家已发货", [item("排线", "红色", item_id="99")], "1.00", package=("中通快递", "78001")),
        jsonp=jsonp,
    )
    first, second = read_har(path)
    assert (first.order_no, first.ordered_at, first.status, first.shop, first.paid, first.freight) == (
        "1001",
        "2026-04-07 12:00:00",
        "交易成功",
        "测试电子",
        Decimal("1010.00"),
        Decimal("3.00"),
    )
    assert (first.platform, first.link, first.total, first.discount) == (
        "天猫",
        "https://trade.tmall.com/detail/orderDetail.htm?bizOrderId=1001",
        "1002.00",
        "3.00",
    )
    assert [
        (li.item_id, li.style, li.quantity, li.price, li.sku_id, li.sub_order_no, li.list_price, li.refund)
        for li in first.lines
    ] == [
        ("77", "M2*3 (200粒)", 2, Decimal("3.50"), "501", "9001", "5.00", ""),
        ("88", "", 1, Decimal("1.00"), "", "9002", "2.00", "退款成功"),
    ]
    assert first.lines[0].link == "https://detail.tmall.com/item.htm?id=77&mi_id=SECRET77&skuId=501"
    assert (second.platform, second.courier, second.tracking_no, second.lines[0].sku_id) == (
        "淘宝",
        "中通快递",
        "78001",
        "",
    )
    assert second.lines[0].link.startswith("https://item.taobao.com/item.htm?id=99")


@pytest.mark.parametrize(
    ("pic", "expected"),
    [
        ("//img.alicdn.com/i/A_!!1.jpg_200x200.jpg", "https://img.alicdn.com/i/A_!!1.jpg"),
        ("https://gsnapshot.alicdn.com/i/A.jpg?time=1", "https://gsnapshot.alicdn.com/i/A.jpg?time=1"),
        ("", ""),
        (None, ""),
    ],
)
def test_picture_is_the_original(tmp_path, pic, expected):
    path = write_har(tmp_path / "a.har", order("1", "交易成功", [item("甲", pic=pic)], "1.00"))
    assert read_har(path)[0].lines[0].picture == expected


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (("交易成功", "卖家已发货"), "交易成功"),
        (("卖家已发货", "交易成功"), "交易成功"),
        (("交易关闭", "买家已付款"), "交易关闭"),
        (("超时未付款，订单已关闭", "买家已付款"), "超时未付款，订单已关闭"),
        (("卖家已发货", "买家已付款"), "卖家已发货"),
    ],
)
def test_overlapping_records_keep_the_further_status(tmp_path, statuses, expected):
    paths = [
        write_har(tmp_path / f"{i}.har", order("1001", status, [item("甲")], "1.00"))
        for i, status in enumerate(statuses)
    ]
    assert [o.status for o in read_hars(paths)] == [expected]


def test_a_repeated_order_in_one_har_keeps_the_further_status(tmp_path):
    """记录期间翻回看过的页时，同一订单出现多次。"""
    pages = [order("1001", status, [item("甲")], "1.00") for status in ("交易成功", "卖家已发货")]
    assert [o.status for o in read_har(write_har(tmp_path / "a.har", *pages))] == ["交易成功"]


@pytest.mark.parametrize(
    "statuses", [("交易成功", "退货退款成功"), ("退货退款成功", "交易成功"), ("退货退款成功", "充值成功")]
)
def test_an_unknown_status_is_kept_for_the_import_to_reject(tmp_path, statuses):
    """不认识的状态不能被同一订单的其他记录盖掉，否则导入时不会报错（spec 2026-12-24 §3.4）。"""
    pages = [order("1001", status, [item("甲")], "1.00") for status in statuses]
    assert [o.status for o in read_har(write_har(tmp_path / "one.har", *pages))] == ["退货退款成功"]
    paths = [write_har(tmp_path / f"{i}.har", page) for i, page in enumerate(pages)]
    assert [o.status for o in read_hars(paths)] == ["退货退款成功"]


def test_a_finished_top_up_replaces_the_paid_one(tmp_path):
    pages = [order("1001", status, [item("甲")], "1.00") for status in ("买家已付款", "充值成功")]
    assert [o.status for o in read_har(write_har(tmp_path / "a.har", *pages))] == ["充值成功"]


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ({"quantity": 0}, "订单 1001 .*商品数量"),
        ({"price": "面议"}, "订单 1001 .*商品金额"),
        ({"item_id": ""}, "订单 1001 .*商品 ID"),
    ],
)
def test_bad_lines_name_the_order(tmp_path, bad, message):
    fields = {"item_id": "77", **bad}
    sub, component = item("甲", **{**fields, "item_id": "77"})
    if not fields["item_id"]:
        component["fields"]["item"]["itemUrl"] = "https://item.taobao.com/"
    with pytest.raises(ValueError, match=message):
        read_har(write_har(tmp_path / "a.har", order("1001", "交易成功", [(sub, component)], "1.00")))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{}", "不是含订单列表的 HAR"),
        ('{"log": {"entries": []}}', "没有订单列表的请求"),
        ("<html>", "不是含订单列表的 HAR"),
    ],
)
def test_other_files_are_rejected(tmp_path, text, message):
    path = tmp_path / "a.har"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_har(path)


def _broken(change):
    page = order("1001", "卖家已发货", [item("甲", item_id="77")], "1.00", package=("中通快递", "78001"))
    change(page)
    return page


@pytest.mark.parametrize(
    "change",
    [
        lambda page: page.pop("orderPayment_1001"),
        lambda page: page["orderPayment_1001"]["fields"].update(actualFee=None),
        lambda page: page["shopInfo_1001"].update(fields=None),
        lambda page: next(v for k, v in page.items() if k.startswith("orderItemInfo_"))["fields"]["item"].update(
            priceInfo=None
        ),
        lambda page: page.pop(next(k for k in page if k.startswith("orderItemInfo_"))),
        lambda page: page.pop("shopInfo_1001"),
        lambda page: page["shopInfo_1001"]["fields"].update(createTime=None),
        lambda page: page["shopInfo_1001"]["fields"].update(tradeTitle=""),
    ],
)
def test_missing_fields_name_the_file_and_the_order(tmp_path, change):
    with pytest.raises(ValueError, match="a.har：订单 1001 "):
        read_har(write_har(tmp_path / "a.har", _broken(change)))


def test_optional_fields_may_be_null(tmp_path):
    def change(page):
        page["orderLogistics_1001"]["fields"]["packagePreview"]["packageViewList"] = [{"cpName": None, "mailNo": None}]
        page["orderPayment_1001"]["fields"].update(totalFee=None, discountFee={"value": None})

    [found] = read_har(write_har(tmp_path / "a.har", _broken(change)))
    assert (found.courier, found.tracking_no, found.total, found.discount) == ("", "", "", "")
    [found] = read_har(
        write_har(
            tmp_path / "b.har", _broken(lambda page: page["orderLogistics_1001"]["fields"].update(packagePreview=None))
        )
    )
    assert found.courier == ""


def test_an_empty_page_is_fine_but_a_file_without_orders_is_not(tmp_path):
    found = read_har(write_har(tmp_path / "a.har", order("1001", "交易成功", [item("甲")], "1.00"), {}))
    assert [o.order_no for o in found] == ["1001"]
    with pytest.raises(ValueError, match="b.har：没有读到订单"):
        read_har(write_har(tmp_path / "b.har", {}, {"renamed_1001": {"fields": {}}}))


def test_a_page_without_data_is_rejected(tmp_path):
    path = write_har(tmp_path / "a.har", None)
    with pytest.raises(ValueError, match="不是含订单列表的 HAR"):
        read_har(path)
