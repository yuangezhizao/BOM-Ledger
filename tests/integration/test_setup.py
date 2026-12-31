import pytest

from bom_ledger.setup_data import (
    PLUGINS,
    SETTINGS,
    check_timezone,
    drawer_specs,
    ensure_basics,
    ensure_drawers,
    ensure_plugins,
    ensure_settings,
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


def test_plugins_are_enabled(client):
    ensure_plugins(client)
    ensure_plugins(client)
    assert [client.get(f"plugins/{slug}/")["active"] for slug in PLUGINS] == [True, True]


def test_timezone_is_set_in_the_env_file(client):
    check_timezone(client)


def test_settings_are_restored_and_others_are_left_alone(client):
    ensure_settings(client)
    before = {s["key"]: s["value"] for s in client.list("settings/global/")}
    other = {"CURRENCY_UPDATE_INTERVAL": 3}
    changed = {
        "INVENTREE_DEFAULT_CURRENCY": "USD",
        "STOCK_DELETE_DEPLETED_DEFAULT": True,
        "REPORT_ENABLE": False,
        "BARCODE_STORE_RESULTS": False,
        "BARCODE_RESULTS_MAX_NUM": 100,
        "STOCKTAKE_ENABLE": False,
        "STOCKTAKE_AUTO_DAYS": 7,
        "ENABLE_PLUGINS_SCHEDULE": False,
        "REGIONAL_LOCALE": "",
    }
    assert set(changed) == {s.key for s in SETTINGS}
    try:
        for key, value in (changed | other).items():
            client.patch(f"settings/global/{key}/", {"value": value})
        assert len(ensure_settings(client)) == len(SETTINGS)
        assert ensure_settings(client) == []
        after = {s["key"]: s["value"] for s in client.list("settings/global/")}
        assert {k: v for k, v in after.items() if v != before.get(k)} == other
    finally:
        client.patch("settings/global/CURRENCY_UPDATE_INTERVAL/", {"value": 1})
        ensure_settings(client)


def test_depleted_stock_is_kept(client):
    keep_depleted_stock(client)
    assert keep_depleted_stock(client) == 0
    assert not [i["pk"] for i in client.list("stock/") if i["delete_on_deplete"]]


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
