"""按对应表把淘宝订单写成 InvenTree 的采购单（docs/superpowers/specs/2026-12-24-taobao-orders-design.md §3.3、§3.4）。"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.orders_sync import (
    COMPLETE,
    PACKAGE_PARAMETER,
    PART_MODEL,
    PENDING,
    PLACED,
    PO_MODEL,
    PRICE,
    add_lines,
    cancel_order,
    create_part,
    ensure_manufacturer_part,
    ensure_states,
    ensure_templates,
    missing_order_parameters,
    order_date,
    receive_outstanding,
    sync_freight,
    sync_lines,
    sync_order_parameters,
)
from bom_ledger.setup_data import Basics, ensure_supplier
from bom_ledger.taobao_map import SKIP, decided, part_details
from bom_ledger.taobao_orders import (
    CLOSED,
    IN_TRANSIT,
    REFUNDED,
    SUCCESS,
    TAOBAO,
    TMALL,
    TOP_UP,
    TaobaoLine,
    TaobaoOrder,
)

# 两个平台各是一个供应商，与立创商城并列；同一商品只属于一个平台
WEBSITES = {TAOBAO: "https://www.taobao.com", TMALL: "https://www.tmall.com"}
ORDER_FIELDS = {
    "下单时间": "ordered_at",
    "店铺": "shop",
    "淘宝账号": "account",
    "快递公司": "courier",
    "快递单号": "tracking_no",
}
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Product:
    """对应表中核对完、要入账的一行；c_code 等字段名与立创的 OrderLine 相同，以便共用建零件的函数。"""

    c_code: str
    model: str
    name: str
    brand: str
    package: str
    category: str
    pack: int
    location: str


@dataclass(frozen=True)
class BookedLine:
    line: TaobaoLine
    product: Product
    amount: Decimal
    """分摊到这一行的实付金额，精确到分。"""

    @property
    def quantity(self) -> int:
        return self.line.quantity * self.product.pack


@dataclass(frozen=True)
class BookedOrder:
    """核对完的订单中要入账的部分；freight 是实际付的运费。"""

    order: TaobaoOrder
    lines: tuple[BookedLine, ...]
    freight: Decimal
    account: str = ""
    tracking_no: str = ""

    @property
    def total(self) -> Decimal:
        return self.freight + sum(li.amount for li in self.lines)


@dataclass
class TaobaoSyncResult:
    lines: int = 0
    parts_created: int = 0
    orders_created: int = 0
    orders_received: int = 0
    states_updated: int = 0
    orders_cancelled: int = 0
    parameters_written: int = 0
    freight_written: int = 0
    orders_changed: int = 0
    """商品行有改动的在途采购单。"""
    parameters_skipped: dict[str, list[str]] = field(default_factory=dict)
    """已完成的采购单缺少、但已不能写入的参数：订单号到参数名。"""
    pending_orders: int = 0
    pending_products: set[tuple[str, str]] = field(default_factory=set)


def split_payment(order: TaobaoOrder) -> tuple[Decimal, list[Decimal]]:
    """把实付拆成运费与各行的金额，合计恒等于实付：运费不超过实付，余下的按「商品金额 × 数量」分，都为 0 时按数量分。

    每行四舍五入到分，差额并入金额最大的一行；它不够扣时（各行都进位、实付只有几分钱）再扣下一行，不出现负数。
    """
    freight = min(order.freight, order.paid)
    rest = order.paid - freight
    weights = [line.price * line.quantity for line in order.lines]
    if not any(weights):
        weights = [Decimal(line.quantity) for line in order.lines]
    amounts = [(rest * w / sum(weights)).quantize(CENT, ROUND_HALF_UP) for w in weights]
    difference = rest - sum(amounts)
    for i in sorted(range(len(weights)), key=lambda i: weights[i], reverse=True):
        change = max(difference, -amounts[i])
        amounts[i] += change
        difference -= change
    return freight, amounts


def products_of(rows: list[dict[str, str]]) -> dict[tuple[str, str], Product | None]:
    """对应表中核对完的行；跳过的为 None，没核对完的不在其中。"""
    details = part_details(rows)
    products: dict[tuple[str, str], Product | None] = {}
    for row in rows:
        if decided(row):
            part = details.get(row["编号"], {})
            products[row["商品 ID"], row["型号款式"]] = (
                None
                if row["处理"] == SKIP
                else Product(
                    c_code=row["编号"],
                    model=part["型号"],
                    name=part["描述"] or row["商品名称"],
                    brand=part["品牌"],
                    package=part["封装"],
                    category=part["分类"],
                    pack=int(row["每件个数"]),
                    location=row["库位"],
                )
            )
    return products


def undecided(order: TaobaoOrder, products: dict[tuple[str, str], Product | None]) -> set[tuple[str, str]]:
    return {line.key for line in order.lines if line.refund != REFUNDED and line.key not in products}


def book(order: TaobaoOrder, products: dict[tuple[str, str], Product | None], account: str = "") -> BookedOrder | None:
    """核对完的订单中要入账的行；一行都不入账时返回 None。跳过与退款的行也参与分摊，它们的金额不入账。"""
    freight, amounts = split_payment(order)
    lines = tuple(
        BookedLine(line, product, amount)
        for line, amount in zip(order.lines, amounts, strict=True)
        if line.refund != REFUNDED and (product := products[line.key]) is not None
    )
    return BookedOrder(order, lines, freight, account) if lines else None


def check_statuses(orders: list[TaobaoOrder]) -> None:
    unknown = {
        order.status: order.order_no for order in orders if order.status not in (SUCCESS, *CLOSED, TOP_UP, *IN_TRANSIT)
    }
    if unknown:
        raise ValueError(f"不认识的订单状态：{'、'.join(f'{status}（如订单 {no}）' for status, no in unknown.items())}")


def sku_of(line: TaobaoLine) -> str:
    return (f"{line.item_id}/{line.style}" if line.style else line.item_id)[:100]


def sync_taobao(
    client: Client, basics: Basics, orders: list[TaobaoOrder], rows: list[dict[str, str]], account: str
) -> TaobaoSyncResult:
    """幂等导入一个账号的订单。没核对完的订单整单不导入：采购单收货后不能再改。

    在途的采购单先改成与本次导出一致再收货：部分退款的行删去，全部退款的取消。
    """
    check_statuses(orders)
    products = products_of(rows)
    result = TaobaoSyncResult()
    suppliers = {
        platform: ensure_supplier(client, platform, WEBSITES[platform])
        for platform in sorted({order.platform for order in orders})
    }
    existing = {
        po["supplier_reference"]: po
        for supplier in suppliers.values()
        for po in client.list("order/po/", supplier=supplier)
    }
    _check_unfinished(existing, orders)
    booked: list[BookedOrder] = []
    void = {order.order_no for order in orders if order.status in CLOSED}
    for order in orders:
        if order.status in (*CLOSED, TOP_UP):
            continue
        if missing := undecided(order, products):
            result.pending_orders += 1
            result.pending_products |= missing
        elif entry := book(order, products, account):
            booked.append(entry)
        else:
            void.add(order.order_no)
    result.lines = sum(len(entry.lines) for entry in booked)
    drawers = _drawers(client, booked)
    states = ensure_states(
        client,
        {e.order.status for e in booked if e.order.status in IN_TRANSIT and _placed(existing.get(e.order.order_no))},
    )
    supplier_parts = _supplier_parts(
        client, basics, suppliers, [e for e in booked if _placed(existing.get(e.order.order_no))], result
    )
    by_sku = {
        sku_of(li.line): drawers[li.product.location] for entry in booked for li in entry.lines if li.product.location
    }
    locations = {
        sp["pk"]: by_sku[sp["SKU"]]
        for supplier in suppliers.values()
        if by_sku
        for sp in client.list("company/part/", supplier=supplier)
        if sp["SKU"] in by_sku
    }
    templates = ensure_templates(client, PO_MODEL, list(ORDER_FIELDS)) if booked else {}
    parameters = (
        {(p["model_id"], p["template"]): p for p in client.list("parameter/", model_type=PO_MODEL)} if booked else {}
    )
    for order in orders:
        po = existing.get(order.order_no)
        if order.order_no in void and po is not None and po["status"] == PLACED:
            cancel_order(client, po["pk"], order.order_no)
            result.orders_cancelled += 1
    for entry in booked:
        order = entry.order
        po = existing.get(order.order_no)
        placed = _placed(po)
        if po is None:
            po = _create_order(client, suppliers[order.platform], supplier_parts, entry, result)
        elif placed:
            result.orders_changed += sync_lines(
                client, po["pk"], order.order_no, _po_lines(po["pk"], supplier_parts, entry)
            )
            result.freight_written += sync_freight(client, po["pk"], entry)
        fields = _OrderFields(order.ordered_at, order.shop, account, order.courier, order.tracking_no)
        if not placed:
            if po["status"] == COMPLETE and (
                missing := missing_order_parameters(templates, parameters, po["pk"], fields, ORDER_FIELDS)
            ):
                result.parameters_skipped[order.order_no] = missing
            continue
        result.parameters_written += sync_order_parameters(
            client, templates, parameters, po["pk"], fields, ORDER_FIELDS
        )
        if order.status == SUCCESS:
            wanted = _po_lines(po["pk"], supplier_parts, entry)
            if receive_outstanding(
                client, po["pk"], basics.inbox, batch=order.order_no, locations=locations, wanted=wanted
            ):
                result.orders_received += 1
        elif po.get("status_custom_key") != states[order.status]:
            client.patch(f"order/po/{po['pk']}/", {"status_custom_key": states[order.status]})
            result.states_updated += 1
    return result


@dataclass(frozen=True)
class _OrderFields:
    ordered_at: str
    shop: str
    account: str
    courier: str
    tracking_no: str


def _placed(po: dict | None) -> bool:
    return po is None or po["status"] == PLACED


def _check_unfinished(existing: dict[str, dict], orders: list[TaobaoOrder]) -> None:
    for order in orders:
        po = existing.get(order.order_no)
        if po is not None and po["status"] == PENDING:
            raise InvenTreeError(
                f"订单 {order.order_no} 的采购单（pk {po['pk']}）停在待下单状态，可能是上次导入中断；请在 InvenTree 里删除该采购单后重新导入"
            )


def _drawers(client: Client, booked: list[BookedOrder]) -> dict[str, int]:
    """对应表中填了的库位名到 pk；库位不存在或重名时在写入之前报错。"""
    names = sorted({li.product.location for entry in booked for li in entry.lines if li.product.location})
    found: dict[str, list[int]] = {}
    for loc in client.list("stock/location/") if names else []:
        found.setdefault(loc["name"], []).append(loc["pk"])
    for name in names:
        if len(found.get(name, [])) != 1:
            raise ValueError(f"对应表中的库位「{name}」在 InvenTree 中{'有多个' if name in found else '不存在'}")
    return {name: found[name][0] for name in names}


def _parts(client: Client, basics: Basics) -> dict[str, int]:
    """编号到零件。立创的料以供应商零件的 SKU 为准：IPN 可以在 InvenTree 中修改（PR1 spec Q6）。"""
    return {p["IPN"]: p["pk"] for p in client.list("part/", IPN_regex=r"^(C\d+|TB-\d+(-(SKU|SUB)-\d+)?)$")} | {
        sp["SKU"]: sp["part"] for sp in client.list("company/part/", supplier=basics.lcsc)
    }


def _supplier_parts(
    client: Client, basics: Basics, suppliers: dict[str, int], placed: list[BookedOrder], result: TaobaoSyncResult
) -> dict[tuple[str, str], int]:
    """(编号, SKU) 到供应商零件，缺的新建；同一商品在对应表中改过编号时，两个编号各有一个供应商零件。

    备注写店铺：供应商只到平台，打开零件时靠它看出在哪些店买过。
    """
    lines = {
        (li.product.c_code, sku_of(li.line)): (li, suppliers[entry.order.platform], entry.order.shop)
        for entry in sorted(placed, key=lambda e: e.order.ordered_at)
        for li in entry.lines
    }
    if not lines:
        return {}
    parts = _parts(client, basics)
    known = {
        (sp["part"], sp["SKU"]): sp["pk"]
        for supplier in suppliers.values()
        for sp in client.list("company/part/", supplier=supplier)
    }
    manufacturers = {c["name"]: c["pk"] for c in client.list("company/", is_manufacturer=True)}
    package_template = ensure_templates(client, PART_MODEL, [PACKAGE_PARAMETER])[PACKAGE_PARAMETER]
    categories: dict[str, int] = {}
    supplier_parts = {}
    for (code, sku), (li, supplier, shop) in lines.items():
        manufacturer_part = None
        if code not in parts:
            parts[code] = create_part(client, basics, categories, package_template, li.product)
            result.parts_created += 1
            manufacturer_part = ensure_manufacturer_part(client, manufacturers, parts[code], li.product, created=True)
        elif (parts[code], sku) not in known:
            # 已有的零件不改；只有一个制造商零件时关联到它
            found = client.list("company/part/manufacturer/", part=parts[code])
            manufacturer_part = found[0]["pk"] if len(found) == 1 else None
        if (parts[code], sku) not in known:
            known[parts[code], sku] = client.post(
                "company/part/",
                {
                    "part": parts[code],
                    "supplier": supplier,
                    "SKU": sku,
                    "link": li.line.link,
                    "description": li.line.title[:250],
                    "note": shop[:100],
                    "pack_quantity": "1",
                    "manufacturer_part": manufacturer_part,
                },
            )["pk"]
        supplier_parts[code, sku] = known[parts[code], sku]
    return supplier_parts


def _po_lines(po_pk: int, supplier_parts: dict[tuple[str, str], int], entry: BookedOrder) -> list[dict]:
    return [
        {
            "order": po_pk,
            "part": supplier_parts[li.product.c_code, sku_of(li.line)],
            "quantity": str(li.quantity),
            "purchase_price": str((li.amount / li.quantity).quantize(PRICE, ROUND_HALF_UP)),
            "purchase_price_currency": "CNY",
        }
        for li in entry.lines
    ]


def _create_order(
    client: Client,
    supplier: int,
    supplier_parts: dict[tuple[str, str], int],
    entry: BookedOrder,
    result: TaobaoSyncResult,
) -> dict:
    order = entry.order
    po = client.post(
        "order/po/",
        {
            "supplier": supplier,
            "supplier_reference": order.order_no,
            "description": order.ordered_at,
            "order_currency": "CNY",
            "start_date": order_date(order.ordered_at),
            "link": order.link,
        },
    )
    add_lines(client, _po_lines(po["pk"], supplier_parts, entry))
    result.freight_written += sync_freight(client, po["pk"], entry, new=True)
    client.post(f"order/po/{po['pk']}/issue/", {})
    result.orders_created += 1
    return po
