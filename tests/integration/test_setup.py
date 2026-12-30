import pytest

from bom_ledger.setup_data import (
    PLUGIN_SLUG,
    drawer_specs,
    ensure_basics,
    ensure_currency,
    ensure_drawers,
    ensure_plugin,
    ensure_upload_limit,
    keep_depleted_stock,
)

pytestmark = pytest.mark.integration


def test_basics_are_idempotent(client):
    first, second = ensure_basics(client), ensure_basics(client)
    assert first == second
    names = {loc["pk"]: loc["name"] for loc in client.list("stock/location/")}
    assert (names[first.inbox], names[first.cabinet], names[first.bags]) == ("待分拣区", "元件柜", "项目袋")
    supplier = client.get(f"company/{first.lcsc}/")
    assert (supplier["name"], supplier["is_supplier"], supplier["currency"], supplier["website"]) == (
        "立创商城",
        True,
        "CNY",
        "https://www.szlcsc.com",
    )
    root = client.get(f"part/category/{first.component_root}/")
    assert (root["name"], root["parent"]) == ("元器件", None)


def test_cabinet_drawers_are_idempotent(client, basics):
    first, second = ensure_drawers(client, basics.cabinet), ensure_drawers(client, basics.cabinet)
    assert first[0] == second[0] == 45
    assert second[1:] == (0, 0)
    cabinets = {loc["name"]: loc["pk"] for loc in client.list("stock/location/", parent=basics.cabinet)}
    assert set(cabinets) >= {"A", "B"}
    drawers = {
        (loc["parent"], loc["name"]): loc["description"]
        for loc in client.list("stock/location/", cascade="true", parent=basics.cabinet)
    }
    for cabinet, name, description in drawer_specs():
        assert drawers[(cabinets[cabinet], name)] == description


def test_plugin_is_enabled(client):
    ensure_plugin(client)
    ensure_plugin(client)
    assert client.get(f"plugins/{PLUGIN_SLUG}/")["active"] is True


def test_depleted_stock_is_kept(client):
    keep_depleted_stock(client)
    assert keep_depleted_stock(client) == 0
    assert client.get("settings/global/STOCK_DELETE_DEPLETED_DEFAULT/")["value"] is False
    assert not [i["pk"] for i in client.list("stock/") if i["delete_on_deplete"]]


def test_default_currency_is_cny(client):
    ensure_currency(client)
    assert ensure_currency(client) is False
    assert client.get("settings/global/INVENTREE_DEFAULT_CURRENCY/")["value"] == "CNY"


def test_upload_limit_is_raised_but_never_lowered(client):
    path = "settings/global/INVENTREE_UPLOAD_MAX_SIZE/"
    try:
        for before, after in ((10, 30), (50, 50)):
            client.patch(path, {"value": before})
            assert ensure_upload_limit(client) == after
            assert client.get(path)["value"] == after
    finally:
        client.patch(path, {"value": 30})


def test_drawer_moved_by_the_app_is_moved_back(client, basics):
    """App 的「扫描库存项」中扫到另一个抽屉的标签时，会把那个抽屉挪成当前抽屉的子库位。"""
    ensure_drawers(client, basics.cabinet)
    drawers = {loc["name"]: loc for loc in client.list("stock/location/", cascade="true", parent=basics.cabinet)}
    client.patch(f"stock/location/{drawers['A-L02']['pk']}/", {"parent": drawers["A-L01"]["pk"]})
    total, created, moved = ensure_drawers(client, basics.cabinet)
    assert (total, created, moved) == (45, 0, 1)
    assert client.get(f"stock/location/{drawers['A-L02']['pk']}/")["parent"] == drawers["A-L02"]["parent"]
