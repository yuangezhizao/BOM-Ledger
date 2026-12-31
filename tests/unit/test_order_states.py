from decimal import Decimal

from bom_ledger.lcsc_orders import OrderLine
from bom_ledger.orders_sync import AWAITING_INVOICE, IN_TRANSIT, lcsc_state


def line(status, received_at=None, invoice_no=""):
    return OrderLine(
        "SO1",
        status,
        "2026/11/27 11:11",
        "C1",
        "B",
        "贴片电容(MLCC)",
        "1uF",
        "M",
        "0603",
        10,
        Decimal("0.1"),
        received_at,
        invoice_no=invoice_no,
    )


def test_lcsc_state():
    # 状态名显示在 InvenTree 中，docs/orders.md §1 也写了它
    assert AWAITING_INVOICE == "已签收（待开票）"
    assert lcsc_state(line("已发货", "2026/12/01 10:00", "2695")) is None
    assert lcsc_state(line("已发货", "2026/12/01 10:00")) == AWAITING_INVOICE
    assert lcsc_state(line("已发货")) == IN_TRANSIT
    assert lcsc_state(line("开始打包")) == "开始打包"
    assert lcsc_state(line("立创商城处理中")) == "立创商城处理中"
