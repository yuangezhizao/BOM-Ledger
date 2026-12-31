"""库存历史插件。每小时的定时任务在测试中等不到，用插件的动作（POST action/）立即运行同一个函数。

记录的日期由服务器写成当天，接口不能改，所以「过了一天」的情况只在单元测试中覆盖。
"""

import uuid

import pytest

from bom_ledger.lcsc_orders import read_order_file
from bom_ledger.orders_sync import sync_orders
from bom_ledger.setup_data import STOCK_HISTORY_SLUG, ensure_plugins, ensure_settings

pytestmark = pytest.mark.integration


def record(client):
    """返回这次记下的零件数。后台的定时任务可能抢先记下（插件刚启用时会立即运行一次），所以测试只核对历史，不核对它等于 1。"""
    return client.post("action/", {"action": STOCK_HISTORY_SLUG})["result"]


def history(client, part):
    return [(e["item_count"], e["quantity"]) for e in client.list("part/stocktake/", part=part)]


@pytest.fixture
def item(client, basics, make_order_file):
    """一张已签收的合成订单收货后的库存项，数量 100；之前的变化先记完，测试中只剩这一种。"""
    ensure_settings(client)
    ensure_plugins(client)
    record(client)
    run = uuid.uuid4().int % 10**9
    row = (
        f"SO-H{run}",
        "已发货",
        f"C95{run:09d}1",
        "HRE(芯声)",
        "贴片电容(MLCC)",
        "220nF",
        "CGA0402",
        "0402",
        100,
        0.01,
    )
    sync_orders(client, basics, read_order_file(make_order_file("history.xlsx", row)))
    po = client.find_one("order/po/", "supplier_reference", row[0], supplier=basics.lcsc)
    [item] = client.list("stock/", purchase_order=po["pk"])
    return item


def count(client, item, quantity):
    client.post("stock/count/", {"items": [{"pk": item["pk"], "quantity": quantity}]})


def test_only_changed_parts_are_recorded_once_a_day(client, item):
    part = item["part"]
    record(client)
    assert history(client, part) == [(1, 100)]
    assert record(client) == 0
    count(client, item, 40)
    record(client)
    assert history(client, part) == [(1, 40)]
    count(client, item, 0)
    record(client)
    assert history(client, part) == [(0, 0)]
    assert record(client) == 0


def test_the_value_follows_the_purchase_price(client, item):
    record(client)
    [entry] = client.list("part/stocktake/", part=item["part"])
    assert (entry["cost_min"], entry["cost_max"], entry["cost_min_currency"]) == (1, 1, "CNY")


def test_moving_stock_is_not_a_change(client, basics, item):
    record(client)
    client.post("stock/transfer/", {"items": [{"pk": item["pk"], "quantity": 100}], "location": basics.bags})
    assert record(client) == 0


def test_stock_counts_wherever_it_is(client, item):
    """打开「排除外部库位」时，InvenTree 默认不算外部库位与没有库位的；比较与写入的范围不同的话，每次都会当作有变化。"""
    record(client)
    outside = client.post("stock/location/", {"name": f"外部 {uuid.uuid4().hex[:8]}", "external": True})
    path = "settings/global/STOCKTAKE_EXCLUDE_EXTERNAL/"
    client.patch(path, {"value": True})
    try:
        client.post("stock/transfer/", {"items": [{"pk": item["pk"], "quantity": 100}], "location": outside["pk"]})
        assert record(client) == 0
        count(client, item, 40)
        record(client)
        assert history(client, item["part"]) == [(1, 40)]
        client.post("stock/", {"part": item["part"], "quantity": 5})
        record(client)
        assert history(client, item["part"]) == [(2, 45)]
        assert record(client) == 0
    finally:
        client.patch(path, {"value": False})


def test_inactive_parts_are_left_out(client, item):
    """InvenTree 不给停用的零件记录；不排除的话，每小时都会当作没有记过。"""
    record(client)
    client.patch(f"part/{item['part']}/", {"active": False})
    count(client, item, 40)
    assert record(client) == 0
    client.patch(f"part/{item['part']}/", {"active": True})
    record(client)
    assert history(client, item["part"]) == [(1, 40)]


def test_quarantined_stock_does_not_count(client, item):
    """状态改为「隔离」的不算在库，与 InvenTree 的「在库」相同。"""
    record(client)
    client.post("stock/change_status/", {"items": [item["pk"]], "status": 75})
    record(client)
    assert history(client, item["part"]) == [(0, 0)]


def test_nothing_is_lost_while_the_history_is_switched_off(client, item):
    """库存历史关掉时 InvenTree 不写新记录；当天已有的一条不能先被删掉。"""
    record(client)
    path = "settings/global/STOCKTAKE_ENABLE/"
    client.patch(path, {"value": False})
    try:
        count(client, item, 40)
        assert record(client) == 0
        assert history(client, item["part"]) == [(1, 100)]
    finally:
        client.patch(path, {"value": True})
    record(client)
    assert history(client, item["part"]) == [(1, 40)]


def test_the_hourly_task_is_registered(client):
    ensure_settings(client)
    ensure_plugins(client)
    names = [task["name"] for task in client.list("background-task/scheduled/")]
    assert f"plugin.{STOCK_HISTORY_SLUG}.record" in names
    # 官方按固定间隔给全部零件记录的功能已关掉，否则没有变化的零件也会多出记录
    assert client.get("settings/global/STOCKTAKE_AUTO_DAYS/")["value"] == 0
