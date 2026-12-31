import contextlib
import datetime
import importlib.util
import sys
import types
from decimal import Decimal
from pathlib import Path

import pytest

PLUGIN_FILE = Path(__file__).resolve().parents[2] / "inventree_plugins" / "bom_ledger_stock_history.py"
YESTERDAY, TODAY, TOMORROW = (datetime.date(2026, 12, day) for day in (29, 30, 31))


class ActionMixin:
    """照 1.8.0 的源码：收到动作时，InvenTree 先调用 perform_action，再用 get_response 取返回值。"""

    def perform_action(self, user=None, data=None):
        pass

    def get_response(self, user=None, data=None):
        return {"action": self.ACTION_NAME, "result": self.get_result(user, data)}


@pytest.fixture
def module(monkeypatch):
    """插件在 InvenTree 进程中运行，这里放接口类的替身。"""
    plugin = types.ModuleType("plugin")
    plugin.InvenTreePlugin = type("InvenTreePlugin", (), {})
    mixins = types.ModuleType("plugin.mixins")
    mixins.ActionMixin = ActionMixin
    mixins.ScheduleMixin = type("ScheduleMixin", (), {})
    monkeypatch.setitem(sys.modules, "plugin", plugin)
    monkeypatch.setitem(sys.modules, "plugin.mixins", mixins)
    spec = importlib.util.spec_from_file_location("bom_ledger_stock_history", PLUGIN_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class History:
    """替身的库存历史表与 InvenTree 的几个函数，照 1.8.0 的源码写：当天或以后已有记录时，perform_stocktake 不写。

    接口不能写过去的日期，跨天与跨午夜的情况只在这里覆盖。锁只核对次序：在事务中先锁住零件，再读它的历史、写记录。
    """

    def __init__(self, stock, rows=()):
        self.stock = dict(stock)
        self.rows = [(pk, part, Decimal(quantity), date) for pk, part, quantity, date in rows]
        self.today = self.enabled = None
        self.silent = False
        self.at_midnight = lambda: None
        # 当前事务中锁住的零件；None 为不在事务中
        self.locked = None

    def dates(self, part=1):
        return [(date, quantity) for _, p, quantity, date in self.rows if p == part]

    def filter(self, part=None, part__active=None, date=None):
        assert part__active in (None, True)
        table = self

        class Query:
            def picked(self):
                return [r for r in table.rows if part in (None, r[1]) and date in (None, r[3])]

            def values_list(self, *fields):
                assert fields == ("part", "pk", "quantity", "date")
                assert part is None or part in table.locked
                return [(p, pk, quantity, day) for pk, p, quantity, day in self.picked()]

            def delete(self):
                gone = self.picked()
                table.rows = [r for r in table.rows if r not in gone]

            def exists(self):
                return bool(self.picked())

        return Query()

    def perform_stocktake(self, part_id, generate_entry, exclude_external=None):
        assert (generate_entry, exclude_external) == (True, False)
        assert part_id in self.locked
        self.at_midnight()
        if self.silent or any(p == part_id and date >= self.today for _, p, _, date in self.rows):
            return
        pk = max((r[0] for r in self.rows), default=0) + 1
        self.rows.append((pk, part_id, Decimal(self.stock.get(part_id, 0)), self.today))

    def select_for_update(self):
        assert self.locked is not None, "PostgreSQL 不允许在事务之外加锁"
        return types.SimpleNamespace(get=lambda pk: self.locked.add(pk))

    @contextlib.contextmanager
    def atomic(self):
        before, self.locked = list(self.rows), set()
        try:
            yield
        except BaseException:
            self.rows = before
            raise
        finally:
            self.locked = None


@pytest.fixture
def history(module, monkeypatch):
    """返回 start(库存, 历史)，得到装好替身的插件与那张表。"""

    def start(stock, rows=()):
        table = History(stock, rows)
        table.today, table.enabled = TODAY, True
        parts = types.SimpleNamespace(objects=types.SimpleNamespace(select_for_update=table.select_for_update))

        def get_global_setting(key, cache):
            # 缓存中可能还是改之前的值
            assert (key, cache) == ("STOCKTAKE_ENABLE", False)
            return table.enabled

        stubs = {
            "common.settings": {"get_global_setting": get_global_setting},
            "InvenTree.helpers": {"current_date": lambda: table.today},
            "django.db": {"transaction": types.SimpleNamespace(atomic=table.atomic)},
            "part.models": {"Part": parts, "PartStocktake": types.SimpleNamespace(objects=table)},
            "part.stocktake": {"perform_stocktake": table.perform_stocktake},
        }
        for name, attributes in stubs.items():
            monkeypatch.setitem(sys.modules, name.split(".")[0], types.ModuleType(name.split(".")[0]))
            stub = types.ModuleType(name)
            vars(stub).update(attributes)
            monkeypatch.setitem(sys.modules, name, stub)
        plugin = module.BomLedgerStockHistory()
        plugin._quantities = lambda part=None: {
            p: Decimal(q) for p, q in table.stock.items() if q and part in (None, p)
        }
        return plugin, table

    return start


def test_the_latest_record_counts_whatever_the_order(module):
    """按日期取，同一天的取后写的。"""
    rows = [(1, 9, 40, TODAY), (1, 7, 100, YESTERDAY), (2, 5, 1, TODAY), (2, 6, 2, TODAY), (1, 12, 80, YESTERDAY)]
    assert module.latest(rows) == {1: (9, 40, TODAY), 2: (6, 2, TODAY)}
    assert module.latest(rows[::-1]) == module.latest(rows)


def test_unchanged_quantities_are_not_recorded(history):
    """数据库中是 5 位小数，写法不同而数值相同的不算变化。"""
    plugin, table = history({1: 100}, [(7, 1, "100.00000", YESTERDAY)])
    assert plugin.record_changes() == 0
    assert table.rows == [(7, 1, 100, YESTERDAY)]


def test_a_new_day_adds_a_record_and_the_same_day_replaces_it(history):
    plugin, table = history({1: 40}, [(6, 1, 100, YESTERDAY)])
    assert plugin.record_changes() == 1
    assert table.dates() == [(YESTERDAY, 100), (TODAY, 40)]
    table.stock[1] = 30
    assert plugin.record_changes() == 1
    assert table.dates() == [(YESTERDAY, 100), (TODAY, 30)]


def test_a_part_that_ran_out_is_recorded(history):
    plugin, table = history({1: 0, 2: 0}, [(7, 1, 100, YESTERDAY), (8, 2, 0, YESTERDAY)])
    assert plugin.record_changes() == 1
    assert (table.dates(1), table.dates(2)) == ([(YESTERDAY, 100), (TODAY, 0)], [(YESTERDAY, 0)])


def test_first_run_records_only_parts_in_stock(history):
    """没有历史的零件：有库存的记一条作为起点，没有库存的不记。"""
    plugin, table = history({1: 5, 2: 0})
    assert plugin.record_changes() == 1
    assert (table.dates(1), table.dates(2)) == ([(TODAY, 5)], [])


def test_crossing_midnight_keeps_the_day_before(history):
    """比较时还是前一天、写入时已过午夜：前一天的一条不能被换掉，退回后下次再记。"""
    plugin, table = history({1: 40}, [(7, 1, 100, TODAY)])

    def midnight():
        table.today = TOMORROW

    table.at_midnight = midnight
    with pytest.raises(RuntimeError, match="1 个零件没有记下"):
        plugin.record_changes()
    assert table.dates() == [(TODAY, 100)]
    assert plugin.record_changes() == 1
    assert table.dates() == [(TODAY, 100), (TOMORROW, 40)]


def test_a_record_dated_in_the_future_is_kept(history):
    """系统时间或时区错过时留下的；InvenTree 见到它就不写当天的，报错而不是把它删掉。"""
    plugin, table = history({1: 40}, [(7, 1, 100, TOMORROW)])
    with pytest.raises(RuntimeError, match="1 个零件没有记下"):
        plugin.record_changes()
    assert table.dates() == [(TOMORROW, 100)]


def test_two_records_on_the_same_day_become_one(history):
    """官方的「+」与插件同时写时会有两条；只换掉一条的话，InvenTree 见到另一条就不写新的。"""
    plugin, table = history({1: 20}, [(7, 1, 10, TODAY), (8, 1, 10, TODAY)])
    assert plugin.record_changes() == 1
    assert table.dates() == [(TODAY, 20)]


def test_nothing_is_lost_when_inventree_writes_nothing(history):
    plugin, table = history({1: 40}, [(7, 1, 100, TODAY)])
    table.silent = True
    with pytest.raises(RuntimeError, match="1 个零件没有记下"):
        plugin.record_changes()
    assert table.dates() == [(TODAY, 100)]


def test_switched_off_does_nothing(history):
    plugin, table = history({1: 40}, [(7, 1, 100, TODAY)])
    table.enabled = False
    assert plugin.record_changes() == 0
    assert table.dates() == [(TODAY, 100)]


def test_a_change_undone_before_the_lock_is_not_counted(history):
    """比较之后、锁住之前，数量变回或被另一次运行记过：不写，也不算进返回的个数。"""
    plugin, table = history({1: 40}, [(7, 1, 100, TODAY)])
    seen = [{1: Decimal(40)}, {1: Decimal(100)}]
    plugin._quantities = lambda part=None: seen.pop(0)
    assert plugin.record_changes() == 0
    assert table.rows == [(7, 1, 100, TODAY)]


def test_one_failure_does_not_stop_the_others(history):
    """其余的照常记下，最后报错，后台任务才会显示为失败。"""
    plugin, table = history({1: 5, 2: 5, 3: 5}, [(7, 2, 1, TOMORROW)])
    with pytest.raises(RuntimeError, match=r"1 个零件没有记下：\[2\]"):
        plugin.record_changes()
    assert (table.dates(1), table.dates(3)) == ([(TODAY, 5)], [(TODAY, 5)])


def test_runs_every_hour(module):
    assert module.BomLedgerStockHistory.SCHEDULED_TASKS == {"record": {"func": "record_changes", "schedule": "H"}}


def test_each_request_runs_once_and_gets_its_own_result(module):
    """插件对象由各个请求共用：两个请求交错时，各自只运行一次，返回各自的个数。"""
    plugin = module.BomLedgerStockHistory()
    counts = [3, 0]
    plugin.record_changes = lambda: counts.pop(0)
    plugin.perform_action("甲", data=None)
    plugin.perform_action("乙", data=None)
    results = [plugin.get_response(user, data=None) for user in ("甲", "乙")]
    assert results == [{"action": "bom-ledger-stock-history", "result": n} for n in (3, 0)]
