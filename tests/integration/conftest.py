import os
import re

import pytest

from bom_ledger.inventree_client import Client
from bom_ledger.setup_data import ensure_basics


def pytest_collection_modifyitems(config, items):
    if os.environ.get("BOM_LEDGER_TEST_INSTANCE") == "1":
        return
    skip = pytest.mark.skip(
        reason="需要一次性 InvenTree 实例：设置 BOM_LEDGER_TEST_INSTANCE=1、INVENTREE_API_HOST 与 INVENTREE_API_TOKEN"
    )
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)


# 真实的立创订单编号是 SO 加数字；测试的订单编号都以 SO- 开头（spec 2026-12-21 §3.7）。
REAL_ORDER = re.compile(r"^SO\d+$")


@pytest.fixture(scope="session")
def client():
    """连接一次性实例；实例中有真实订单时整组报错，不写入任何对象，以免测试数据混进作者检查用的真实数据。"""
    client = Client.connect(os.environ["INVENTREE_API_HOST"], os.environ["INVENTREE_API_TOKEN"])
    real = sorted(
        po["supplier_reference"]
        for po in client.list("order/po/")
        if REAL_ORDER.match(po.get("supplier_reference") or "")
    )
    if real:
        pytest.fail(
            f"实例中有 {len(real)} 张真实的立创订单（如 {real[0]}），集成测试不在这样的实例上运行；"
            "改看 CI，或换成全新的一次性实例（tests/README.md §5）",
            pytrace=False,
        )
    return client


@pytest.fixture
def basics(client):
    return ensure_basics(client)
