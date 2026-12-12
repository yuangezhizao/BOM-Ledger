import os

import pytest

from bom_ledger.inventree_client import Client
from bom_ledger.setup_data import ensure_basics


def pytest_collection_modifyitems(config, items):
    if os.environ.get("BOM_LEDGER_TEST_INSTANCE") == "1":
        return
    skip = pytest.mark.skip(reason="需要一次性 InvenTree 实例：设置 BOM_LEDGER_TEST_INSTANCE=1、INVENTREE_API_HOST 与 INVENTREE_API_TOKEN")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def client():
    return Client.connect(os.environ["INVENTREE_API_HOST"], os.environ["INVENTREE_API_TOKEN"])


@pytest.fixture
def basics(client):
    return ensure_basics(client)
