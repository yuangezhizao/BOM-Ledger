from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.lcsc_orders import CANCELLED, SHIPPED, OrderLine
from bom_ledger.setup_data import Basics, ensure_category

PENDING = 10
PLACED = 20
IN_TRANSIT = "已发货（未签收）"


@dataclass
class OrderSyncResult:
    parts_created: int = 0
    orders_created: int = 0
    orders_received: int = 0
    lines: int = 0
    states_updated: int = 0
    orders_cancelled: int = 0


def ensure_lcsc_parts(client: Client, basics: Basics, lines: list[OrderLine], result: OrderSyncResult) -> dict[str, int]:
    """返回 C 编号到 SupplierPart pk 的映射；新建时 Part 的 IPN 与 SupplierPart 的 SKU 都是 C 编号。

    已建的判断以 SupplierPart 的 SKU 为准：IPN 可以在 InvenTree 中修改，按 IPN 判断会重复建零件（spec Q6）。
    """
    parts = {p["IPN"]: p["pk"] for p in client.list("part/", IPN_regex=r"^C\d+$")}
    supplier_parts = {sp["SKU"]: sp["pk"] for sp in client.list("company/part/", supplier=basics.lcsc)}
    categories: dict[str, int] = {}
    for line in {line.c_code: line for line in lines}.values():
        if line.c_code in supplier_parts:
            continue
        if line.c_code not in parts:
            category = line.category[:100].strip() or "未分类"
            if category not in categories:
                categories[category] = ensure_category(client, category, basics.component_root)
            part = client.post("part/", {
                "name": (line.model or line.c_code)[:100],
                "IPN": line.c_code,
                "description": line.name[:250],
                "keywords": f"{line.brand} {line.package}"[:250],
                "category": categories[category],
                "component": True,
                "purchaseable": True,
            })
            parts[line.c_code] = part["pk"]
            result.parts_created += 1
        supplier_parts[line.c_code] = client.post("company/part/", {
            "part": parts[line.c_code],
            "supplier": basics.lcsc,
            "SKU": line.c_code,
            "link": f"https://so.szlcsc.com/global.html?k={line.c_code}",
            "description": f"{line.brand} {line.model} {line.package}"[:250],
            "pack_quantity": "1",
        })["pk"]
    return supplier_parts


def lcsc_state(line: OrderLine) -> str | None:
    """立创订单对应的采购单自定义状态；已签收时返回 None，此时收货。

    已发货的货还没到手，出现签收日期之前仍算在途（spec Q9）。
    """
    if line.status == SHIPPED:
        return None if line.received_at else IN_TRANSIT
    return line.status


def ensure_states(client: Client, labels: set[str]) -> dict[str, int]:
    """按立创订单状态命名的 PurchaseOrderStatus 自定义状态，逻辑状态都是已下单，因此计入在途数量。

    键从 1000 以上开始，避开内置状态。
    """
    states = {s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")}
    missing = sorted(labels - states.keys())
    if missing:
        model = client.get("contenttype/model/purchaseorder/")["pk"]
        key = max([1000, *states.values()])
        for label in missing:
            key += 1
            client.post("generic/status/custom/", {"reference_status": "PurchaseOrderStatus", "logical_key": PLACED, "key": key,
                                                   "name": f"LCSC_{key}", "label": label, "color": "info", "model": model})
            states[label] = key
    return states


def receive_outstanding(client: Client, po_pk: int, location: int) -> bool:
    items = []
    for li in client.list("order/po-line/", order=po_pk):
        outstanding = Decimal(str(li["quantity"])) - Decimal(str(li["received"]))
        if outstanding > 0:
            items.append({"line_item": li["pk"], "quantity": str(outstanding), "location": location})
    if items:
        client.post(f"order/po/{po_pk}/receive/", {"location": location, "items": items})
    return bool(items)


def sync_orders(client: Client, basics: Basics, lines: list[OrderLine]) -> OrderSyncResult:
    """幂等导入：每张立创订单对应一张采购单，supplier_reference 为订单编号。

    已签收的订单收货到待分拣区，其余订单以立创状态作为自定义状态。
    只处理已下单的采购单，旧导出因此不会重新打开已完成或已取消的采购单。
    立创已取消的订单：已下单的采购单随之取消，还没有采购单的不新建。
    待下单的采购单是上次导入中断留下的半成品，遇到时在任何写入之前停止导入。
    """
    existing = {po["supplier_reference"]: po for po in client.list("order/po/", supplier=basics.lcsc)}
    by_order: dict[str, list[OrderLine]] = defaultdict(list)
    for line in lines:
        by_order[line.order_no].append(line)
    for order_no in by_order:
        po = existing.get(order_no)
        if po is not None and po["status"] == PENDING:
            raise InvenTreeError(f"订单 {order_no} 的采购单（pk {po['pk']}）停在待下单状态，可能是上次导入中断；请在 InvenTree 里删除该采购单后重新导入")
    cancelled = [order_no for order_no, ls in by_order.items() if all(line.status == CANCELLED for line in ls)]
    active = {order_no: [line for line in ls if line.status != CANCELLED] for order_no, ls in by_order.items() if order_no not in cancelled}
    result = OrderSyncResult(lines=sum(len(ls) for ls in active.values()))
    new_lines = [line for order_no, ls in active.items() if order_no not in existing for line in ls]
    supplier_parts = ensure_lcsc_parts(client, basics, new_lines, result)
    updatable = [ls for order_no, ls in active.items() if order_no not in existing or existing[order_no]["status"] == PLACED]
    states = ensure_states(client, {s for s in (lcsc_state(ls[0]) for ls in updatable) if s})
    for order_no in cancelled:
        po = existing.get(order_no)
        if po is not None and po["status"] == PLACED:
            client.post(f"order/po/{po['pk']}/cancel/", {})
            result.orders_cancelled += 1
    for order_no, order_lines in active.items():
        state = lcsc_state(order_lines[0])
        po = existing.get(order_no)
        placed = po is None or po["status"] == PLACED
        if po is None:
            po = client.post("order/po/", {
                "supplier": basics.lcsc,
                "supplier_reference": order_no,
                "description": f"立创商城订单 {order_no}（下单 {order_lines[0].ordered_at}）",
                "order_currency": "CNY",
            })
            for line in order_lines:
                client.post("order/po-line/", {
                    "order": po["pk"],
                    "part": supplier_parts[line.c_code],
                    "quantity": str(line.quantity),
                    "purchase_price": str(line.unit_price),
                    "purchase_price_currency": "CNY",
                })
            client.post(f"order/po/{po['pk']}/issue/", {})
            result.orders_created += 1
        if not placed:
            continue
        if state is None:
            if receive_outstanding(client, po["pk"], basics.inbox):
                result.orders_received += 1
        elif po.get("status_custom_key") != states[state]:
            client.patch(f"order/po/{po['pk']}/", {"status_custom_key": states[state]})
            result.states_updated += 1
    return result
