from dataclasses import replace
from decimal import Decimal

import pytest

from bom_ledger import taobao_sync
from bom_ledger.inventree_client import InvenTreeError
from bom_ledger.orders_sync import PLACED
from bom_ledger.taobao_map import COLUMNS
from bom_ledger.taobao_orders import TAOBAO, TMALL, TaobaoLine, TaobaoOrder
from bom_ledger.taobao_sync import book, products_of, split_payment, sync_taobao, undecided
from tests.unit.test_orders_sync import BASICS, CANCELLED_PO, COMPLETE, FakeInvenTree

D = Decimal


def line(item_id="1", quantity=1, price="1.00", style=""):
    return TaobaoLine(
        item_id, style, f"商品{item_id}", f"https://item.taobao.com/item.htm?id={item_id}&mi_id=M", quantity, D(price)
    )


ONE_LINE = (line(),)


def order(
    no="1001",
    status="交易成功",
    lines=ONE_LINE,
    paid="1.00",
    freight="0",
    at="2026-04-07 12:00:00",
    platform=TAOBAO,
    **extra,
):
    return TaobaoOrder(no, at, status, "测试电子", D(paid), D(freight), tuple(lines), platform=platform, **extra)


def row(item_id="1", action="入账", code="C81", pack="1", location="", style="", **extra):
    return {name: "" for name in COLUMNS} | {
        "商品 ID": item_id,
        "型号款式": style,
        "处理": action,
        "编号": code,
        "每件个数": pack,
        "库位": location,
        "型号": f"M{code}",
        "品牌": "B(乙)",
        "封装": "SOP-8",
        "分类": "音频接口芯片",
        "描述": "编解码器",
        **extra,
    }


@pytest.fixture
def inv():
    return FakeInvenTree()


def run(inv, orders, rows, account="账号甲"):
    return sync_taobao(inv, BASICS, orders, rows, account)


@pytest.mark.parametrize(
    ("lines", "paid", "freight", "expected"),
    [
        ([line(quantity=2, price="3.50")], "7.00", "0", ("0", ["7.00"])),
        ([line(price="1.00"), line("2", 2, "3.00")], "10.00", "3.00", ("3.00", ["1.00", "6.00"])),
        ([line(price="0.05", quantity=9), line("2", 6, "0.22")], "0.86", "0", ("0", ["0.22", "0.64"])),
        (
            [line(price="1.00"), line("2", price="1.00"), line("3", price="1.00")],
            "1.00",
            "0",
            ("0", ["0.34", "0.33", "0.33"]),
        ),
        ([line()], "0.00", "0", ("0", ["0.00"])),
        ([line(price="0.00", quantity=2)], "1.11", "3.00", ("1.11", ["0.00"])),
        ([line(price="0.00", quantity=1), line("2", 3, "0.00")], "0.40", "0", ("0", ["0.10", "0.30"])),
        # 各行都进位到 1 分，多出的要从几行里扣，不能让一行变成负数
        ([line(str(i)) for i in range(4)], "0.02", "0", ("0", ["0.00", "0.00", "0.01", "0.01"])),
        ([line(price="2.00"), *(line(str(i)) for i in range(2, 10))], "0.05", "0", ("0", ["0.00"] * 4 + ["0.01"] * 5)),
    ],
)
def test_split_payment_always_adds_up_to_what_was_paid(lines, paid, freight, expected):
    billed, amounts = split_payment(order(lines=lines, paid=paid, freight=freight))
    assert (billed, amounts) == (D(expected[0]), [D(a) for a in expected[1]])
    assert billed + sum(amounts) == D(paid)
    assert min(amounts) >= 0


def test_skipped_lines_take_their_share_but_are_not_booked():
    products = products_of([row("1"), row("2", action="跳过", code="")])
    entry = book(order(lines=[line("1"), line("2", price="3.00")], paid="4.00"), products)
    assert [(li.line.item_id, li.amount) for li in entry.lines] == [("1", D("1.00"))]
    assert entry.total == D("1.00")
    assert book(order(lines=[line("2")]), products) is None


def test_refunded_lines_are_not_booked_and_need_no_decision():
    refunded = replace(line("9", price="3.00"), refund="退款成功")
    entry = book(order(lines=[line("1"), refunded], paid="4.00"), products_of([row("1")]))
    assert ([li.line.item_id for li in entry.lines], entry.total) == (["1"], D("1.00"))
    assert undecided(order(lines=[refunded]), {}) == set()
    assert book(order(lines=[refunded]), {}) is None


def test_a_successful_order_is_received_with_real_quantities(inv):
    r = run(
        inv,
        [
            order(
                lines=[line(quantity=2, price="5.00")],
                paid="13.00",
                freight="3.00",
                platform=TMALL,
                link="https://trade.tmall.com/1001",
            )
        ],
        [row(pack="100")],
    )
    assert (r.lines, r.parts_created, r.orders_created, r.orders_received, r.freight_written) == (1, 1, 1, 1, 1)
    po = inv.po("1001")
    assert (po["status"], po["batches"], po["locations"], po["start_date"], po["description"]) == (
        COMPLETE,
        {"1001"},
        [BASICS.inbox],
        "2026-04-07",
        "2026-04-07 12:00:00",
    )
    [po_line] = inv.rows["order/po-line/"]
    assert (po_line["quantity"], D(po_line["purchase_price"])) == ("200", D("0.05"))
    assert inv.params("1001") == {"下单时间": "2026-04-07 12:00:00", "店铺": "测试电子", "淘宝账号": "账号甲"}
    assert po["link"] == "https://trade.tmall.com/1001"
    assert inv.extras("1001") == [("运费", "", "3.00")]
    [part] = inv.rows["part/"]
    assert (part["IPN"], part["name"], part["description"]) == ("C81", "MC81", "编解码器")
    [sp] = inv.rows["company/part/"]
    assert (sp["SKU"], sp["description"], sp["note"], sp["link"]) == (
        "1",
        "商品1",
        "测试电子",
        "https://item.taobao.com/item.htm?id=1&mi_id=M",
    )
    assert sp["manufacturer_part"] == inv.rows["company/part/manufacturer/"][0]["pk"]
    assert [c["name"] for c in inv.rows["company/"] if c.get("is_supplier")] == ["天猫"]


def test_reimport_writes_nothing(inv):
    orders = [
        order(lines=[line(), line("2", style="红色")], paid="2.00", freight="0.50"),
        order("1002", "卖家已发货", courier="中通快递", tracking_no="78001"),
    ]
    rows = [row(), row("2", code="TB-00001", style="红色")]
    run(inv, orders, rows)
    inv.writes.clear()
    r = run(inv, orders, rows)
    assert inv.writes == []
    assert (r.lines, r.orders_created, r.states_updated, r.parameters_written) == (3, 0, 0, 0)
    assert r.parameters_skipped == {}


def test_a_completed_order_reports_missing_parameters_and_the_rest_is_imported(inv):
    run(inv, [order(), order("1003")], [row()])
    late = [order(no, courier="中通快递", tracking_no="78001") for no in ("1001", "1003")]
    r = run(inv, [*late, order("1002", lines=[line("2")])], [row(), row("2", code="C82")])
    assert r.parameters_skipped == {no: ["快递公司", "快递单号"] for no in ("1001", "1003")}
    assert "快递公司" not in inv.params("1001")
    assert (r.orders_received, inv.po("1002")["status"]) == (1, COMPLETE)


def test_an_order_cancelled_in_inventree_is_left_alone(inv):
    run(inv, [order(status="卖家已发货")], [row()])
    inv.po("1001")["status"] = CANCELLED_PO
    inv.writes.clear()
    r = run(inv, [order(courier="中通快递", tracking_no="78001")], [row()])
    assert (inv.writes, r.parameters_skipped, r.orders_received) == ([], {}, 0)


def test_existing_parts_are_reused_unchanged(inv):
    part = inv._add("part/", {"IPN": "改过的", "name": "旧名"})
    inv._add("company/part/", {"supplier": BASICS.lcsc, "part": part["pk"], "SKU": "C81"})
    mp = inv._add("company/part/manufacturer/", {"part": part["pk"], "manufacturer": 5, "MPN": "X"})
    r = run(inv, [order()], [row()])
    assert (r.parts_created, len(inv.rows["part/"]), inv.rows["part/"][0]["name"]) == (0, 1, "旧名")
    sp = next(sp for sp in inv.rows["company/part/"] if sp["supplier"] != BASICS.lcsc)
    assert (sp["part"], sp["manufacturer_part"]) == (part["pk"], mp["pk"])


def test_each_platform_is_a_supplier_of_its_own(inv):
    orders = [order(), order("1002", lines=[line("2")], platform=TMALL)]
    rows = [row(), row("2")]
    run(inv, orders, rows)
    names = {c["pk"]: c["name"] for c in inv.rows["company/"]}
    assert [names[inv.po(no)["supplier"]] for no in ("1001", "1002")] == ["淘宝", "天猫"]
    assert sorted(names[sp["supplier"]] for sp in inv.rows["company/part/"]) == ["天猫", "淘宝"]
    inv.writes.clear()
    run(inv, orders, rows)
    assert inv.writes == []


def test_two_products_of_the_same_part_share_it(inv):
    r = run(inv, [order(lines=[line("1"), line("2")], paid="2.00")], [row("1"), row("2")])
    assert (r.parts_created, len(inv.rows["part/"]), len(inv.rows["company/part/"])) == (1, 1, 2)


def test_two_lines_of_the_same_product_keep_their_own_prices(inv):
    run(inv, [order(status="卖家已发货", lines=[line(price="1.00"), line(price="3.00")], paid="4.00")], [row()])
    assert [D(li["purchase_price"]) for li in inv.rows["order/po-line/"]] == [D(1), D(3)]


def test_stock_goes_to_the_drawer_in_the_map(inv):
    drawer = inv._add("stock/location/", {"name": "A-R03"})
    run(inv, [order(lines=[line("1"), line("2")], paid="2.00")], [row("1", location="A-R03"), row("2", code="C82")])
    assert inv.po("1001")["locations"] == [drawer["pk"], BASICS.inbox]


@pytest.mark.parametrize(("drawers", "message"), [([], "不存在"), (["A-R03", "A-R03"], "有多个")])
def test_an_unknown_drawer_stops_before_writing_orders(inv, drawers, message):
    for name in drawers:
        inv._add("stock/location/", {"name": name})
    with pytest.raises(ValueError, match=f"A-R03.*{message}"):
        run(inv, [order()], [row(location="A-R03")])
    assert inv.rows["order/po/"] == inv.rows["part/"] == []


@pytest.mark.parametrize("bad", [row(action=""), row(code=""), row(code="TB"), row(pack=""), row(pack="0"), row("9")])
def test_orders_with_unchecked_products_are_left_out_as_a_whole(inv, bad):
    rows = [bad, row("2", code="C82")]
    r = run(inv, [order(lines=[line("1"), line("2")], paid="2.00"), order("1002", lines=[line("2")])], rows)
    assert (r.pending_orders, r.pending_products, r.orders_created) == (1, {("1", "")}, 1)
    assert inv.po("1001") is None


def test_in_transit_then_received(inv):
    run(inv, [order(status="买家已付款")], [row()])
    po = inv.po("1001")
    assert (po["status"], po["status_custom_key"]) == (PLACED, inv.state_key("买家已付款"))
    r = run(inv, [order(status="卖家已发货", courier="中通快递", tracking_no="78001")], [row()])
    assert (r.states_updated, inv.po("1001")["status_custom_key"]) == (1, inv.state_key("卖家已发货"))
    run(inv, [order()], [row()])
    assert inv.po("1001")["status"] == COMPLETE
    assert inv.params("1001")["快递单号"] == "78001"


def po_lines(inv, no="1001"):
    skus = {sp["pk"]: sp["SKU"] for sp in inv.rows["company/part/"]}
    return [
        (skus[li["part"]], li["quantity"], D(li["purchase_price"]), li["received"])
        for li in inv.list("order/po-line/", order=inv.po(no)["pk"])
    ]


def test_a_partial_refund_in_transit_is_not_received(inv):
    lines, rows = [line("1", 10), line("2")], [row("1"), row("2", code="C82")]
    run(inv, [order(status="卖家已发货", lines=lines, paid="11.00")], rows)
    refunded = [lines[0], replace(lines[1], refund="退款成功")]
    r = run(inv, [order(status="卖家已发货", lines=refunded, paid="5.50")], rows)
    assert (r.orders_changed, po_lines(inv)) == (1, [("1", "10", D("0.5"), 0)])
    r = run(inv, [order(lines=refunded, paid="5.50")], rows)
    assert (r.orders_changed, r.orders_received, inv.po("1001")["status"], po_lines(inv)) == (
        0,
        1,
        COMPLETE,
        [("1", "10", D("0.5"), 10)],
    )


def test_changes_of_the_map_reach_orders_in_transit(inv):
    lines = [line("1"), line("2")]
    run(inv, [order(status="买家已付款", lines=lines, paid="2.00")], [row("1"), row("2", action="跳过", code="")])
    run(inv, [order(lines=lines, paid="2.00")], [row("1", pack="100"), row("2", code="C82")])
    assert po_lines(inv) == [("1", "100", D("0.01"), 100), ("2", "1", D("1"), 1)]


def test_an_interrupted_change_is_finished_by_the_next_run(inv, monkeypatch):
    lines, rows = [line("1"), line("2")], [row("1"), row("2", code="C82")]
    run(inv, [order(status="买家已付款", lines=lines, paid="2.00")], rows)
    refunded = [order(lines=[lines[0], replace(lines[1], refund="退款成功")], paid="1.50")]

    def fail(path):
        raise InvenTreeError("断网")

    with monkeypatch.context() as m:
        m.setattr(inv, "delete", fail)
        with pytest.raises(InvenTreeError, match="断网"):
            run(inv, refunded, rows)
    assert inv.po("1001")["status"] == PLACED
    run(inv, refunded, rows)
    assert (inv.po("1001")["status"], po_lines(inv)) == (COMPLETE, [("1", "1", D("0.75"), 1)])


def test_a_line_added_by_another_import_stops_receiving(inv, monkeypatch):
    run(inv, [order(status="卖家已发货")], [row()])
    real = taobao_sync.sync_freight

    def other_import(client, po_pk, *args, **kwargs):
        [po_line] = inv.list("order/po-line/", order=po_pk)
        inv._add("order/po-line/", {**po_line})
        return real(client, po_pk, *args, **kwargs)

    monkeypatch.setattr(taobao_sync, "sync_freight", other_import)
    with pytest.raises(InvenTreeError, match="订单 1001 .*没有收货"):
        run(inv, [order()], [row()])
    assert [li["received"] for li in inv.rows["order/po-line/"]] == [0.0, 0.0]


def test_an_order_refunded_as_a_whole_is_cancelled(inv):
    run(inv, [order(status="买家已付款")], [row()])
    refunded = [
        order(lines=[replace(line(), refund="退款成功")]),
        order("1002", lines=[replace(line(), refund="退款成功")]),
    ]
    assert run(inv, refunded, [row()]).orders_cancelled == 1
    assert (inv.po("1001")["status"], inv.po("1002")) == (CANCELLED_PO, None)
    assert run(inv, refunded, [row()]).orders_cancelled == 0


def test_lines_already_received_by_hand_are_not_changed(inv):
    lines, rows = [line("1"), line("2")], [row("1"), row("2", code="C82")]
    run(inv, [order(status="卖家已发货", lines=lines, paid="2.00")], rows)
    inv.rows["order/po-line/"][1]["received"] = 1.0
    before = po_lines(inv)
    with pytest.raises(InvenTreeError, match="订单 1001 .*已收过货"):
        run(inv, [order(lines=[lines[0], replace(lines[1], refund="退款成功")], paid="1.00")], rows)
    assert po_lines(inv) == before


@pytest.mark.parametrize("empty", ["1", "2"])
def test_blank_details_are_taken_from_other_rows_of_the_part(inv, empty):
    blank = dict.fromkeys(("型号", "品牌", "封装", "分类", "描述"), "")
    rows = [row(i, **(blank if i == empty else {})) for i in ("1", "2")]
    run(inv, [order(lines=[line("1")]), order("1002", lines=[line("2")], at="2026-05-01 00:00:00")], rows)
    [part] = inv.rows["part/"]
    assert (part["name"], part["description"], part["keywords"]) == ("MC81", "编解码器", "B(乙) SOP-8")
    assert [c["name"] for c in inv.rows["part/category/"] if c["pk"] == part["category"]] == ["音频接口芯片"]
    assert [mp["MPN"] for mp in inv.rows["company/part/manufacturer/"]] == ["MC81"]


@pytest.mark.parametrize(("status", "action"), [("交易关闭", "入账"), ("卖家已发货", "跳过")])
def test_an_order_with_received_goods_is_not_cancelled_silently(inv, status, action):
    """商品都跳过时淘宝的订单并没有取消，报错只说采购单。"""
    run(inv, [order(status="卖家已发货")], [row()])
    inv.rows["order/po-line/"][0]["received"] = 1.0
    with pytest.raises(InvenTreeError, match="^订单 1001 的采购单（pk .*已收过货，不能自动取消"):
        run(inv, [order(status=status)], [row(action=action)])
    assert inv.po("1001")["status"] == 20


def test_closed_orders_are_cancelled_once_and_never_created(inv):
    run(inv, [order(status="买家已付款")], [row()])
    closed = [order(status="交易关闭"), order("1002", "超时未付款，订单已关闭"), order("1003", "充值成功")]
    assert run(inv, closed, [row()]).orders_cancelled == 1
    assert run(inv, closed, [row()]).orders_cancelled == 0
    assert inv.po("1001")["status"] == CANCELLED_PO
    assert (inv.po("1002"), inv.po("1003")) == (None, None)


def test_unknown_status_and_unfinished_orders_stop_before_writing(inv):
    with pytest.raises(ValueError, match="等待收菜（如订单 1001）"):
        run(inv, [order(status="等待收菜")], [row()])
    assert inv.writes == []
    supplier = inv._add("company/", {"name": "淘宝", "is_supplier": True})
    inv._add("order/po/", {"supplier": supplier["pk"], "supplier_reference": "1001", "status": 10})
    for status in ("交易成功", "交易关闭"):
        with pytest.raises(InvenTreeError, match="停在待下单状态"):
            run(inv, [order(status=status)], [row()])
    assert inv.writes == []
