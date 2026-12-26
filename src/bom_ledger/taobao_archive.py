"""把核对完的淘宝订单归档为 CSV（docs/superpowers/specs/2026-12-24-taobao-orders-design.md §3.5）。

归档进公开仓库：只含入账的行，不写跳过与退款的商品、账号昵称、物流单号与商品链接中的 mi_id。
"""

import csv
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from bom_ledger.archive import ArchiveResult, csv_text
from bom_ledger.taobao_map import DETAIL_COLUMNS, part_details
from bom_ledger.taobao_orders import CLOSED, ITEM_HOSTS, SUCCESS, TaobaoOrder
from bom_ledger.taobao_sync import book, check_statuses, products_of, undecided

# 前 12 列是淘宝导出的列，按原来的顺序；后面是另加的列
COLUMNS = [
    "订单号",
    "订单提交时间",
    "订单状态",
    "店铺名称",
    "商品名称",
    "商品链接",
    "型号款式",
    "商品数量",
    "商品金额",
    "实付金额",
    "运费",
    "物流公司",
    "平台",
    "总价",
    "优惠",
    "优惠前单价",
    "商品 ID",
    "skuId",
    "子订单号",
    "编号",
    "每件个数",
    "入库数量",
    "入账金额",
]
# 整单的金额，一单多行时只写在第一行，与淘宝导出的合并单元格一致，整列求和不会重复
_WHOLE_ORDER = [COLUMNS.index(name) for name in ("实付金额", "运费", "总价", "优惠")]
PART_COLUMNS = ["首次购买时间", "编号", *DETAIL_COLUMNS, "购买次数", "累计数量", "店铺"]
_ORDER_NO, _ORDERED_AT, _SUB_ORDER_NO = (
    COLUMNS.index("订单号"),
    COLUMNS.index("订单提交时间"),
    COLUMNS.index("子订单号"),
)


def archive_taobao(orders: list[TaobaoOrder], rows: list[dict[str, str]], account: str, out: Path) -> ArchiveResult:
    """把一个账号交易成功且已核对完的订单写进 <out>/account-<编号>.csv，再由各账号的文件重写 <out>/parts.csv。

    两个文件都按时间升序。已归档的订单内容不同，或不再有入账的商品时报错，不覆盖；全部检查通过后才写入。
    """
    check_statuses(orders)
    products = products_of(rows)
    path = Path(out) / f"account-{account}.csv"
    archived = _read(path)
    result = ArchiveResult()
    for order in orders:
        if order.status not in (SUCCESS, *CLOSED):
            continue
        entry = book(order, products) if order.status == SUCCESS and not undecided(order, products) else None
        if entry is None:
            if order.order_no in archived:
                raise _conflict(path, order)
            continue
        lines = sorted(
            (
                [
                    order.order_no,
                    order.ordered_at,
                    order.status,
                    order.shop,
                    li.line.title,
                    f"https://{ITEM_HOSTS[order.platform]}/item.htm?id={li.line.item_id}"
                    + (f"&skuId={li.line.sku_id}" if li.line.sku_id else ""),
                    li.line.style,
                    str(li.line.quantity),
                    _yuan(li.line.price),
                    _yuan(order.paid),
                    _yuan(order.freight),
                    order.courier,
                    order.platform,
                    order.total,
                    order.discount,
                    li.line.list_price,
                    li.line.item_id,
                    li.line.sku_id,
                    li.line.sub_order_no,
                    li.product.c_code,
                    str(li.product.pack),
                    str(li.quantity),
                    _yuan(li.amount),
                ]
                for li in entry.lines
            ),
            key=lambda line: line[_SUB_ORDER_NO],
        )
        for line in lines[1:]:
            for column in _WHOLE_ORDER:
                line[column] = ""
        if order.order_no not in archived:
            result.written += 1
        elif archived[order.order_no] == lines:
            result.unchanged += 1
        else:
            raise _conflict(path, order)
        archived[order.order_no] = lines
    accounts = {other: _read(other) for other in sorted(Path(out).glob("account-*.csv"))} | {path: archived}
    parts = _parts(
        [line for lines in accounts.values() for order_lines in lines.values() for line in order_lines], rows
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(archived.values(), key=lambda lines: (lines[0][_ORDERED_AT], lines[0][_ORDER_NO]))
    path.write_text(csv_text([COLUMNS, *(line for lines in ordered for line in lines)]), encoding="utf-8", newline="")
    (Path(out) / "parts.csv").write_text(csv_text([PART_COLUMNS, *parts]), encoding="utf-8", newline="")
    return result


def _conflict(path: Path, order: TaobaoOrder) -> ValueError:
    return ValueError(f"{path}：订单 {order.order_no} 已归档的内容与本次不同，不覆盖；确认以哪份为准后手工处理")


def _yuan(value: Decimal) -> str:
    """淘宝的金额都精确到分，统一写两位小数。"""
    return f"{value:.2f}"


def _read(path: Path) -> dict[str, list[list[str]]]:
    """已归档的行，按订单号分组。"""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        header, *lines = csv.reader(f)
    if header != COLUMNS:
        raise ValueError(f"{path}：表头与归档的列不一致，不覆盖")
    orders = defaultdict(list)
    for line in lines:
        orders[line[_ORDER_NO]].append(line)
    return dict(orders)


def _parts(lines: list[list[str]], rows: list[dict[str, str]]) -> list[list[str]]:
    """每个编号一行，按首次购买的时间升序；型号等取自对应表。"""
    details = part_details(rows)
    bought = defaultdict(list)
    for line in lines:
        bought[line[COLUMNS.index("编号")]].append(line)
    if missing := sorted(set(bought) - set(details)):
        raise ValueError(
            f"已归档的编号 {'、'.join(missing[:5])} 不在对应表中；对应表改过编号时，先从归档中删去这些订单再生成"
        )
    return sorted(
        [
            min(line[_ORDERED_AT] for line in found),
            code,
            *details[code].values(),
            str(len({line[_ORDER_NO] for line in found})),
            str(sum(int(line[COLUMNS.index("入库数量")]) for line in found)),
            _shops(found),
        ]
        for code, found in bought.items()
    )


def _shops(lines: list[list[str]]) -> str:
    """在哪些店买过、各几单，多的在前，如「甲店×4；乙店×2」。"""
    orders = Counter(shop for _, shop in sorted({(line[_ORDER_NO], line[COLUMNS.index("店铺名称")]) for line in lines}))
    return "；".join(f"{shop}×{count}" for shop, count in sorted(orders.items(), key=lambda item: (-item[1], item[0])))
