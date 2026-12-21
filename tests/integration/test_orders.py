import uuid

import pytest

from bom_ledger.inventree_client import InvenTreeError
from bom_ledger.lcsc_orders import CANCELLED, read_order_file
from bom_ledger.orders_sync import IN_TRANSIT, PENDING, sync_orders

pytestmark = pytest.mark.integration


def test_orders_import_is_idempotent(client, basics, order_file):
    lines = read_order_file(order_file)
    sync_orders(client, basics, lines)
    again = sync_orders(client, basics, lines)
    assert (again.parts_created, again.orders_created, again.orders_received, again.states_updated) == (0, 0, 0, 0)
    shipped = client.find_one("order/po/", "supplier_reference", "SO-T1", supplier=basics.lcsc)
    processing = client.find_one("order/po/", "supplier_reference", "SO-T2", supplier=basics.lcsc)
    assert shipped["status"] == 30
    assert sum(float(i["quantity"]) for i in client.list("stock/", purchase_order=shipped["pk"])) == 300
    states = {s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")}
    assert processing["status"] == 20
    assert processing["status_custom_key"] == states["立创商城处理中"]
    part = client.find_one("part/", "IPN", "C88000000001", IPN="C88000000001")
    assert part["description"].startswith("1kΩ")
    assert client.find_one("company/part/", "SKU", "C88000000001", supplier=basics.lcsc) is not None
    assert client.find_one("order/po/", "supplier_reference", "SO-T3", supplier=basics.lcsc) is None


def test_orders_follow_signing_and_ignore_stale_exports(client, basics, make_order_file):
    """订单编号与 C 编号每次运行都不同，复用的实例上也会走新建与收货流程。"""
    run = uuid.uuid4().int % 10**9
    signed_no, shipped_no = f"SO-U{run}-1", f"SO-U{run}-2"
    c1, c2 = f"C97{run:09d}1", f"C97{run:09d}2"
    signed = (signed_no, "已发货", c1, "FOJAN(富捷)", "贴片电阻", "10kΩ ±1% 100mW 厚膜电阻 编带", "FRC0603F1002TS", "0603", 50, 0.008)
    shipped = (shipped_no, "已发货", c2, "HRE(芯声)", "贴片电容(MLCC)", "10uF ±10% 25V 编带", "CGA0603X5R106K250JT", "0603", 20, 0.05)
    old = make_order_file("old.xlsx", signed, (*shipped, None))
    new = make_order_file("new.xlsx", signed, (*shipped, "2026/12/11 15:00"))

    def po(order_no):
        return client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)

    def stock(order):
        return [(float(i["quantity"]), i["location"]) for i in client.list("stock/", purchase_order=order["pk"])]

    first = sync_orders(client, basics, read_order_file(old))
    assert (first.parts_created, first.orders_created, first.orders_received, first.states_updated) == (2, 2, 1, 1)
    in_transit = {s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")}[IN_TRANSIT]
    assert po(signed_no)["status"] == 30
    assert stock(po(signed_no)) == [(50, basics.inbox)]
    assert (po(shipped_no)["status"], po(shipped_no)["status_custom_key"]) == (20, in_transit)
    assert stock(po(shipped_no)) == []

    again = sync_orders(client, basics, read_order_file(old))
    assert (again.parts_created, again.orders_created, again.orders_received, again.states_updated) == (0, 0, 0, 0)

    newer = sync_orders(client, basics, read_order_file(new))
    assert (newer.parts_created, newer.orders_created, newer.orders_received, newer.states_updated) == (0, 0, 1, 0)
    completed = po(shipped_no)
    assert completed["status"] == 30
    assert stock(completed) == [(20, basics.inbox)]

    stale = sync_orders(client, basics, read_order_file(old))
    assert (stale.parts_created, stale.orders_created, stale.orders_received, stale.states_updated) == (0, 0, 0, 0)
    after = po(shipped_no)
    assert (after["status"], after["status_custom_key"]) == (completed["status"], completed["status_custom_key"])


def test_pending_order_left_by_an_interrupted_run_fails_loudly(client, basics, make_order_file):
    run = uuid.uuid4().int % 10**9
    order_no = f"SO-P{run}"
    po = client.post("order/po/", {"supplier": basics.lcsc, "supplier_reference": order_no, "order_currency": "CNY"})
    assert po["status"] == PENDING
    row = (order_no, "立创商城处理中", f"C96{run:09d}1", "B", "贴片电阻", "N", "M", "0603", 10, 0.1)
    with pytest.raises(InvenTreeError, match=rf"{order_no}.*{po['pk']}"):
        sync_orders(client, basics, read_order_file(make_order_file("pending.xlsx", row)))


def test_custom_states_follow_the_lcsc_status_and_cancellation(client, basics, make_order_file):
    run = uuid.uuid4().int % 10**9
    order_no = f"SO-S{run}"

    def sync(status):
        row = (order_no, status, f"C95{run:09d}1", "B", "贴片电阻", "N", "M", "0603", 10, 0.1, None)
        return sync_orders(client, basics, read_order_file(make_order_file(f"{status}.xlsx", row)))

    def po():
        return client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)

    def state(label):
        return {s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")}[label]

    first = sync("立创商城处理中")
    assert (first.orders_created, first.states_updated) == (1, 1)
    for status, label in [("开始打包", "开始打包"), ("已发货", IN_TRANSIT)]:
        result = sync(status)
        assert (result.orders_created, result.orders_received, result.states_updated) == (0, 0, 1)
        assert (po()["status"], po()["status_custom_key"]) == (20, state(label))
    assert sync(CANCELLED).orders_cancelled == 1
    assert (po()["status"], po()["status_custom_key"]) == (40, None)
    assert sync(CANCELLED).orders_cancelled == 0
