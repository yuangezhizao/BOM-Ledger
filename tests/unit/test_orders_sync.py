import re
from dataclasses import replace
from decimal import Decimal

import pytest

from bom_ledger import orders_sync
from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.lcsc_orders import CANCELLED, SHIPPED, OrderLine
from bom_ledger.orders_sync import (
    AWAITING_INVOICE,
    IN_TRANSIT,
    PENDING,
    PLACED,
    PO_MODEL,
    receive_outstanding,
    sync_orders,
)
from bom_ledger.setup_data import Basics

COMPLETE, CANCELLED_PO = 30, 40
BASICS = Basics(inbox=1, cabinet=2, bags=3, lcsc=7, component_root=100)


class FakeInvenTree:
    """内存中的 InvenTree：只实现 sync_orders 用到的接口，状态流转与实测一致。

    收齐后完成，只有待下单与已下单能取消；已完成的采购单被锁定，不能再改描述、商品行、附加行与参数，也不能再收货（spec 2026-12-21 §2.8.1、2026-12-29 §2.2）；参数按「对象 + 模板」唯一；
    同一零件的商品行默认合并（spec 2026-12-25 §2.4）。
    """

    PATHS = (
        "part/",
        "company/",
        "company/part/",
        "company/part/manufacturer/",
        "part/category/",
        "generic/status/custom/",
        "order/po/",
        "order/po-line/",
        "order/po-extra-line/",
        "parameter/template/",
        "parameter/",
        "stock/location/",
    )

    def __init__(self):
        self.rows = {path: [] for path in self.PATHS}
        self.writes = []
        self.next_pk = 1000

    def _add(self, path, data):
        self.next_pk += 1
        row = {"pk": self.next_pk, **data}
        self.rows[path].append(row)
        return row

    def _po(self, pk):
        return next(po for po in self.rows["order/po/"] if po["pk"] == pk)

    def _locked(self, order):
        if self._po(order)["status"] not in (PENDING, PLACED):
            raise InvenTreeError("The order is locked and cannot be modified")

    def _row(self, path):
        base, pk = path.rsplit("/", 2)[0] + "/", int(path.rstrip("/").rsplit("/", 1)[1])
        return base, next(r for r in self.rows[base] if r["pk"] == pk)

    def list(self, path, **params):
        rows = self.rows[path]
        if path == "company/":
            return [r for r in rows if all(r.get(key, False) == value for key, value in params.items())]
        if path in ("parameter/template/", "parameter/"):
            return [r for r in rows if r["model_type"] == params["model_type"]]
        if path == "company/part/manufacturer/":
            return [r for r in rows if r["part"] == params["part"]]
        if path == "order/po-extra-line/":
            return [r for r in rows if r["order"] == params["order"]]
        if path == "part/category/":
            return [r for r in rows if r["name"] == params["name"]]
        if path == "part/":
            return [r for r in rows if re.search(params.get("IPN_regex", ""), r["IPN"])]
        if path in ("company/part/", "order/po/"):
            return [r for r in rows if r["supplier"] == params["supplier"]]
        if path == "order/po-line/":
            return [r for r in rows if r["order"] == params["order"]]
        return list(rows)

    find_one = Client.find_one

    def get(self, path, **params):
        assert path == "contenttype/model/purchaseorder/"
        return {"pk": 99}

    def post(self, path, data):
        self.writes.append(("POST", path))
        if path == "order/po/":
            return self._add(path, {**data, "status": PENDING, "status_custom_key": None})
        if path == "order/po-line/":
            self._locked(data["order"])
            # 默认并入同一零件已有的行（InvenTree 1.7.6 的 PurchaseOrderLineItemViewSet.create）
            data = {
                **data,
                "purchase_price": str(round(Decimal(data["purchase_price"]), 6)),
            }  # 单价存 6 位小数，恰好一半时取偶数
            merge = data.pop("merge_items", True)
            same = next((li for li in self.list(path, order=data["order"]) if li["part"] == data["part"]), None)
            if merge and same is not None:
                same["quantity"] = str(float(same["quantity"]) + float(data["quantity"]))
                return same
            return self._add(path, {**data, "received": 0.0})
        if path == "order/po-extra-line/":
            self._locked(data["order"])
        if path == "parameter/":
            if data["model_type"] == PO_MODEL:
                self._locked(data["model_id"])
            assert not [
                r
                for r in self.rows[path]
                if (r["model_type"], r["model_id"], r["template"])
                == (data["model_type"], data["model_id"], data["template"])
            ]
        if path in self.rows:
            return self._add(path, {"parent": None, **data})
        pk, action = int(path.split("/")[2]), path.split("/")[3]
        po = self._po(pk)
        if action == "issue":
            po["status"] = PLACED
        elif action == "receive":
            if po["status"] != PLACED:
                raise InvenTreeError("Lines can only be received against an order marked as 'PLACED'")
            lines = {li["pk"]: li for li in self.rows["order/po-line/"]}
            for item in data["items"]:
                lines[item["line_item"]]["received"] += float(item["quantity"])
                po.setdefault("batches", set()).add(item["batch_code"])
                po.setdefault("locations", []).append(item["location"])
            if all(li["received"] >= float(li["quantity"]) for li in self.list("order/po-line/", order=pk)):
                po["status"], po["status_custom_key"] = COMPLETE, None
        elif action == "complete":
            if any(li["received"] < float(li["quantity"]) for li in self.list("order/po-line/", order=pk)):
                raise InvenTreeError("Order has incomplete line items")
            po["status"], po["status_custom_key"] = COMPLETE, None
        elif action == "cancel":
            if po["status"] not in (PENDING, PLACED):
                raise InvenTreeError(f"POST {path} -> 400")
            po["status"], po["status_custom_key"] = CANCELLED_PO, None
        return po

    def patch(self, path, data):
        self.writes.append(("PATCH", path))
        base, row = self._row(path)
        if base == "order/po/":
            self._locked(row["pk"])
        if base in ("order/po-line/", "order/po-extra-line/"):
            self._locked(row["order"])
        if base == "parameter/" and row["model_type"] == PO_MODEL:
            self._locked(row["model_id"])
        row.update(data)
        return row

    def delete(self, path):
        self.writes.append(("DELETE", path))
        base, row = self._row(path)
        self._locked(row["order"])
        if row.get("received"):
            raise InvenTreeError("Cannot delete a line item which has been received")
        self.rows[base].remove(row)

    def extras(self, order_no):
        return [
            (e["reference"], e["description"], e["price"])
            for e in self.list("order/po-extra-line/", order=self.po(order_no)["pk"])
        ]

    def params(self, order_no):
        names = {t["pk"]: t["name"] for t in self.rows["parameter/template/"]}
        pk = self.po(order_no)["pk"]
        return {
            names[p["template"]]: p["data"]
            for p in self.rows["parameter/"]
            if (p["model_type"], p["model_id"]) == (PO_MODEL, pk)
        }

    def po(self, order_no):
        return next((po for po in self.rows["order/po/"] if po["supplier_reference"] == order_no), None)

    def state_key(self, label):
        return next(s["key"] for s in self.rows["generic/status/custom/"] if s["label"] == label)


def line(order_no, status, c_code, received_at=None, category="贴片电阻", quantity=10, **extra):
    """已签收的订单默认带发票号；没有发票号时不收货。"""
    extra.setdefault("invoice_no", "2695" if received_at else "")
    return OrderLine(
        order_no,
        status,
        "2026/11/27 11:11",
        c_code,
        "B",
        category,
        "N",
        "M",
        "0603",
        quantity,
        Decimal("0.1"),
        received_at,
        **extra,
    )


SIGNED = "2026/12/01 10:00"


def counts(result):
    return (
        result.parts_created,
        result.orders_created,
        result.orders_received,
        result.states_updated,
        result.orders_cancelled,
    )


@pytest.fixture
def inv():
    return FakeInvenTree()


def test_first_import_creates_parts_and_orders_and_receives_signed_ones(inv):
    lines = [
        line("SO-A", SHIPPED, "C1", SIGNED),
        line("SO-A", SHIPPED, "C2", SIGNED),
        line("SO-B", SHIPPED, "C2"),
        line("SO-C", "立创商城处理中", "C3"),
        line("SO-D", CANCELLED, "C4"),
    ]
    result = sync_orders(inv, BASICS, lines)
    assert result.lines == 4
    assert counts(result) == (3, 3, 1, 2, 0)
    assert inv.po("SO-A")["status"] == COMPLETE
    assert (inv.po("SO-B")["status"], inv.po("SO-B")["status_custom_key"]) == (PLACED, inv.state_key(IN_TRANSIT))
    assert (inv.po("SO-C")["status"], inv.po("SO-C")["status_custom_key"]) == (PLACED, inv.state_key("立创商城处理中"))
    assert inv.po("SO-D") is None
    assert "C4" not in {p["IPN"] for p in inv.rows["part/"]}


def test_rows_with_the_same_part_in_one_order_become_separate_lines(inv):
    lines = [line("SO-A", SHIPPED, "C1", SIGNED), line("SO-A", SHIPPED, "C1", SIGNED)]
    assert counts(sync_orders(inv, BASICS, lines)) == (1, 1, 1, 0, 0)
    assert [li["quantity"] for li in inv.list("order/po-line/", order=inv.po("SO-A")["pk"])] == ["10", "10"]
    assert inv.po("SO-A")["status"] == COMPLETE


def test_a_part_whose_ipn_was_changed_is_not_created_again(inv):
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)])
    inv.rows["part/"][0]["IPN"] = "R-0603-10K"
    assert sync_orders(inv, BASICS, [line("SO-B", SHIPPED, "C1", SIGNED)]).parts_created == 0
    assert (len(inv.rows["part/"]), len(inv.rows["company/part/"])) == (1, 1)


def test_reimport_writes_nothing(inv):
    lines = [line("SO-A", SHIPPED, "C1", SIGNED), line("SO-B", SHIPPED, "C2"), line("SO-C", "开始打包", "C3")]
    sync_orders(inv, BASICS, lines)
    inv.writes.clear()
    result = sync_orders(inv, BASICS, lines)
    assert (counts(result), result.parameters_skipped) == ((0, 0, 0, 0, 0), {})
    assert inv.writes == []


def test_custom_states_follow_the_lcsc_status_until_signed(inv):
    sync_orders(inv, BASICS, [line("SO-A", "立创商城处理中", "C1")])
    for status, received_at, expected, key in [
        ("开始打包", None, (0, 0, 0, 1, 0), "开始打包"),
        (SHIPPED, None, (0, 0, 0, 1, 0), IN_TRANSIT),
    ]:
        assert counts(sync_orders(inv, BASICS, [line("SO-A", status, "C1", received_at)])) == expected
        assert (inv.po("SO-A")["status"], inv.po("SO-A")["status_custom_key"]) == (PLACED, inv.state_key(key))
    assert counts(sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)])) == (0, 0, 1, 0, 0)
    assert inv.po("SO-A")["status"] == COMPLETE


def quantities(inv, order_no):
    return [(li["quantity"], li["received"]) for li in inv.list("order/po-line/", order=inv.po(order_no)["pk"])]


def test_refund_in_transit_receives_only_what_was_shipped(inv):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1", quantity=100), line("SO-A", "开始打包", "C2", quantity=5)])
    result = sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, quantity=17)])
    assert (result.orders_changed, result.orders_received) == (1, 1)
    assert quantities(inv, "SO-A") == [("17", 17.0)]
    assert inv.po("SO-A")["status"] == COMPLETE


def test_a_received_line_missing_from_the_export_stops_the_import(inv):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1", quantity=100)])
    inv.rows["order/po-line/"][0]["received"] = 3.0
    with pytest.raises(InvenTreeError, match="订单 SO-A .*已收过货"):
        sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, quantity=17)])
    assert quantities(inv, "SO-A") == [("100", 3.0)]


def test_more_received_than_ordered_stops_the_import(inv):
    """手工收货可以超过订购数量；照常收齐其他行会多入库，删去其他行会把多收的当成正常。"""
    lines = [line("SO-A", "开始打包", "C1"), line("SO-A", "开始打包", "C1")]
    sync_orders(inv, BASICS, lines)
    inv.rows["order/po-line/"][0]["received"] = 11.0
    inv.writes.clear()
    for fresh in ([line("SO-A", SHIPPED, "C1", SIGNED)] * 2, [line("SO-A", SHIPPED, "C1", SIGNED)]):
        with pytest.raises(InvenTreeError, match="订单 SO-A .*超过订购数量"):
            sync_orders(inv, BASICS, fresh)
    assert inv.writes == []


@pytest.mark.parametrize("received_row", [0, 1])
def test_of_two_equal_lines_the_received_one_is_kept(inv, received_row):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1"), line("SO-A", "开始打包", "C1")])
    inv.rows["order/po-line/"][received_row]["received"] = 10.0
    assert sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)]).orders_changed == 1
    assert (inv.po("SO-A")["status"], quantities(inv, "SO-A")) == (COMPLETE, [("10", 10.0)])


def test_a_cancelled_order_with_received_goods_is_not_cancelled_silently(inv):
    """InvenTree 取消采购单时不会撤回已收的库存。"""
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    inv.rows["order/po-line/"][0]["received"] = 3.0
    with pytest.raises(InvenTreeError, match="订单 SO-A .*已收过货，不能自动取消"):
        sync_orders(inv, BASICS, [line("SO-A", CANCELLED, "C1")])
    assert inv.po("SO-A")["status"] == PLACED


def test_an_order_is_completed_when_the_only_lines_left_were_received_by_hand(inv):
    """InvenTree 只在收货时自动完成采购单，删去最后一条没收的商品行后不会。"""
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1"), line("SO-A", "开始打包", "C2", quantity=5)])
    inv.rows["order/po-line/"][0]["received"] = 10.0
    fresh = [line("SO-A", SHIPPED, "C1", SIGNED)]
    result = sync_orders(inv, BASICS, fresh)
    assert (result.orders_changed, result.orders_received) == (1, 0)
    assert (inv.po("SO-A")["status"], quantities(inv, "SO-A")) == (COMPLETE, [("10", 10.0)])
    inv.writes.clear()
    assert counts(sync_orders(inv, BASICS, fresh)) == (0, 0, 0, 0, 0)
    assert inv.writes == []


def test_a_line_added_by_another_import_stops_receiving(inv, monkeypatch):
    """两个导入同时更新一张采购单：对方补的行在本次对齐之后才出现，不能一起收进库存。"""
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    real = orders_sync.sync_freight

    def other_import(client, po_pk, *args, **kwargs):
        [po_line] = inv.list("order/po-line/", order=po_pk)
        inv._add("order/po-line/", {**po_line})
        return real(client, po_pk, *args, **kwargs)

    monkeypatch.setattr(orders_sync, "sync_freight", other_import)
    with pytest.raises(InvenTreeError, match="订单 SO-A .*没有收货"):
        sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)])
    assert [received for _, received in quantities(inv, "SO-A")] == [0.0, 0.0]


def test_more_received_by_hand_during_the_import_stops_receiving(inv, monkeypatch):
    """商品行没变、只有已收数量变了时，收货前也要再查一次。"""
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")] * 2)
    real = orders_sync.sync_freight

    def received_by_hand(client, po_pk, *args, **kwargs):
        inv.list("order/po-line/", order=po_pk)[0]["received"] = 11.0
        return real(client, po_pk, *args, **kwargs)

    monkeypatch.setattr(orders_sync, "sync_freight", received_by_hand)
    with pytest.raises(InvenTreeError, match="订单 SO-A .*超过订购数量"):
        sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)] * 2)
    assert [received for _, received in quantities(inv, "SO-A")] == [11.0, 0.0]


@pytest.mark.parametrize("price", ["0.0312505", "0.0312515", "0.0123445", "0.00818", "0.0000005"])
def test_a_price_with_more_digits_than_inventree_keeps_is_not_a_change(inv, price):
    lines = [replace(line("SO-A", "开始打包", "C1"), unit_price=Decimal(price))]
    sync_orders(inv, BASICS, lines)
    # 以前的版本把导出的单价原样交给 InvenTree 舍入，那时建的在途采购单也不应改动
    inv.rows["order/po-line/"][0]["purchase_price"] = str(round(Decimal(price), 6))
    inv.writes.clear()
    assert sync_orders(inv, BASICS, lines).orders_changed == 0
    assert inv.writes == []


def test_a_line_whose_currency_was_changed_is_corrected(inv):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    inv.rows["order/po-line/"][0]["purchase_price_currency"] = "USD"
    assert sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)]).orders_changed == 1
    assert [li["purchase_price_currency"] for li in inv.rows["order/po-line/"]] == ["CNY"]


def test_a_part_replaced_in_transit_is_created(inv):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    result = sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C2")])
    assert (result.parts_created, result.orders_changed, result.orders_received) == (1, 1, 0)
    [po_line] = inv.list("order/po-line/", order=inv.po("SO-A")["pk"])
    assert po_line["part"] == next(sp["pk"] for sp in inv.rows["company/part/"] if sp["SKU"] == "C2")


def test_reimport_in_transit_writes_nothing(inv):
    """InvenTree 返回的数量与单价是数字，与导出的写法不同。"""
    sync_orders(
        inv, BASICS, [line("SO-A", "开始打包", "C1", quantity=100), line("SO-A", "开始打包", "C1", quantity=100)]
    )
    for po_line in inv.rows["order/po-line/"]:
        po_line.update(quantity=100.0, purchase_price="0.100000")
    inv.writes.clear()
    assert sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1", quantity=100)] * 2).orders_changed == 0
    assert inv.writes == []


@pytest.mark.parametrize("after", [False, True], ids=["before-write", "after-write"])
def test_an_import_interrupted_at_any_write_is_finished_by_the_next_one(after):
    """断网可能在写入之前，也可能在写入之后、收到响应之前。"""
    fresh = [line("SO-A", SHIPPED, "C1", SIGNED, quantity=17), line("SO-A", SHIPPED, "C3", SIGNED, quantity=4)]

    def run(fail_at):
        inv = FakeInvenTree()
        sync_orders(
            inv, BASICS, [line("SO-A", "开始打包", "C1", quantity=100), line("SO-A", "开始打包", "C2", quantity=5)]
        )
        for name in ("post", "delete"):
            real = getattr(inv, name)

            def flaky(path, *args, real=real):
                nonlocal fail_at
                hit = path.startswith("order/po-line/") and fail_at == 0
                if path.startswith("order/po-line/"):
                    fail_at -= 1
                if hit and not after:
                    raise InvenTreeError("断网")
                result = real(path, *args)
                if hit:
                    raise InvenTreeError("断网")
                return result

            setattr(inv, name, flaky)
        try:
            sync_orders(inv, BASICS, fresh)
            interrupted = False
        except InvenTreeError:
            interrupted = True
            # 先补后删：中断时不会留下没有商品的采购单
            assert quantities(inv, "SO-A")
            sync_orders(inv, BASICS, fresh)
        return interrupted, sorted(quantities(inv, "SO-A")), inv.po("SO-A")["status"]

    expected = [("17", 17.0), ("4", 4.0)]
    assert run(-1) == (False, expected, COMPLETE)
    # 补两行、删两行，共 4 次写入
    assert [run(i) for i in range(5)] == [(True, expected, COMPLETE)] * 4 + [(False, expected, COMPLETE)]


def test_stale_export_does_not_touch_a_completed_order(inv):
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)])
    inv.writes.clear()
    result = sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    assert (counts(result), result.awaiting_invoice) == ((0, 0, 0, 0, 0), [])
    assert inv.writes == []
    assert inv.po("SO-A")["status"] == COMPLETE


def test_pending_order_stops_the_import_before_any_write(inv):
    inv.post("order/po/", {"supplier": BASICS.lcsc, "supplier_reference": "SO-P"})
    inv.writes.clear()
    with pytest.raises(InvenTreeError, match="SO-P"):
        sync_orders(inv, BASICS, [line("SO-N", "开始打包", "C9"), line("SO-P", "开始打包", "C1")])
    assert inv.writes == []


def test_cancelled_order_cancels_a_placed_purchase_order_once(inv):
    sync_orders(inv, BASICS, [line("SO-A", "立创商城处理中", "C1"), line("SO-B", SHIPPED, "C2", SIGNED)])
    cancelled = [line("SO-A", CANCELLED, "C1"), line("SO-B", CANCELLED, "C2")]
    assert counts(sync_orders(inv, BASICS, cancelled)) == (0, 0, 0, 0, 1)
    assert (inv.po("SO-A")["status"], inv.po("SO-A")["status_custom_key"]) == (CANCELLED_PO, None)
    assert inv.po("SO-B")["status"] == COMPLETE
    inv.writes.clear()
    assert counts(sync_orders(inv, BASICS, cancelled)) == (0, 0, 0, 0, 0)
    assert inv.writes == []


def test_category_name_is_truncated_then_stripped(inv):
    category = "a" * 99 + " b"
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1", category=category)])
    [created] = inv.rows["part/category/"]
    assert (created["name"], created["parent"]) == ("a" * 99, BASICS.component_root)


def test_receive_outstanding_uses_exact_decimal_quantities():
    class Lines:
        def __init__(self):
            self.posted = []

        def list(self, path, **params):
            return [{"pk": 1, "quantity": 0.3, "received": 0.1}, {"pk": 2, "quantity": 5.0, "received": 5.0}]

        def post(self, path, data):
            self.posted.append(data)

    client = Lines()
    assert receive_outstanding(client, 10, location=1) is True
    assert client.posted == [
        {"location": 1, "items": [{"line_item": 1, "quantity": "0.2", "location": 1, "batch_code": ""}]}
    ]


def test_new_parts_get_a_manufacturer_part_and_a_package_parameter(inv):
    lines = [
        line("SO-A", "开始打包", "C1"),
        line("SO-A", "开始打包", "C2"),
        OrderLine("SO-A", "开始打包", "2026/11/27 11:11", "C3", "", "贴片电阻", "N", "M", "", 1, Decimal(1), None),
    ]
    sync_orders(inv, BASICS, lines)
    [maker] = inv.rows["company/"]
    assert (maker["name"], maker["is_manufacturer"], maker["is_supplier"]) == ("B", True, False)
    mps = {mp["part"]: mp for mp in inv.rows["company/part/manufacturer/"]}
    parts = {p["IPN"]: p["pk"] for p in inv.rows["part/"]}
    assert {(mps[parts[c]]["manufacturer"], mps[parts[c]]["MPN"]) for c in ("C1", "C2")} == {(maker["pk"], "M")}
    assert parts["C3"] not in mps
    supplier = {sp["SKU"]: sp["manufacturer_part"] for sp in inv.rows["company/part/"]}
    assert supplier == {"C1": mps[parts["C1"]]["pk"], "C2": mps[parts["C2"]]["pk"], "C3": None}
    assert all("description" not in sp for sp in inv.rows["company/part/"])
    [template] = [t for t in inv.rows["parameter/template/"] if t["model_type"] == "part.part"]
    assert template["name"] == "封装"
    package = {p["model_id"]: p["data"] for p in inv.rows["parameter/"] if p["template"] == template["pk"]}
    assert package == {parts["C1"]: "0603", parts["C2"]: "0603"}


def test_existing_part_without_a_supplier_part_reuses_its_manufacturer_part(inv):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    inv.rows["company/part/"].clear()
    sync_orders(inv, BASICS, [line("SO-B", "开始打包", "C1")])
    assert len(inv.rows["company/part/manufacturer/"]) == 1
    assert inv.rows["company/part/"][0]["manufacturer_part"] == inv.rows["company/part/manufacturer/"][0]["pk"]


def test_order_details_become_parameters_and_a_start_date(inv):
    details = {
        "shipped_at": "2026/11/28 15:00",
        "courier": "顺丰微小件",
        "tracking_no": "SF0001",
        "invoiced_at": "",
        "bom_tag": "运费已退",
    }
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, **details)])
    assert (inv.po("SO-A")["start_date"], inv.po("SO-A")["description"]) == ("2026-11-27", "2026/11/27 11:11")
    assert inv.params("SO-A") == {
        "下单时间": "2026/11/27 11:11",
        "发货日期": "2026/11/28 15:00",
        "快递公司": "顺丰微小件",
        "快递单号": "SF0001",
        "签收日期": SIGNED,
        "发票号": "2695",
        "bom标识": "运费已退",
    }
    assert inv.po("SO-A")["batches"] == {"SO-A"}


def test_parameters_follow_a_placed_order_but_a_completed_one_reports_missing_ones(inv):
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", bom_tag="旧")])
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, bom_tag="新")])
    assert inv.po("SO-A")["status"] == COMPLETE
    assert inv.params("SO-A")["bom标识"] == "新"
    inv.writes.clear()
    late = line("SO-A", SHIPPED, "C1", SIGNED, bom_tag="更旧", courier="顺丰", invoiced_at="2026/12/02 09:00")
    result = sync_orders(inv, BASICS, [late, line("SO-B", SHIPPED, "C2", SIGNED)])
    assert result.parameters_skipped == {"SO-A": ["快递公司", "开票时间"]}
    assert inv.params("SO-A")["bom标识"] == "新"
    assert "快递公司" not in inv.params("SO-A")
    assert (result.orders_received, inv.po("SO-B")["status"]) == (1, COMPLETE)


def test_every_order_that_waits_or_misses_parameters_is_listed(inv):
    done = [line(no, SHIPPED, "C1", SIGNED) for no in ("SO-A", "SO-B")]
    sync_orders(inv, BASICS, done)
    late = [line(no, SHIPPED, "C1", SIGNED, courier="顺丰") for no in ("SO-A", "SO-B")]
    waiting = [line(no, SHIPPED, "C2", SIGNED, invoice_no="") for no in ("SO-C", "SO-D")]
    result = sync_orders(inv, BASICS, late + waiting)
    assert result.parameters_skipped == {"SO-A": ["快递公司"], "SO-B": ["快递公司"]}
    assert result.awaiting_invoice == ["SO-C", "SO-D"]


def test_a_signed_order_waits_for_its_invoice_before_it_is_received(inv):
    waiting = line("SO-A", SHIPPED, "C1", SIGNED, invoice_no="")
    other = line("SO-B", SHIPPED, "C2", SIGNED)
    result = sync_orders(inv, BASICS, [waiting, other])
    assert (result.orders_received, result.awaiting_invoice) == (1, ["SO-A"])
    assert (inv.po("SO-A")["status"], quantities(inv, "SO-A")) == (PLACED, [("10", 0.0)])
    assert inv.po("SO-A")["status_custom_key"] == inv.state_key(AWAITING_INVOICE)

    inv.writes.clear()
    assert sync_orders(inv, BASICS, [waiting, other]).awaiting_invoice == ["SO-A"]
    assert inv.writes == []

    invoiced = [line("SO-A", SHIPPED, "C1", SIGNED, invoiced_at="2026/12/02 09:00"), other]
    result = sync_orders(inv, BASICS, invoiced)
    assert (result.orders_received, result.parameters_written, result.awaiting_invoice) == (1, 2, [])
    assert (inv.po("SO-A")["status"], quantities(inv, "SO-A")) == (COMPLETE, [("10", 10.0)])
    assert (inv.params("SO-A")["发票号"], inv.params("SO-A")["开票时间"]) == ("2695", "2026/12/02 09:00")

    inv.writes.clear()
    sync_orders(inv, BASICS, invoiced)
    assert inv.writes == []


OLD = [line("SO-A", SHIPPED, "C1", quantity=100, freight=Decimal(9)), line("SO-A", SHIPPED, "C2", freight=Decimal(9))]
REFUNDED = [line("SO-A", SHIPPED, "C1", SIGNED, quantity=17, invoice_no="")]


def cut_before_the_state(inv, monkeypatch):
    """签收日期已写、状态还没写时断网。"""
    patch = inv.patch

    def broken(path, data):
        if "status_custom_key" in data:
            raise InvenTreeError("断网")
        return patch(path, data)

    monkeypatch.setattr(inv, "patch", broken)
    with pytest.raises(InvenTreeError, match="断网"):
        sync_orders(inv, BASICS, REFUNDED)
    monkeypatch.setattr(inv, "patch", patch)


def change_the_state(inv, monkeypatch):
    sync_orders(inv, BASICS, REFUNDED)
    inv.po("SO-A")["status_custom_key"] = inv.state_key(IN_TRANSIT)


def rename_the_state(inv, monkeypatch):
    sync_orders(inv, BASICS, REFUNDED)
    next(s for s in inv.rows["generic/status/custom/"] if s["label"] == AWAITING_INVOICE)["label"] = "等发票"


@pytest.mark.parametrize(
    "until_signed",
    [lambda inv, _: sync_orders(inv, BASICS, REFUNDED), cut_before_the_state, change_the_state, rename_the_state],
    ids=["waiting", "interrupted", "state-changed", "state-renamed"],
)
def test_an_older_unsigned_export_does_not_change_a_signed_order(inv, monkeypatch, until_signed):
    """单独导入以前的对账单时，数量不能变回退款前的，否则这时手工收货会多入库。以签收日期为准，状态可能没写成或被改过。"""
    sync_orders(inv, BASICS, OLD)
    until_signed(inv, monkeypatch)
    inv.writes.clear()
    assert sync_orders(inv, BASICS, OLD).awaiting_invoice == ["SO-A"]
    assert inv.writes == []
    assert (quantities(inv, "SO-A"), inv.extras("SO-A")) == ([("17", 0.0)], [])
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, quantity=17)])
    assert (quantities(inv, "SO-A"), inv.po("SO-A")["status"]) == ([("17", 17.0)], COMPLETE)


def test_an_ignored_older_export_creates_no_parts(inv):
    """旧对账单中已退款、从没建过的料，建了以后 BOM 会当成买过。"""
    sync_orders(inv, BASICS, REFUNDED)
    inv.writes.clear()
    result = sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1", quantity=100), line("SO-A", "开始打包", "C2")])
    assert (result.parts_created, inv.writes) == (0, [])


def test_an_ignored_older_export_still_reports_too_much_received_by_hand(inv):
    sync_orders(inv, BASICS, [*REFUNDED, line("SO-A", SHIPPED, "C2", SIGNED, invoice_no="")])
    inv.list("order/po-line/", order=inv.po("SO-A")["pk"])[0]["received"] = 18.0
    with pytest.raises(InvenTreeError, match="已收数量超过订购数量"):
        sync_orders(inv, BASICS, OLD)


def test_an_unsigned_order_marked_as_waiting_by_hand_still_follows_the_export(inv):
    sync_orders(inv, BASICS, [*OLD, line("SO-Z", SHIPPED, "C9", SIGNED, invoice_no="")])
    inv.po("SO-A")["status_custom_key"] = inv.state_key(AWAITING_INVOICE)
    result = sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", quantity=17)])
    assert (quantities(inv, "SO-A"), result.awaiting_invoice) == ([("17", 0.0)], [])


def mixed(first, second):
    """两行都已签收，只有一行有发票号与开票时间。"""
    at = "2026/12/02 09:00"
    return [
        line("SO-A", SHIPPED, code, SIGNED, invoice_no=no, invoiced_at=at if no else "")
        for code, no in (("C1", first), ("C2", second))
    ]


@pytest.mark.parametrize("invoices", [("2695", ""), ("", "2695")])
def test_one_line_with_an_invoice_is_enough_for_the_whole_order(inv, invoices):
    result = sync_orders(inv, BASICS, mixed(*invoices))
    assert (result.orders_received, result.awaiting_invoice) == (1, [])
    assert (inv.params("SO-A")["发票号"], inv.params("SO-A")["开票时间"]) == ("2695", "2026/12/02 09:00")
    assert inv.rows["generic/status/custom/"] == []


def test_an_invoice_on_a_later_line_is_reported_when_it_cannot_be_written(inv):
    sync_orders(inv, BASICS, mixed("", ""))
    receive_outstanding(inv, inv.po("SO-A")["pk"], BASICS.inbox)
    assert sync_orders(inv, BASICS, mixed("", "2695")).parameters_skipped == {"SO-A": ["发票号", "开票时间"]}


@pytest.mark.parametrize("details", [{"invoice_no": "2695"}, {"invoiced_at": "2026/12/02 09:00"}])
def test_an_invoice_alone_does_not_receive_the_order(inv, details):
    """没有签收日期，或只有开票时间而没有发票号时，都不收货。"""
    signed = None if "invoice_no" in details else SIGNED
    result = sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", signed, **{"invoice_no": "", **details})])
    assert (result.orders_received, inv.po("SO-A")["status"]) == (0, PLACED)


def test_an_order_received_by_hand_while_waiting_for_its_invoice_is_not_received_again(inv):
    waiting = line("SO-A", SHIPPED, "C1", SIGNED, invoice_no="")
    sync_orders(inv, BASICS, [waiting])
    receive_outstanding(inv, inv.po("SO-A")["pk"], BASICS.inbox)
    inv.writes.clear()
    result = sync_orders(inv, BASICS, [waiting])
    assert (result.orders_received, result.awaiting_invoice, inv.writes) == (0, [], [])
    result = sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)])
    assert (result.orders_received, quantities(inv, "SO-A")) == (0, [("10", 10.0)])
    assert result.parameters_skipped == {"SO-A": ["发票号"]}


def test_freight_is_an_extra_line_written_before_the_order_is_issued(inv):
    result = sync_orders(
        inv, BASICS, [line("SO-A", "立创商城处理中", "C1", freight=Decimal(3)), line("SO-B", "开始打包", "C2")]
    )
    assert result.freight_written == 1
    assert inv.extras("SO-A") == [("运费", "", "3")]
    assert inv.extras("SO-B") == []
    assert inv.writes.index(("POST", "order/po-extra-line/")) < inv.writes.index(
        ("POST", f"order/po/{inv.po('SO-A')['pk']}/issue/")
    )


def test_freight_follows_the_export_until_the_order_is_received(inv):
    sync_orders(inv, BASICS, [line("SO-A", "立创商城处理中", "C1", freight=Decimal(9))])
    shipped = line("SO-A", SHIPPED, "C1", tracking_no="JDVC0001", freight=Decimal(9))
    assert sync_orders(inv, BASICS, [shipped]).freight_written == 1
    assert inv.extras("SO-A") == [("运费", "快递单号 JDVC0001", "9")]
    refunded = line("SO-A", SHIPPED, "C1", SIGNED, tracking_no="JDVC0001")
    assert sync_orders(inv, BASICS, [refunded]).freight_written == 1
    assert inv.extras("SO-A") == []
    assert inv.po("SO-A")["status"] == COMPLETE
    inv.writes.clear()
    late = line("SO-A", SHIPPED, "C1", SIGNED, tracking_no="JDVC0001", freight=Decimal(9))
    assert sync_orders(inv, BASICS, [late]).freight_written == 0
    assert inv.writes == []


def test_reimport_with_freight_and_details_writes_nothing(inv):
    lines = [
        line("SO-A", SHIPPED, "C1", SIGNED, tracking_no="JDVC0001", freight=Decimal(3)),
        line("SO-B", SHIPPED, "C2", tracking_no="JDVC0002", invoice_no="2695", freight=Decimal("1.5")),
    ]
    sync_orders(inv, BASICS, lines)
    inv.writes.clear()
    result = sync_orders(inv, BASICS, lines)
    assert (result.parameters_written, result.freight_written) == (0, 0)
    assert inv.writes == []


def test_a_purchase_order_cancelled_in_inventree_gets_no_parameters(inv):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    inv.po("SO-A")["status"] = CANCELLED_PO
    inv.writes.clear()
    result = sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", tracking_no="JDVC0001")])
    assert (result.parameters_written, result.parameters_skipped) == (0, {})
    assert inv.writes == []
