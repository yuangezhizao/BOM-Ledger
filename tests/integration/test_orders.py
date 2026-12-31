import uuid

import openpyxl
import pytest

from bom_ledger.inventree_client import InvenTreeError
from bom_ledger.lcsc_orders import CANCELLED, read_order_file, read_order_files
from bom_ledger.orders_sync import IN_TRANSIT, PENDING, PO_MODEL, sync_orders
from tests.conftest import ORDER_HEADER, fee_row, order_row

pytestmark = pytest.mark.integration


def test_orders_import_is_idempotent(client, basics, order_file):
    lines = read_order_file(order_file)
    sync_orders(client, basics, lines)
    again = sync_orders(client, basics, lines)
    assert (again.parts_created, again.orders_created, again.orders_received, again.states_updated) == (0, 0, 0, 0)
    assert (again.parameters_written, again.freight_written) == (0, 0)
    shipped = client.find_one("order/po/", "supplier_reference", "SO-T1", supplier=basics.lcsc)
    processing = client.find_one("order/po/", "supplier_reference", "SO-T2", supplier=basics.lcsc)
    assert shipped["status"] == 30
    assert sum(float(i["quantity"]) for i in client.list("stock/", purchase_order=shipped["pk"])) == 300
    states = {
        s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")
    }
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
    signed = (
        signed_no,
        "已发货",
        c1,
        "FOJAN(富捷)",
        "贴片电阻",
        "10kΩ ±1% 100mW 厚膜电阻 编带",
        "FRC0603F1002TS",
        "0603",
        50,
        0.008,
    )
    shipped = (
        shipped_no,
        "已发货",
        c2,
        "HRE(芯声)",
        "贴片电容(MLCC)",
        "10uF ±10% 25V 编带",
        "CGA0603X5R106K250JT",
        "0603",
        20,
        0.05,
    )
    old = make_order_file("old.xlsx", signed, (*shipped, None))
    new = make_order_file("new.xlsx", signed, (*shipped, "2026/12/11 15:00"))

    def po(order_no):
        return client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)

    def stock(order):
        return [(float(i["quantity"]), i["location"]) for i in client.list("stock/", purchase_order=order["pk"])]

    first = sync_orders(client, basics, read_order_file(old))
    assert (first.parts_created, first.orders_created, first.orders_received, first.states_updated) == (2, 2, 1, 1)
    in_transit = {
        s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")
    }[IN_TRANSIT]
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


def test_refund_in_transit_receives_only_what_was_shipped(client, basics, make_order_file):
    """在途时缺货：数量变小、少一行，签收后只收实发的数量。"""
    run = uuid.uuid4().int % 10**9
    order_no, c1, c2 = f"SO-U{run}-R", f"C95{run:09d}1", f"C95{run:09d}2"

    def row(c_code, quantity, received=None):
        return (
            order_no,
            "已发货",
            c_code,
            "HRE(芯声)",
            "贴片电容(MLCC)",
            "10uF ±10% 25V 编带",
            "CGA0603X5R106K250JT",
            "0603",
            quantity,
            0.0512,
            received,
        )

    old = make_order_file("old.xlsx", row(c1, 100), row(c2, 5))
    new = make_order_file("new.xlsx", row(c1, 17, "2026/12/11 15:00"))
    assert sync_orders(client, basics, read_order_files([old])).orders_created == 1
    again = sync_orders(client, basics, read_order_files([old]))
    assert (again.orders_changed, again.states_updated) == (0, 0)
    result = sync_orders(client, basics, read_order_files([new, old]))
    assert (result.orders_changed, result.orders_received) == (1, 1)
    po = client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)
    assert po["status"] == 30
    assert [(float(li["quantity"]), float(li["received"])) for li in client.list("order/po-line/", order=po["pk"])] == [
        (17, 17)
    ]
    assert [float(i["quantity"]) for i in client.list("stock/", purchase_order=po["pk"])] == [17]


def test_refund_after_the_rest_was_received_by_hand_completes_the_order(client, basics, make_order_file):
    """InvenTree 只在收货时自动完成采购单；单价多于 6 位小数时，InvenTree 存的值与导出不同，不算改动。"""
    run = uuid.uuid4().int % 10**9
    order_no, c1, c2 = f"SO-U{run}-H", f"C93{run:09d}1", f"C93{run:09d}2"

    def row(c_code, received=None):
        return (order_no, "已发货", c_code, "B", "贴片电阻", "N", "M", "0603", 10, 0.0312505, received)

    old = make_order_file("old.xlsx", row(c1), row(c2))
    sync_orders(client, basics, read_order_files([old]))
    assert sync_orders(client, basics, read_order_files([old])).orders_changed == 0
    po = client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)
    first = min(client.list("order/po-line/", order=po["pk"]), key=lambda li: li["pk"])
    client.post(
        f"order/po/{po['pk']}/receive/",
        {
            "location": basics.inbox,
            "items": [{"line_item": first["pk"], "quantity": "10", "location": basics.inbox, "batch_code": ""}],
        },
    )
    new = make_order_file("new.xlsx", row(c1, "2026/12/11 15:00"))
    result = sync_orders(client, basics, read_order_files([new]))
    assert (result.orders_changed, result.orders_received) == (1, 0)
    assert client.get(f"order/po/{po['pk']}/")["status"] == 30
    assert [float(i["quantity"]) for i in client.list("stock/", purchase_order=po["pk"])] == [10]


def test_goods_received_by_hand_stop_the_import_when_they_do_not_match(client, basics, make_order_file):
    """InvenTree 允许多收，取消采购单时也不撤回库存；两种情况都停下，不改采购单与库存。"""
    run = uuid.uuid4().int % 10**9

    def row(order_no, status, received=None):
        return (order_no, status, f"C91{run:09d}1", "B", "贴片电阻", "N", "M", "0603", 10, 0.1, received)

    def import_rows(name, *rows):
        return sync_orders(client, basics, read_order_files([make_order_file(name, *rows)]))

    over, cancelled = f"SO-U{run}-O", f"SO-U{run}-C"
    import_rows("old.xlsx", row(over, "已发货"), row(over, "已发货"), row(cancelled, "已发货"))
    pks = {}
    for order_no, quantity in ((over, "11"), (cancelled, "3")):
        pks[order_no] = client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)["pk"]
        first = min(client.list("order/po-line/", order=pks[order_no]), key=lambda li: li["pk"])
        client.post(
            f"order/po/{pks[order_no]}/receive/",
            {
                "location": basics.inbox,
                "items": [{"line_item": first["pk"], "quantity": quantity, "location": basics.inbox, "batch_code": ""}],
            },
        )
    signed = row(over, "已发货", "2026/12/11 15:00")
    with pytest.raises(InvenTreeError, match=f"订单 {over} .*超过订购数量"):
        import_rows("signed.xlsx", signed, signed)
    with pytest.raises(InvenTreeError, match=f"订单 {cancelled} .*已收过货，不能自动取消"):
        import_rows("cancelled.xlsx", row(cancelled, CANCELLED))
    for order_no, quantity in ((over, 11), (cancelled, 3)):
        assert client.get(f"order/po/{pks[order_no]}/")["status"] == 20
        assert [float(i["quantity"]) for i in client.list("stock/", purchase_order=pks[order_no])] == [quantity]


def test_rows_with_the_same_part_stay_separate_lines_with_their_own_prices(client, basics, make_order_file):
    """InvenTree 默认把同一零件的商品行合并，单价沿用第一行的。"""
    run = uuid.uuid4().int % 10**9
    order_no = f"SO-U{run}-S"
    path = make_order_file(
        "same.xlsx",
        *[
            (order_no, "已发货", f"C94{run:09d}1", "B", "贴片电阻", "N", "M", "0603", quantity, price, None)
            for quantity, price in ((10, 0.1), (20, 0.05))
        ],
    )
    sync_orders(client, basics, read_order_files([path]))
    po = client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)
    lines = client.list("order/po-line/", order=po["pk"])
    assert sorted((float(li["quantity"]), float(li["purchase_price"])) for li in lines) == [(10, 0.1), (20, 0.05)]
    assert sync_orders(client, basics, read_order_files([path])).orders_changed == 0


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
        return {
            s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")
        }[label]

    first = sync("立创商城处理中")
    assert (first.orders_created, first.states_updated) == (1, 1)
    for status, label in [("开始打包", "开始打包"), ("已发货", IN_TRANSIT)]:
        result = sync(status)
        assert (result.orders_created, result.orders_received, result.states_updated) == (0, 0, 1)
        assert (po()["status"], po()["status_custom_key"]) == (20, state(label))
    assert sync(CANCELLED).orders_cancelled == 1
    assert (po()["status"], po()["status_custom_key"]) == (40, None)
    assert sync(CANCELLED).orders_cancelled == 0


def test_manufacturer_parts_parameters_freight_and_batch(client, basics, tmp_path):
    """制造商零件、封装参数、采购单参数、运费附加行与收货批号；运费随导出变化直到收货（spec 2026-12-21 Q2–Q4）。"""
    run = uuid.uuid4().int % 10**9
    order_no, c_code, tracking = f"SO-F{run}", f"C94{run:09d}1", f"JDVC{run:09d}"

    def export(name, received=None, freight=9, **extra):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append([None, "￥1"])
        ws.append(ORDER_HEADER)
        ws.append(
            order_row(
                order_no,
                "已发货" if extra else "立创商城处理中",
                c_code,
                "FOJAN(富捷)",
                "贴片电阻",
                "10kΩ ±1% 100mW 厚膜电阻 编带",
                "FRC0603F1002TS",
                "0603",
                50,
                0.008,
                received,
                **extra,
            )
        )
        if freight:
            ws.append(fee_row(freight))
        wb.save(tmp_path / name)
        return read_order_file(tmp_path / name)

    def po():
        return client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)

    def extras():
        return [
            (e["reference"], e["description"], float(e["price"]))
            for e in client.list("order/po-extra-line/", order=po()["pk"])
        ]

    def params():
        names = {t["pk"]: t["name"] for t in client.list("parameter/template/", model_type=PO_MODEL)}
        return {
            names[p["template"]]: p["data"]
            for p in client.list("parameter/", model_type=PO_MODEL)
            if p["model_id"] == po()["pk"]
        }

    first = sync_orders(client, basics, export("placed.xlsx"))
    assert (first.orders_created, first.freight_written) == (1, 1)
    assert (po()["start_date"], po()["description"]) == ("2026-09-04", "2026/09/04 23:39")
    assert extras() == [("运费", "", 9.0)]
    part = client.find_one("part/", "IPN", c_code, IPN=c_code)
    [mp] = client.list("company/part/manufacturer/", part=part["pk"])
    assert (mp["MPN"], client.get(f"company/{mp['manufacturer']}/")["name"]) == ("FRC0603F1002TS", "FOJAN(富捷)")
    supplier_part = client.find_one("company/part/", "SKU", c_code, supplier=basics.lcsc)
    assert supplier_part["manufacturer_part"] == mp["pk"]
    assert not supplier_part["description"]
    package = {
        p["template_detail"]["name"]: p["data"]
        for p in client.list("parameter/", model_type="part.part")
        if p["model_id"] == part["pk"]
    }
    assert package == {"封装": "0603"}

    shipped = sync_orders(client, basics, export("shipped.xlsx", 快递单号=tracking, 发货日期="2026/09/05 10:00"))
    assert (shipped.freight_written, shipped.parameters_written) == (1, 2)
    assert extras() == [("运费", f"快递单号 {tracking}", 9.0)]
    # 运费与参数的比对依赖真实 API 返回的数值与文本格式，同一份导出再导入不应写入。
    again = sync_orders(client, basics, export("shipped-again.xlsx", 快递单号=tracking, 发货日期="2026/09/05 10:00"))
    assert (again.freight_written, again.parameters_written) == (0, 0)

    details = {"freight": 0, "快递单号": tracking, "发货日期": "2026/09/05 10:00"}
    signed = sync_orders(client, basics, export("signed.xlsx", "2026/09/07 09:00", **details, 发票号=None))
    assert (signed.orders_received, signed.freight_written, signed.awaiting_invoice) == (0, 1, [order_no])
    assert extras() == []
    assert (po()["status"], client.list("stock/", purchase_order=po()["pk"])) == (20, [])

    invoiced = sync_orders(client, basics, export("invoiced.xlsx", "2026/09/07 09:00", **details, 发票号="2695"))
    assert (invoiced.orders_received, invoiced.parameters_written, invoiced.awaiting_invoice) == (1, 1, [])
    assert po()["status"] == 30
    assert {i["batch"] for i in client.list("stock/", purchase_order=po()["pk"])} == {order_no}
    assert params() == {
        "下单时间": "2026/09/04 23:39",
        "发货日期": "2026/09/05 10:00",
        "快递单号": tracking,
        "签收日期": "2026/09/07 09:00",
        "发票号": "2695",
    }
    again = sync_orders(client, basics, export("invoiced-again.xlsx", "2026/09/07 09:00", **details, 发票号="2695"))
    assert (again.freight_written, again.parameters_written, again.awaiting_invoice) == (0, 0, [])

    late = export("late.xlsx", "2026/09/07 09:00", **details, 发票号="2695", 开票时间="2026/09/08 10:00")
    result = sync_orders(client, basics, late)
    assert (result.parameters_written, result.parameters_skipped) == (0, {order_no: ["开票时间"]})
    assert "开票时间" not in params()
