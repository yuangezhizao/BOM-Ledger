from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from bom_ledger.sheets import blank, read_rows

SHIPPED = "已发货"
CANCELLED = "已取消"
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
}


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


def _number(value) -> Decimal | None:
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def read_order_file(path: Path) -> list[OrderLine]:
    """解析一份立创「物料明细对账单」导出：表头行含订单编号；丢弃合计行与费用行（无商品编号），已取消的订单保留给导入时取消采购单；明细行缺订单编号或订单状态、订购数量不是正整数或单价不是非负数时报错。"""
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
    lines = []
    for row in rows[header_index + 1 :]:
        cell = {key: row[i] if i < len(row) else None for key, i in col.items()}
        if blank(cell["c_code"]):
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
            )
        )
    return lines


def _text(value) -> str:
    return "" if blank(value) else str(value).strip()


def read_order_files(paths: list[Path]) -> list[OrderLine]:
    """合并多份导出；重复导出的行保留进度最高的一份（从高到低为已签收、已取消、已发货、其他），进度相同时取后读的文件，旧导出因此不会让订单回退。

    同一份导出中订单编号、C 编号、数量与下单时间都相同的多行是不同的购买，都保留；不同导出之间按它们在各自文件中的出现序号一一对应。
    """
    merged: dict[tuple, OrderLine] = {}
    for path in paths:
        seen: Counter[tuple] = Counter()
        for line in read_order_file(path):
            base = (line.order_no, line.c_code, line.quantity, line.ordered_at)
            key = (*base, seen[base])
            seen[base] += 1
            if key not in merged or _progress(line) >= _progress(merged[key]):
                merged[key] = line
    return list(merged.values())


def _progress(line: OrderLine) -> tuple[bool, bool, bool]:
    return (line.received_at is not None, line.status == CANCELLED, line.status == SHIPPED)
