import re
from decimal import Decimal

import pytest

from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.lcsc_orders import CANCELLED, SHIPPED, OrderLine
from bom_ledger.orders_sync import IN_TRANSIT, PENDING, PLACED, PO_MODEL, receive_outstanding, sync_orders
from bom_ledger.setup_data import Basics

COMPLETE, CANCELLED_PO = 30, 40
BASICS = Basics(inbox=1, cabinet=2, bags=3, lcsc=7, component_root=100)


class FakeInvenTree:
    """内存中的 InvenTree：只实现 sync_orders 用到的接口，状态流转与实测一致。

    收齐后完成，只有待下单与已下单能取消；已完成的采购单被锁定，不能再改附加行（spec 2026-12-21 §2.8.1）；参数按「对象 + 模板」唯一；
    同一零件的商品行默认合并（spec 2026-12-25 §2.4）。
    """

    PATHS = ("part/", "company/", "company/part/", "company/part/manufacturer/", "part/category/", "generic/status/custom/",
             "order/po/", "order/po-line/", "order/po-extra-line/", "parameter/template/", "parameter/", "stock/location/")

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
            # 默认并入同一零件已有的行（InvenTree 1.7.6 的 PurchaseOrderLineItemViewSet.create）
            data = dict(data)
            merge = data.pop("merge_items", True)
            same = next((li for li in self.list(path, order=data["order"]) if li["part"] == data["part"]), None)
            if merge and same is not None:
                same["quantity"] = str(float(same["quantity"]) + float(data["quantity"]))
                return same
            return self._add(path, {**data, "received": 0.0})
        if path == "order/po-extra-line/":
            self._locked(data["order"])
        if path == "parameter/":
            assert not [r for r in self.rows[path] if (r["model_type"], r["model_id"], r["template"]) == (data["model_type"], data["model_id"], data["template"])]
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
                po.setdefault("batches", set()).add(item["batch_code"])
                po.setdefault("locations", []).append(item["location"])
            if all(li["received"] >= float(li["quantity"]) for li in self.list("order/po-line/", order=pk)):
                po["status"], po["status_custom_key"] = COMPLETE, None
        elif action == "cancel":
            if po["status"] not in (PENDING, PLACED):
                raise InvenTreeError(f"POST {path} -> 400")
            po["status"], po["status_custom_key"] = CANCELLED_PO, None
        return po

    def patch(self, path, data):
        self.writes.append(("PATCH", path))
        base, row = self._row(path)
        if base == "order/po-extra-line/":
            self._locked(row["order"])
        row.update(data)
        return row

    def delete(self, path):
        self.writes.append(("DELETE", path))
        base, row = self._row(path)
        self._locked(row["order"])
        self.rows[base].remove(row)

    def extras(self, order_no):
        return [(e["reference"], e["description"], e["price"]) for e in self.list("order/po-extra-line/", order=self.po(order_no)["pk"])]

    def params(self, order_no):
        names = {t["pk"]: t["name"] for t in self.rows["parameter/template/"]}
        pk = self.po(order_no)["pk"]
        return {names[p["template"]]: p["data"] for p in self.rows["parameter/"] if (p["model_type"], p["model_id"]) == (PO_MODEL, pk)}

    def po(self, order_no):
        return next((po for po in self.rows["order/po/"] if po["supplier_reference"] == order_no), None)

    def state_key(self, label):
        return next(s["key"] for s in self.rows["generic/status/custom/"] if s["label"] == label)


def line(order_no, status, c_code, received_at=None, category="贴片电阻", quantity=10, **extra):
    return OrderLine(order_no, status, "2026/11/27 11:11", c_code, "B", category, "N", "M", "0603", quantity, Decimal("0.1"), received_at, **extra)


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
    assert client.posted == [{"location": 1, "items": [{"line_item": 1, "quantity": "0.2", "location": 1, "batch_code": ""}]}]


def test_new_parts_get_a_manufacturer_part_and_a_package_parameter(inv):
    lines = [line("SO-A", "开始打包", "C1"), line("SO-A", "开始打包", "C2"),
             OrderLine("SO-A", "开始打包", "2026/11/27 11:11", "C3", "", "贴片电阻", "N", "M", "", 1, Decimal(1), None)]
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
    details = dict(shipped_at="2026/11/28 15:00", courier="顺丰微小件", tracking_no="SF0001", invoice_no="", bom_tag="运费已退")
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, **details)])
    assert (inv.po("SO-A")["start_date"], inv.po("SO-A")["description"]) == ("2026-11-27", "2026/11/27 11:11")
    assert inv.params("SO-A") == {"下单时间": "2026/11/27 11:11", "发货日期": "2026/11/28 15:00", "快递公司": "顺丰微小件",
                                  "快递单号": "SF0001", "签收日期": SIGNED, "bom标识": "运费已退"}
    assert inv.po("SO-A")["batches"] == {"SO-A"}


def test_parameters_follow_a_placed_order_but_a_completed_one_only_gains_missing_ones(inv):
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", bom_tag="旧")])
    sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, bom_tag="新")])
    assert inv.po("SO-A")["status"] == COMPLETE
    assert inv.params("SO-A")["bom标识"] == "新"
    inv.writes.clear()
    result = sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", SIGNED, bom_tag="更旧", invoice_no="2695")])
    assert result.parameters_written == 1
    assert (inv.params("SO-A")["bom标识"], inv.params("SO-A")["发票号"]) == ("新", "2695")


def test_freight_is_an_extra_line_written_before_the_order_is_issued(inv):
    result = sync_orders(inv, BASICS, [line("SO-A", "立创商城处理中", "C1", freight=Decimal(3)), line("SO-B", "开始打包", "C2")])
    assert result.freight_written == 1
    assert inv.extras("SO-A") == [("运费", "", "3")]
    assert inv.extras("SO-B") == []
    assert inv.writes.index(("POST", "order/po-extra-line/")) < inv.writes.index(("POST", f"order/po/{inv.po('SO-A')['pk']}/issue/"))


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
    lines = [line("SO-A", SHIPPED, "C1", SIGNED, tracking_no="JDVC0001", freight=Decimal(3)),
             line("SO-B", SHIPPED, "C2", tracking_no="JDVC0002", invoice_no="2695", freight=Decimal("1.5"))]
    sync_orders(inv, BASICS, lines)
    inv.writes.clear()
    result = sync_orders(inv, BASICS, lines)
    assert (result.parameters_written, result.freight_written) == (0, 0)
    assert inv.writes == []


def test_a_purchase_order_cancelled_in_inventree_gets_no_parameters(inv):
    sync_orders(inv, BASICS, [line("SO-A", "开始打包", "C1")])
    inv.po("SO-A")["status"] = CANCELLED_PO
    inv.writes.clear()
    assert sync_orders(inv, BASICS, [line("SO-A", SHIPPED, "C1", tracking_no="JDVC0001")]).parameters_written == 0
    assert inv.writes == []
