from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from bom_ledger.sheets import blank, read_rows

SHIPPED = "已发货"
CANCELLED = "已取消"
FREIGHT_NAME = "价外费用（配送费）"
_COLUMNS = {
    "order_no": "订单编号",
    "status": "订单状态",
    "ordered_at": "下单时间",
    "c_code": "商品编号",
    "brand": "品牌",
    "category": "商品类型",
    "name": "商品名称",
    "model": "商品型号",
    "package": "封装格式",
    "quantity": "订购数量",
    "unit_price": "单价（人民币含税）",
    "received_at": "签收日期",
    "unit": "商品单位",
    "subtotal": "小计金额（人民币含税）",
    "shipped_at": "发货日期",
    "courier": "快递公司",
    "tracking_no": "快递单号",
    "invoice_no": "发票号",
    "invoiced_at": "开票时间",
    "bom_tag": "bom标识",
}
# 费用行的金额：2026-12 起的导出写在「实付金额」，没有这一列的旧导出取「小计金额」（spec 2026-12-21 §2.2）。
_PAID = "实付金额"


@dataclass(frozen=True)
class OrderLine:
    order_no: str
    status: str
    ordered_at: str
    c_code: str
    brand: str
    category: str
    name: str
    model: str
    package: str
    quantity: int
    unit_price: Decimal
    received_at: str | None
    unit: str = ""
    subtotal: str = ""
    shipped_at: str = ""
    courier: str = ""
    tracking_no: str = ""
    invoice_no: str = ""
    invoiced_at: str = ""
    bom_tag: str = ""
    freight: Decimal = Decimal(0)
    """所属订单在同一份导出中的运费（费用行之和）；同一订单的各行相同。"""


def _number(value) -> Decimal | None:
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def read_order_file(path: Path) -> list[OrderLine]:
    """解析一份立创「物料明细对账单」导出：表头行含订单编号；丢弃合计行，已取消的订单保留给导入时取消采购单；明细行缺订单编号或订单状态、订购数量不是正整数或单价不是非负数时报错，同一订单只有一部分商品签收时也报错。

    费用行没有订单编号与商品编号，紧跟在所属订单的商品行之后，按位置归属，金额记入该订单各行的 freight（spec 2026-12-21 §2.2、§3.3）。
    """
    rows = read_rows(path)
    header_index = next(
        (i for i, row in enumerate(rows[:10]) if "订单编号" in [str(c).strip() for c in row if c is not None]), None
    )
    if header_index is None:
        raise ValueError(f"{path}：前 10 行中没有含「订单编号」的表头行")
    header = [str(c).strip() if c is not None else "" for c in rows[header_index]]
    missing = [title for title in _COLUMNS.values() if title not in header]
    if missing:
        raise ValueError(f"{path}：表头行缺少列 {'、'.join(missing)}")
    col = {key: header.index(title) for key, title in _COLUMNS.items()}
    paid_col = header.index(_PAID) if _PAID in header else None
    lines: list[OrderLine] = []
    freight: Counter[str] = Counter()
    for row in rows[header_index + 1 :]:
        cell = {key: row[i] if i < len(row) else None for key, i in col.items()}
        if blank(cell["c_code"]):
            if not blank(cell["name"]):
                order_no, amount = _fee(path, row, cell, paid_col, lines)
                freight[order_no] += amount
            continue
        text = {key: _text(value) for key, value in cell.items()}
        missing = [_COLUMNS[key] for key in ("order_no", "status") if not text[key]]
        if missing:
            raise ValueError(f"{path}：商品编号 {text['c_code']} 的行缺少{'、'.join(missing)}")
        quantity, unit_price = _number(cell["quantity"]), _number(cell["unit_price"])
        if quantity is None or unit_price is None or quantity <= 0 or quantity != int(quantity) or unit_price < 0:
            raise ValueError(f"{path}：商品编号 {text['c_code']} 的订购数量不是正整数或单价不是非负数")
        lines.append(
            OrderLine(
                order_no=text["order_no"],
                status=text["status"],
                ordered_at=text["ordered_at"],
                c_code=text["c_code"],
                brand=text["brand"],
                category=text["category"],
                name=text["name"],
                model=text["model"],
                package=text["package"],
                quantity=int(quantity),
                unit_price=unit_price,
                received_at=text["received_at"] or None,
                unit=text["unit"],
                subtotal=text["subtotal"],
                shipped_at=text["shipped_at"],
                courier=text["courier"],
                tracking_no=text["tracking_no"],
                invoice_no=text["invoice_no"],
                invoiced_at=text["invoiced_at"],
                bom_tag=text["bom_tag"],
            )
        )
    _check_signing(path, lines)
    return [replace(line, freight=freight.get(line.order_no, Decimal(0))) for line in lines]


def _check_signing(path: Path, lines: list[OrderLine]) -> None:
    """同一订单的商品一起签收；导入按整张订单收货，只签收了一部分时报错，不猜哪些到了（spec 2026-12-25 Q10）。"""
    signed: dict[str, bool] = {}
    for line in lines:
        if line.status != CANCELLED and signed.setdefault(line.order_no, line.received_at is not None) != (
            line.received_at is not None
        ):
            raise ValueError(f"{path}：订单 {line.order_no} 的商品有的有签收日期、有的没有，立创的导出可能改版了")


def _fee(path: Path, row: list, cell: dict, paid_col: int | None, lines: list[OrderLine]) -> tuple[str, Decimal]:
    name = _text(cell["name"])
    if name != FREIGHT_NAME:
        raise ValueError(f"{path}：没有商品编号的行「{name}」不是已知的费用行（{FREIGHT_NAME}）")
    if not lines:
        raise ValueError(f"{path}：{FREIGHT_NAME}行出现在第一个商品行之前，无法归属到订单")
    paid = row[paid_col] if paid_col is not None and paid_col < len(row) else None
    amount = _number(cell["subtotal"] if blank(paid) else paid)
    if amount is None or amount < 0:
        raise ValueError(f"{path}：订单 {lines[-1].order_no} 的{FREIGHT_NAME}行没有非负的金额")
    return lines[-1].order_no, amount


def _text(value) -> str:
    """单元格的文本；整数值的浮点数（如 xlrd 读出的 100.0）写成整数。"""
    if blank(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_order_files(paths: list[Path]) -> list[OrderLine]:
    """合并多份导出；同一订单整张取自进度最高的一份（从高到低为已签收并开票、已取消、已签收、已发货、其他），进度相同时取后读的文件，旧导出因此不会让订单回退。

    不按行合并：在途时部分退款或缺货后，新导出的数量会变小或少几行，按行合并会把旧导出的行也留下（spec 2026-12-25 §2.1）。
    """
    merged: dict[str, list[OrderLine]] = {}
    for path in paths:
        orders: dict[str, list[OrderLine]] = defaultdict(list)
        for line in read_order_file(path):
            orders[line.order_no].append(line)
        for order_no, lines in orders.items():
            if order_no not in merged or _progress(lines) >= _progress(merged[order_no]):
                merged[order_no] = lines
    return [line for lines in merged.values() for line in lines]


def _progress(lines: list[OrderLine]) -> tuple[bool, bool, bool, bool]:
    """一张订单的进度；只取消了部分商品时看没取消的，全部取消才算已取消。"""
    active = [line for line in lines if line.status != CANCELLED]
    return (
        any(line.received_at is not None and line.invoice_no for line in active),
        # 签收后还没开票的没有收货，之后整单取消要能取消掉
        not active,
        any(line.received_at is not None for line in active),
        any(line.status == SHIPPED for line in active),
    )
