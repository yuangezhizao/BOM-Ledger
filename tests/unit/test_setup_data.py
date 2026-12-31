import pytest

from bom_ledger.inventree_client import InvenTreeError
from bom_ledger.setup_data import SETTINGS, check_timezone, drawer_specs, ensure_settings


class FakeSettings:
    """只实现全局设置的读写与启动配置的来源；writes 记下写过的设置。"""

    def __init__(self, values=None, timezone="env"):
        self.values = {s.key: s.value for s in SETTINGS} | (values or {})
        self.timezone = timezone
        self.writes = []

    def get(self, path):
        return {"value": self.values[path.removeprefix("settings/global/").rstrip("/")]}

    def patch(self, path, data):
        key = path.removeprefix("settings/global/").rstrip("/")
        self.values[key] = data["value"]
        self.writes.append(key)

    def list(self, path):
        assert path == "admin/config/"
        return [{"key": "INVENTREE_LANGUAGE", "source": "yaml"}, {"key": "INVENTREE_TIMEZONE", "source": self.timezone}]


def test_drawers_follow_the_two_cabinets():
    specs = drawer_specs()
    assert len(specs) == 45
    assert len({name for _, name, _ in specs}) == 45
    assert specs[0] == ("A", "A-L01", "左列第 1 抽 · 4 cm")
    assert specs[17] == ("A", "A-L18", "左列第 18 抽 · 4 cm")
    assert specs[18] == ("A", "A-R01", "右列第 1 抽 · 8 cm")
    assert specs[27] == ("B", "B-L01", "左列第 1 抽 · 8 cm")
    assert specs[-1] == ("B", "B-R09", "右列第 9 抽 · 8 cm")
    assert sum(1 for cabinet, _, _ in specs if cabinet == "A") == 27


def test_the_values_are_the_agreed_ones():
    """目标值另写一遍：其他测试从 SETTINGS 读取目标，值改错了发现不了。"""
    assert {s.key: s.value for s in SETTINGS} == {
        "INVENTREE_DEFAULT_CURRENCY": "CNY",
        "STOCK_DELETE_DEPLETED_DEFAULT": False,
        "REPORT_ENABLE": True,
        "BARCODE_STORE_RESULTS": True,
        "BARCODE_RESULTS_MAX_NUM": 5000,
        "STOCKTAKE_ENABLE": True,
        "STOCKTAKE_AUTO_DAYS": 0,
        "ENABLE_PLUGINS_SCHEDULE": True,
        "REGIONAL_LOCALE": "zh-Hans-CN",
    }


def test_automatic_records_are_switched_off_before_the_history_is_switched_on():
    """反过来的话，两次写入之间断开时，自带的每日任务会给全部零件各记一条。"""
    client = FakeSettings({"STOCKTAKE_AUTO_DAYS": 7, "STOCKTAKE_ENABLE": False})
    ensure_settings(client)
    assert client.writes == ["STOCKTAKE_AUTO_DAYS", "STOCKTAKE_ENABLE"]


def test_settings_already_in_place_are_not_written():
    client = FakeSettings()
    assert ensure_settings(client) == []
    assert client.writes == []


def test_changed_settings_are_put_back_and_reported():
    client = FakeSettings({"INVENTREE_DEFAULT_CURRENCY": "USD", "REPORT_ENABLE": False, "REGIONAL_LOCALE": ""})
    assert ensure_settings(client) == ["默认货币 USD → CNY", "启用报告 否 → 是", "地区格式 空 → zh-Hans-CN"]
    assert client.writes == ["INVENTREE_DEFAULT_CURRENCY", "REPORT_ENABLE", "REGIONAL_LOCALE"]
    assert ensure_settings(client) == []


def test_zero_and_no_are_different_values():
    """Python 中 0 == False：周期是 0 而不是「否」，开关是「否」而不是 0，报出的写法要对。"""
    client = FakeSettings({"STOCKTAKE_AUTO_DAYS": 7, "STOCK_DELETE_DEPLETED_DEFAULT": True})
    assert ensure_settings(client) == ["归零时删除库存项 是 → 否", "自动盘点周期 7 → 0"]


@pytest.mark.parametrize("source", ["yaml", "default"])
def test_timezone_must_come_from_the_env_file(source):
    """模板生成的 config.yaml 写着 UTC，所以来源是 yaml 也算没有设。"""
    with pytest.raises(InvenTreeError, match="INVENTREE_TIMEZONE=Asia/Shanghai"):
        check_timezone(FakeSettings(timezone=source))
    check_timezone(FakeSettings(timezone="env"))
