from decimal import Decimal

from bom_ledger.lcsc_orders import OrderLine
from bom_ledger.orders_sync import IN_TRANSIT, lcsc_state


def line(status, received_at=None):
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
    )


def test_lcsc_state():
    assert lcsc_state(line("已发货", "2026/12/01 10:00")) is None
    assert lcsc_state(line("已发货")) == IN_TRANSIT
    assert lcsc_state(line("开始打包")) == "开始打包"
    assert lcsc_state(line("立创商城处理中")) == "立创商城处理中"
