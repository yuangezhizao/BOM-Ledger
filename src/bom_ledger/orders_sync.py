import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Protocol

from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.lcsc_orders import CANCELLED, SHIPPED, OrderLine
from bom_ledger.setup_data import Basics, ensure_category

PENDING = 10
PLACED = 20
COMPLETE = 30
IN_TRANSIT = "已发货（未签收）"
AWAITING_INVOICE = "已签收（待开票）"
PART_MODEL, PO_MODEL = "part.part", "order.purchaseorder"
PACKAGE_PARAMETER = "封装"
# 采购单参数的模板名与 OrderLine 字段；空值不写（spec 2026-12-21 Q3）。
ORDER_PARAMETERS = {
    "下单时间": "ordered_at",
    "发货日期": "shipped_at",
    "快递公司": "courier",
    "快递单号": "tracking_no",
    "签收日期": "received_at",
    "发票号": "invoice_no",
    "开票时间": "invoiced_at",
    "bom标识": "bom_tag",
}
FREIGHT_REFERENCE = "运费"
# InvenTree 的单价存 6 位小数，恰好一半时取偶数；写入前按同样的规则舍入，读回来才与导出一致
PRICE = Decimal("0.000001")


class Freight(Protocol):
    freight: Decimal
    tracking_no: str


class PartInfo(Protocol):
    """新建零件要用的字段；立创的 OrderLine 与淘宝对应表的 Product 都有。"""

    c_code: str
    model: str
    name: str
    brand: str
    package: str
    category: str


@dataclass
class OrderSyncResult:
    parts_created: int = 0
    orders_created: int = 0
    orders_received: int = 0
    lines: int = 0
    states_updated: int = 0
    orders_cancelled: int = 0
    parameters_written: int = 0
    freight_written: int = 0
    orders_changed: int = 0
    """商品行有改动的在途采购单。"""
    awaiting_invoice: list[str] = field(default_factory=list)
    """已签收但还没有发票号、这次没有收货的订单编号。"""
    parameters_skipped: dict[str, list[str]] = field(default_factory=dict)
    """已完成的采购单缺少、但已不能写入的参数：订单编号到参数名。"""


def ensure_lcsc_parts(
    client: Client, basics: Basics, lines: list[OrderLine], result: OrderSyncResult
) -> dict[str, int]:
    """返回 C 编号到 SupplierPart pk 的映射；新建时 Part 的 IPN 与 SupplierPart 的 SKU 都是 C 编号。

    已建的判断以 SupplierPart 的 SKU 为准：IPN 可以在 InvenTree 中修改，按 IPN 判断会重复建零件（PR1 spec Q6）。
    """
    parts = {p["IPN"]: p["pk"] for p in client.list("part/", IPN_regex=r"^C\d+$")}
    supplier_parts = {sp["SKU"]: sp["pk"] for sp in client.list("company/part/", supplier=basics.lcsc)}
    categories: dict[str, int] = {}
    new = [line for line in {line.c_code: line for line in lines}.values() if line.c_code not in supplier_parts]
    if not new:
        return supplier_parts
    manufacturers = {c["name"]: c["pk"] for c in client.list("company/", is_manufacturer=True)}
    package_template = ensure_templates(client, PART_MODEL, [PACKAGE_PARAMETER])[PACKAGE_PARAMETER]
    for line in new:
        created = line.c_code not in parts
        if created:
            parts[line.c_code] = create_part(client, basics, categories, package_template, line)
            result.parts_created += 1
        supplier_parts[line.c_code] = client.post(
            "company/part/",
            {
                "part": parts[line.c_code],
                "supplier": basics.lcsc,
                "SKU": line.c_code,
                "link": f"https://so.szlcsc.com/global.html?k={line.c_code}",
                "pack_quantity": "1",
                "manufacturer_part": ensure_manufacturer_part(client, manufacturers, parts[line.c_code], line, created),
            },
        )["pk"]
    return supplier_parts


def create_part(
    client: Client, basics: Basics, categories: dict[str, int], package_template: int, line: PartInfo
) -> int:
    """按编号、型号、名称、品牌、封装与分类新建零件，返回 pk；categories 是分类名到 pk 的缓存。"""
    category = line.category[:100].strip() or "未分类"
    if category not in categories:
        categories[category] = ensure_category(client, category, basics.component_root)
    part = client.post(
        "part/",
        {
            "name": (line.model or line.c_code)[:100],
            "IPN": line.c_code,
            "description": line.name[:250],
            "keywords": f"{line.brand} {line.package}"[:250],
            "category": categories[category],
            "component": True,
            "purchaseable": True,
        },
    )["pk"]
    if line.package:
        client.post(
            "parameter/",
            {"template": package_template, "model_type": PART_MODEL, "model_id": part, "data": line.package[:500]},
        )
    return part


def ensure_manufacturer_part(
    client: Client, manufacturers: dict[str, int], part: int, line: PartInfo, created: bool
) -> int | None:
    """品牌为制造商、商品型号为 MPN 的制造商零件（spec 2026-12-21 Q2）；品牌或型号为空时不建。

    制造商按名称照导出原文查找，同一品牌的不同写法不归一。新建的零件不必查找已有的制造商零件。
    """
    brand, mpn = line.brand[:100].strip(), line.model[:100].strip()
    if not brand or not mpn:
        return None
    if brand not in manufacturers:
        manufacturers[brand] = client.post(
            "company/", {"name": brand, "is_manufacturer": True, "is_supplier": False, "currency": "CNY"}
        )["pk"]
    if not created:
        for mp in client.list("company/part/manufacturer/", part=part):
            if mp["manufacturer"] == manufacturers[brand] and mp["MPN"] == mpn:
                return mp["pk"]
    return client.post("company/part/manufacturer/", {"part": part, "manufacturer": manufacturers[brand], "MPN": mpn})[
        "pk"
    ]


def ensure_templates(client: Client, model_type: str, names: list[str]) -> dict[str, int]:
    templates = {t["name"]: t["pk"] for t in client.list("parameter/template/", model_type=model_type)}
    for name in names:
        if name not in templates:
            templates[name] = client.post("parameter/template/", {"name": name, "model_type": model_type})["pk"]
    return templates


def order_date(text: str) -> str | None:
    """导出中的「2026/09/04 23:39」取日期部分，写成 InvenTree 的 2026-09-04；认不出时返回 None。"""
    match = re.match(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", text)
    return f"{match[1]}-{int(match[2]):02d}-{int(match[3]):02d}" if match else None


def freight_description(line: Freight) -> str:
    """运费附加行的描述只写快递单号，同一包裹的订单单号相同；发货前还没有单号，为空（spec 2026-12-21 Q4、§3.2.2）。"""
    return f"快递单号 {line.tracking_no}" if line.tracking_no else ""


def sync_freight(client: Client, po_pk: int, line: Freight, new: bool = False) -> bool:
    """让采购单的「运费」附加行与导出一致：有运费时一行，没有时删去（合并发货后运费会被退回，spec 2026-12-21 §2.6）。

    只对待下单与已下单的采购单调用；收货后采购单被锁定，不能再改（spec 2026-12-21 §2.8.1）。返回是否写入。
    """
    extras = (
        []
        if new
        else [e for e in client.list("order/po-extra-line/", order=po_pk) if e.get("reference") == FREIGHT_REFERENCE]
    )
    if not line.freight:
        for extra in extras:
            client.delete(f"order/po-extra-line/{extra['pk']}/")
        return bool(extras)
    data = {
        "reference": FREIGHT_REFERENCE,
        "description": freight_description(line),
        "quantity": "1",
        "price": str(line.freight),
        "price_currency": "CNY",
    }
    if not extras:
        client.post("order/po-extra-line/", {"order": po_pk, **data})
        return True
    extra = extras[0]
    if (extra.get("description"), Decimal(str(extra["price"])), Decimal(str(extra["quantity"]))) == (
        data["description"],
        line.freight,
        1,
    ):
        return False
    client.patch(f"order/po-extra-line/{extra['pk']}/", data)
    return True


def add_lines(client: Client, lines: list[dict]) -> None:
    """逐行新建采购单的商品行。InvenTree 默认把同一零件的行并进已有的一行，单价沿用旧行的，所以要关掉合并（spec 2026-12-25 §2.4）。"""
    for line in lines:
        client.post("order/po-line/", {**line, "merge_items": False})


def _line_key(row: dict) -> tuple:
    return (
        row["part"],
        Decimal(str(row["quantity"])),
        Decimal(str(row["purchase_price"] or 0)),
        row["purchase_price_currency"],
    )


def _check_received(rows: list[dict], po_pk: int, order_no: str) -> None:
    """手工多收时报错：多收的可能属于内容相同的另一行，照常收货会多入库。"""
    if any(Decimal(str(row["received"])) > Decimal(str(row["quantity"])) for row in rows):
        raise InvenTreeError(
            f"订单 {order_no} 的采购单（pk {po_pk}）中有商品的已收数量超过订购数量；请在 InvenTree 中核对后手工处理"
        )


def sync_lines(client: Client, po_pk: int, order_no: str, wanted: list[dict]) -> bool:
    """让在途采购单的商品行与 wanted（新建商品行的数据）一致，返回是否写入；收货前调用，在途时退款或缺货的料因此不会入库。

    先补后删：中断时采购单仍是已下单，重新导入会接着改完；反过来可能删成空单。
    手工收过货的行不能删，内容相同的几行中先保留它们。
    """
    missing, extra = list(wanted), []
    rows = sorted(client.list("order/po-line/", order=po_pk), key=lambda row: not row["received"])
    _check_received(rows, po_pk, order_no)
    for row in rows:
        same = next((line for line in missing if _line_key(line) == _line_key(row)), None)
        if same is None:
            extra.append(row)
        else:
            missing.remove(same)
    if any(Decimal(str(row["received"])) for row in extra):
        raise InvenTreeError(
            f"订单 {order_no} 的采购单（pk {po_pk}）已收过货，其中的商品与本次导出不同；请在 InvenTree 中核对后手工处理"
        )
    add_lines(client, missing)
    for row in extra:
        client.delete(f"order/po-line/{row['pk']}/")
    return bool(missing or extra)


def cancel_order(client: Client, po_pk: int, order_no: str) -> None:
    """取消在途的采购单；手工收过货时报错，InvenTree 取消时不会撤回已收的库存。"""
    if any(row["received"] for row in client.list("order/po-line/", order=po_pk)):
        raise InvenTreeError(
            f"订单 {order_no} 的采购单（pk {po_pk}）已收过货，不能自动取消；请在 InvenTree 中核对库存后手工处理"
        )
    client.post(f"order/po/{po_pk}/cancel/", {})


def sync_order_parameters(
    client: Client,
    templates: dict[str, int],
    existing: dict[tuple[int, int], dict],
    po_pk: int,
    line,
    fields: dict[str, str] = ORDER_PARAMETERS,
) -> int:
    """按 fields（模板名到 line 的字段）让已下单的采购单的参数与导出一致，空值不写；返回写入数。"""
    written = 0
    for name, value in _order_parameters(line, fields).items():
        current = existing.get((po_pk, templates[name]))
        if current is None:
            client.post(
                "parameter/", {"template": templates[name], "model_type": PO_MODEL, "model_id": po_pk, "data": value}
            )
        elif current["data"] != value:
            client.patch(f"parameter/{current['pk']}/", {"data": value})
        else:
            continue
        written += 1
    return written


def missing_order_parameters(
    templates: dict[str, int],
    existing: dict[tuple[int, int], dict],
    po_pk: int,
    line,
    fields: dict[str, str] = ORDER_PARAMETERS,
) -> list[str]:
    """导出中有、采购单上没有的参数名。已完成的采购单不能再写参数，只能列出来（spec 2026-12-29 §2.2）；值不同的不算，旧导出的值可能更旧。"""
    return [name for name in _order_parameters(line, fields) if (po_pk, templates[name]) not in existing]


def _order_parameters(line, fields: dict[str, str]) -> dict[str, str]:
    values = {name: (getattr(line, attribute) or "")[:500] for name, attribute in fields.items()}
    return {name: value for name, value in values.items() if value}


def lcsc_state(line: OrderLine) -> str | None:
    """立创订单对应的采购单自定义状态；已签收且有发票号时返回 None，此时收货。

    已发货的货还没到手，出现签收日期之前仍算在途（PR1 spec Q9）。
    收货后采购单随即完成，InvenTree 1.8.0 起不能再写参数，所以等有了发票号再收货（spec 2026-12-29 §3.2）。
    """
    if line.status != SHIPPED:
        return line.status
    if not line.received_at:
        return IN_TRANSIT
    return None if line.invoice_no else AWAITING_INVOICE


def _order_line(lines: list[OrderLine]) -> OrderLine:
    """代表整张订单的一行：取第一行，发票号与开票时间取自第一个有发票号的行，与 read_order_files 比较进度时一致。"""
    invoiced = next((line for line in lines if line.invoice_no), lines[0])
    return replace(lines[0], invoice_no=invoiced.invoice_no, invoiced_at=invoiced.invoiced_at)


def ensure_states(client: Client, labels: set[str]) -> dict[str, int]:
    """按立创订单状态命名的 PurchaseOrderStatus 自定义状态，逻辑状态都是已下单，因此计入在途数量。

    键从 1000 以上开始，避开内置状态。
    """
    states = {
        s["label"]: s["key"] for s in client.list("generic/status/custom/", reference_status="PurchaseOrderStatus")
    }
    missing = sorted(labels - states.keys())
    if missing:
        model = client.get("contenttype/model/purchaseorder/")["pk"]
        key = max([1000, *states.values()])
        for label in missing:
            key += 1
            client.post(
                "generic/status/custom/",
                {
                    "reference_status": "PurchaseOrderStatus",
                    "logical_key": PLACED,
                    "key": key,
                    "name": f"LCSC_{key}",
                    "label": label,
                    "color": "info",
                    "model": model,
                },
            )
            states[label] = key
    return states


def receive_outstanding(
    client: Client,
    po_pk: int,
    location: int,
    batch: str = "",
    locations: dict[int, int] | None = None,
    wanted: list[dict] | None = None,
) -> bool:
    """收齐采购单的未收数量并完成它，返回是否收了货；batch 为库存项的批号，立创与淘宝都用订单编号（spec 2026-12-21 Q3）。

    locations 按供应商零件指定收货的库位，没有列出的收到 location。
    给出 wanted 时，采购单的商品行与它不同就报错、不收货：另一个导入可能正在更新同一张采购单，收货后不能再改。
    """
    rows = client.list("order/po-line/", order=po_pk)
    if wanted is not None and Counter(map(_line_key, rows)) != Counter(map(_line_key, wanted)):
        raise InvenTreeError(
            f"订单 {batch} 的采购单（pk {po_pk}）的商品行与本次导出不同，可能有另一个导入正在运行，没有收货；等它结束后重新导入"
        )
    _check_received(rows, po_pk, batch)
    items = []
    for li in rows:
        outstanding = Decimal(str(li["quantity"])) - Decimal(str(li["received"]))
        if outstanding > 0:
            items.append(
                {
                    "line_item": li["pk"],
                    "quantity": str(outstanding),
                    "location": (locations or {}).get(li.get("part"), location),
                    "batch_code": batch,
                }
            )
    if items:
        client.post(f"order/po/{po_pk}/receive/", {"location": location, "items": items})
    else:
        # 剩下的商品都已手工收过：InvenTree 只在收货时自动完成采购单
        client.post(f"order/po/{po_pk}/complete/", {})
    return bool(items)


def sync_orders(client: Client, basics: Basics, lines: list[OrderLine]) -> OrderSyncResult:
    """幂等导入：每张立创订单对应一张采购单，supplier_reference 为订单编号。

    已签收且有发票号的订单收货到待分拣区，其余订单以立创状态作为自定义状态。
    只处理已下单的采购单，旧导出因此不会重新打开已完成或已取消的采购单。
    立创已取消的订单：已下单的采购单随之取消，还没有采购单的不新建。
    待下单的采购单是上次导入中断留下的半成品，遇到时在任何写入之前停止导入。
    已下单的采购单先改成与导出一致再收货：在途时部分退款或缺货的，数量与商品行随之改变（spec 2026-12-25 §3.2）。
    运费附加行在下单前写入，已下单时随导出同步；订单级信息在收货前写成采购单参数；已完成的采购单不能再写，缺的列在结果中（spec 2026-12-29 §3.2）。
    """
    existing = {po["supplier_reference"]: po for po in client.list("order/po/", supplier=basics.lcsc)}
    by_order: dict[str, list[OrderLine]] = defaultdict(list)
    for line in lines:
        by_order[line.order_no].append(line)
    for order_no in by_order:
        po = existing.get(order_no)
        if po is not None and po["status"] == PENDING:
            raise InvenTreeError(
                f"订单 {order_no} 的采购单（pk {po['pk']}）停在待下单状态，可能是上次导入中断；请在 InvenTree 里删除该采购单后重新导入"
            )
    cancelled = [order_no for order_no, ls in by_order.items() if all(line.status == CANCELLED for line in ls)]
    active = {
        order_no: [line for line in ls if line.status != CANCELLED]
        for order_no, ls in by_order.items()
        if order_no not in cancelled
    }
    result = OrderSyncResult(lines=sum(len(ls) for ls in active.values()))
    templates = ensure_templates(client, PO_MODEL, list(ORDER_PARAMETERS)) if active else {}
    parameters = (
        {(p["model_id"], p["template"]): p for p in client.list("parameter/", model_type=PO_MODEL)} if active else {}
    )
    # 采购单上已有签收日期、这份导出却还没有：单独导入了以前的对账单。数量可能是退款前的，改回去后手工收货会多入库，
    # 所以不动这张订单。不看状态：它可能没写成，也能在网页中改（spec 2026-12-29 §3.2）
    outdated = {
        order_no
        for order_no, ls in active.items()
        if not _order_line(ls).received_at
        and order_no in existing
        and existing[order_no]["status"] == PLACED
        and (existing[order_no]["pk"], templates["签收日期"]) in parameters
    }
    updatable = [
        ls
        for order_no, ls in active.items()
        if order_no not in outdated and (order_no not in existing or existing[order_no]["status"] == PLACED)
    ]
    supplier_parts = ensure_lcsc_parts(client, basics, [line for ls in updatable for line in ls], result)
    states = ensure_states(client, {s for s in (lcsc_state(_order_line(ls)) for ls in updatable) if s})
    for order_no in cancelled:
        po = existing.get(order_no)
        if po is not None and po["status"] == PLACED:
            cancel_order(client, po["pk"], order_no)
            result.orders_cancelled += 1
    for order_no, order_lines in active.items():
        head = _order_line(order_lines)
        state = lcsc_state(head)
        po = existing.get(order_no)
        placed = po is None or po["status"] == PLACED
        if order_no in outdated:
            _check_received(client.list("order/po-line/", order=po["pk"]), po["pk"], order_no)
            result.awaiting_invoice.append(order_no)
            continue
        if po is None:
            po = client.post(
                "order/po/",
                {
                    "supplier": basics.lcsc,
                    "supplier_reference": order_no,
                    # 供应商与订单编号已在 supplier、supplier_reference，描述只写列表中看不到的下单时间（spec 2026-12-21 Q11）。
                    "description": order_lines[0].ordered_at[:250],
                    "order_currency": "CNY",
                    "start_date": order_date(order_lines[0].ordered_at),
                },
            )
            add_lines(client, _po_lines(po["pk"], supplier_parts, order_lines))
            result.freight_written += sync_freight(client, po["pk"], order_lines[0], new=True)
            client.post(f"order/po/{po['pk']}/issue/", {})
            result.orders_created += 1
        elif placed:
            result.orders_changed += sync_lines(
                client, po["pk"], order_no, _po_lines(po["pk"], supplier_parts, order_lines)
            )
            result.freight_written += sync_freight(client, po["pk"], order_lines[0])
        if not placed:
            if po["status"] == COMPLETE and (
                missing := missing_order_parameters(templates, parameters, po["pk"], head)
            ):
                result.parameters_skipped[order_no] = missing
            continue
        result.parameters_written += sync_order_parameters(client, templates, parameters, po["pk"], head)
        if state is None:
            wanted = _po_lines(po["pk"], supplier_parts, order_lines)
            if receive_outstanding(client, po["pk"], basics.inbox, batch=order_no, wanted=wanted):
                result.orders_received += 1
        elif po.get("status_custom_key") != states[state]:
            client.patch(f"order/po/{po['pk']}/", {"status_custom_key": states[state]})
            result.states_updated += 1
        if state == AWAITING_INVOICE:
            result.awaiting_invoice.append(order_no)
    return result


def _po_lines(po_pk: int, supplier_parts: dict[str, int], lines: list[OrderLine]) -> list[dict]:
    return [
        {
            "order": po_pk,
            "part": supplier_parts[line.c_code],
            "quantity": str(line.quantity),
            "purchase_price": str(line.unit_price.quantize(PRICE, ROUND_HALF_EVEN)),
            "purchase_price_currency": "CNY",
        }
        for line in lines
    ]
