import re
from decimal import Decimal

import pytest

from bom_ledger.inventree_client import InvenTreeError
from bom_ledger.lcsc_orders import CANCELLED, SHIPPED, OrderLine
from bom_ledger.orders_sync import IN_TRANSIT, PENDING, PLACED, receive_outstanding, sync_orders
from bom_ledger.setup_data import Basics

COMPLETE, CANCELLED_PO = 30, 40
BASICS = Basics(inbox=1, cabinet=2, bags=3, lcsc=7, component_root=100)


class FakeInvenTree:
    """内存中的 InvenTree：只实现 sync_orders 用到的接口，状态流转与实测一致（收齐后完成，只有待下单与已下单能取消）。"""

    def __init__(self):
        self.rows = {path: [] for path in ("part/", "company/part/", "part/category/", "generic/status/custom/", "order/po/", "order/po-line/")}
        self.writes = []
        self.next_pk = 1000

    def _add(self, path, data):
        self.next_pk += 1
        row = {"pk": self.next_pk, **data}
        self.rows[path].append(row)
        return row

    def _po(self, pk):
        return next(po for po in self.rows["order/po/"] if po["pk"] == pk)

    def list(self, path, **params):
        rows = self.rows[path]
        if path == "part/category/":
            return [r for r in rows if r["name"] == params["name"]]
        if path == "part/":
            return [r for r in rows if re.search(params.get("IPN_regex", ""), r["IPN"])]
        if path in ("company/part/", "order/po/"):
            return [r for r in rows if r["supplier"] == params["supplier"]]
        if path == "order/po-line/":
            return [r for r in rows if r["order"] == params["order"]]
        return list(rows)

    def get(self, path, **params):
        assert path == "contenttype/model/purchaseorder/"
        return {"pk": 99}

    def post(self, path, data):
        self.writes.append(("POST", path))
        if path == "order/po/":
            return self._add(path, {**data, "status": PENDING, "status_custom_key": None})
        if path == "order/po-line/":
            return self._add(path, {**data, "received": 0.0})
        if path in self.rows:
            return self._add(path, {"parent": None, **data})
        pk, action = int(path.split("/")[2]), path.split("/")[3]
        po = self._po(pk)
        if action == "issue":
            po["status"] = PLACED
        elif action == "receive":
            lines = {li["pk"]: li for li in self.rows["order/po-line/"]}
            for item in data["items"]:
                lines[item["line_item"]]["received"] += float(item["quantity"])
            if all(li["received"] >= float(li["quantity"]) for li in self.list("order/po-line/", order=pk)):
                po["status"], po["status_custom_key"] = COMPLETE, None
        elif action == "cancel":
            if po["status"] not in (PENDING, PLACED):
                raise InvenTreeError(f"POST {path} -> 400")
            po["status"], po["status_custom_key"] = CANCELLED_PO, None
        return po

    def patch(self, path, data):
        self.writes.append(("PATCH", path))
        po = self._po(int(path.split("/")[2]))
        po.update(data)
        return po

    def po(self, order_no):
        return next((po for po in self.rows["order/po/"] if po["supplier_reference"] == order_no), None)

    def state_key(self, label):
        return next(s["key"] for s in self.rows["generic/status/custom/"] if s["label"] == label)


def line(order_no, status, c_code, received_at=None, category="贴片电阻", quantity=10):
    return OrderLine(order_no, status, "2026/11/27 11:11", c_code, "B", category, "N", "M", "0603", quantity, Decimal("0.1"), received_at)


SIGNED = "2026/12/01 10:00"


def counts(result):
    return (result.parts_created, result.orders_created, result.orders_received, result.states_updated, result.orders_cancelled)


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
    assert counts(sync_orders(inv, BASICS, lines)) == (0, 0, 0, 0, 0)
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


def test_stale_export_does_not_touch_a_completed_order(inv):
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED)])
    inv.writes.clear()
    assert counts(sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])) == (0, 0, 0, 0, 0)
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
        posted = []

        def list(self, path, **params):
            return [{"pk": 1, "quantity": 0.3, "received": 0.1}, {"pk": 2, "quantity": 5.0, "received": 5.0}]

        def post(self, path, data):
            self.posted.append(data)

    client = Lines()
    assert receive_outstanding(client, 10, location=1) is True
    assert client.posted == [{"location": 1, "items": [{"line_item": 1, "quantity": "0.2", "location": 1}]}]
