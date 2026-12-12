import pytest

from bom_ledger.setup_data import ensure_basics

pytestmark = pytest.mark.integration


def test_basics_are_idempotent(client):
    first, second = ensure_basics(client), ensure_basics(client)
    assert first == second
    names = {loc["pk"]: loc["name"] for loc in client.list("stock/location/")}
    assert (names[first.inbox], names[first.cabinet], names[first.bags]) == ("待分拣区", "元件柜", "项目袋")
    supplier = client.get(f"company/{first.lcsc}/")
    assert (supplier["name"], supplier["is_supplier"], supplier["currency"], supplier["website"]) == (
        "立创商城", True, "CNY", "https://www.szlcsc.com")
    root = client.get(f"part/category/{first.component_root}/")
    assert (root["name"], root["parent"]) == ("元件", None)
