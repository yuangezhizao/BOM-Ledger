import csv
import io
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from bom_ledger.lcsc_orders import CANCELLED, FREIGHT_NAME, OrderLine

# 列名与对账单相同，便于逐列对照；不含收货人、快递单号、发票号、开票时间（spec 2026-12-21 §3.5、Q6）。
ITEM_COLUMNS = [
    "商品编号",
    "品牌",
    "商品类型",
    "商品名称",
    "商品型号",
    "封装格式",
    "订购数量",
    "商品单位",
    "单价（人民币含税）",
    "小计金额（人民币含税）",
]
ORDER_COLUMNS = [
    "订单编号",
    "订单状态",
    "下单时间",
    "发货日期",
    "快递公司",
    "签收日期",
    "bom标识",
    "商品合计金额",
    FREIGHT_NAME,
]
INDEX_NAME = "orders.csv"
ORDERS_DIR = "orders"


@dataclass
class ArchiveResult:
    written: int = 0
    unchanged: int = 0


def amount_text(value: Decimal) -> str:
    """金额照导出的数值写，不用科学计数法，也不带浮点尾数。"""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _subtotal(line: OrderLine) -> Decimal:
    """小计金额照导出原文；为空时用单价乘数量。不是数字时报错，命令行只输出一行提示。"""
    if not line.subtotal:
        return line.unit_price * line.quantity
    try:
        value = Decimal(line.subtotal)
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite():
        raise ValueError(f"订单 {line.order_no} 商品编号 {line.c_code} 的小计金额「{line.subtotal}」不是数字")
    return value


def csv_text(rows: list[list[str]]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    return buffer.getvalue()


def _signed_orders(lines: list[OrderLine]) -> dict[str, list[OrderLine]]:
    """已签收的订单：未取消的行都有签收日期。签收后数量、金额与日期不再变化，文件只写一次（spec 2026-12-21 Q5）。"""
    by_order: dict[str, list[OrderLine]] = defaultdict(list)
    for line in lines:
        if line.status != CANCELLED:
            by_order[line.order_no].append(line)
    return {order_no: ls for order_no, ls in by_order.items() if all(line.received_at for line in ls)}


def _index_rows(path: Path) -> dict[str, list[str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] != ORDER_COLUMNS:
        raise ValueError(f"{path}：表头与归档的订单列不一致，不覆盖")
    return {row[0]: row for row in rows[1:]}


def archive_orders(lines: list[OrderLine], out: Path) -> ArchiveResult:
    """把已签收的订单写成 <out>/orders/<订单编号>.csv，并在 <out>/orders.csv 中每张订单一行、按下单时间升序（spec 2026-12-21 §3.5、Q7、Q8）。

    已有文件的内容不同时报错，不覆盖；全部检查通过后才写入，报错时不留下写了一半的归档。
    """
    out = Path(out)
    index_path = out / INDEX_NAME
    index = _index_rows(index_path)
    files: dict[Path, str] = {}
    result = ArchiveResult()
    for order_no, order_lines in sorted(_signed_orders(lines).items()):
        if "/" in order_no or "\\" in order_no or order_no.startswith("."):
            raise ValueError(f"订单编号 {order_no} 不能用作文件名")
        items = [
            [
                line.c_code,
                line.brand,
                line.category,
                line.name,
                line.model,
                line.package,
                str(line.quantity),
                line.unit,
                amount_text(line.unit_price),
                amount_text(_subtotal(line)),
            ]
            for line in order_lines
        ]
        lead = order_lines[0]
        summary = [
            order_no,
            lead.status,
            lead.ordered_at,
            lead.shipped_at,
            lead.courier,
            lead.received_at or "",
            lead.bom_tag,
            amount_text(sum((_subtotal(line) for line in order_lines), Decimal(0))),
            amount_text(lead.freight),
        ]
        path = out / ORDERS_DIR / f"{order_no}.csv"
        content = csv_text([ITEM_COLUMNS, *items])
        if path.exists():
            if path.read_text(encoding="utf-8") != content:
                raise ValueError(f"{path}：已归档的内容与本次导出不同，不覆盖；确认以哪份为准后手工处理")
            if index.get(order_no) not in (None, summary):
                raise ValueError(f"{index_path}：订单 {order_no} 的一行与本次导出不同，不覆盖")
            result.unchanged += 1
        else:
            if index.get(order_no) not in (None, summary):
                raise ValueError(f"{index_path}：订单 {order_no} 的一行与本次导出不同，不覆盖")
            files[path] = content
            result.written += 1
        index[order_no] = summary
    ordered_at = ORDER_COLUMNS.index("下单时间")
    index_content = csv_text([ORDER_COLUMNS, *sorted(index.values(), key=lambda row: (row[ordered_at], row[0]))])
    if not index_path.exists() or index_path.read_text(encoding="utf-8") != index_content:
        files[index_path] = index_content
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="")
    return result
