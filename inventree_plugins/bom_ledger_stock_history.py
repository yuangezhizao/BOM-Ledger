"""BOM-Ledger 的 InvenTree 库存历史插件：每小时比较一次，只给在库数量有变化的零件记录库存历史。

InvenTree 自带的自动记录每次给全部零件各记一条，没有变化的也记；setup 把它关掉，由本插件代替。
在 InvenTree 的后台进程（inventree-worker）中运行，不是 bom_ledger 包的一部分。由 scripts/inventree-plugin.sh 复制到
实例数据目录的 plugins/，由 bom-ledger setup 启用（docs/superpowers/specs/2026-12-30-inventree-settings-design.md §3.5）。
"""

import logging
from typing import ClassVar, NamedTuple

from plugin import InvenTreePlugin
from plugin.mixins import ActionMixin, ScheduleMixin

logger = logging.getLogger("inventree")


class Last(NamedTuple):
    """一条库存历史。"""

    pk: int
    quantity: object
    date: object


def latest(rows) -> dict:
    """由 (零件, 主键, 数量, 日期) 的各行取出每个零件最近的一条，行的次序不限。"""
    result = {}
    for part, *row in rows:
        last = Last(*row)
        if part not in result or (last.date, last.pk) > (result[part].date, result[part].pk):
            result[part] = last
    return result


def changed_parts(quantities, records) -> set:
    """在库数量与最近一条历史不同的零件。

    quantities 是各零件的在库数量，没有库存的可以不列；records 是各零件的 Last。从来没有库存也没有历史的零件不算。
    """
    return {
        part
        for part in quantities.keys() | records.keys()
        if quantities.get(part, 0) != (records[part].quantity if part in records else 0)
    }


class BomLedgerStockHistory(ActionMixin, ScheduleMixin, InvenTreePlugin):
    NAME = "BomLedgerStockHistory"
    SLUG = "bom-ledger-stock-history"
    TITLE = "BOM-Ledger：库存历史"
    DESCRIPTION = "每小时一次，只给在库数量有变化的零件记录库存历史"
    VERSION = "1.0.0"
    AUTHOR = "BOM-Ledger"
    # 1.8.0 起才能把 InvenTree 自带的自动记录关掉。
    MIN_VERSION = "1.8.0"

    SCHEDULED_TASKS: ClassVar = {"record": {"func": "record_changes", "schedule": "H"}}
    # 不等下一个整点，立即运行一次：POST /api/action/ {"action": "bom-ledger-stock-history"}，返回记录的零件数。
    ACTION_NAME = SLUG

    def get_result(self, user=None, data=None):
        """动作的返回值。在这里运行而不在 perform_action 中：插件对象由各个请求共用，不能把结果存在它上面。"""
        return self.record_changes()

    def record_changes(self, *args, **kwargs) -> int:
        """给有变化的零件各记一条，返回实际记录的零件数。一种料出错不影响其他料，最后再报错，让后台任务显示为失败。"""
        # InvenTree 的数据库类要等它启动完才能导入。
        from common.settings import get_global_setting

        # 关掉时 InvenTree 不写新记录，不能先删掉当天的。
        if not get_global_setting("STOCKTAKE_ENABLE", cache=False):
            return 0
        recorded, failed = 0, []
        for part in changed_parts(self._quantities(), self._records()):
            try:
                recorded += self._record(part)
            except Exception:
                logger.exception("库存历史：零件 %s 没有记下", part)
                failed.append(part)
        if failed:
            raise RuntimeError(f"库存历史有 {len(failed)} 个零件没有记下：{failed[:10]}")
        return recorded

    @staticmethod
    def _quantities(**filters) -> dict:
        """各零件的在库数量；停用的零件不算，InvenTree 不给它们记录。"""
        from django.db.models import Sum
        from stock.models import StockItem

        rows = StockItem.objects.filter(StockItem.IN_STOCK_FILTER, part__active=True, **filters)
        return dict(rows.order_by().values_list("part").annotate(Sum("quantity")))

    @staticmethod
    def _records(**filters) -> dict:
        from part.models import PartStocktake

        rows = PartStocktake.objects.filter(part__active=True, **filters)
        return latest(rows.values_list("part", "pk", "quantity", "date"))

    def _record(self, part: int) -> bool:
        """给一个零件记一条，返回有没有写。

        先锁住零件再比较一次：定时任务与动作同时运行时，后到的看到已经记过，不会重复。
        """
        from django.db import transaction
        from InvenTree.helpers import current_date
        from part.models import Part, PartStocktake
        from part.stocktake import perform_stocktake

        with transaction.atomic():
            Part.objects.select_for_update().get(pk=part)
            if part not in changed_parts(self._quantities(part=part), self._records(part=part)):
                return False
            # InvenTree 每个零件一天只写一条，当天已有的要先删去，留下的是最新的数量。官方的「+」不看这里的锁，
            # 同时写时当天会有两条，所以全部换掉。日期只取一次：写入时已过午夜的话，下面查不到当天的，前一天的一条就会退回。
            today = PartStocktake.objects.filter(part=part, date=current_date())
            today.delete()
            # 数量与金额由 InvenTree 自己算。外部库位始终算在内，与上面的比较一致；不写明时由系统设置决定，
            # 打开「排除外部库位」的话两边对不上，每小时都会重写。
            perform_stocktake(part_id=part, generate_entry=True, exclude_external=False)
            if not today.exists():
                raise RuntimeError("InvenTree 没有写下当天的记录")
        return True
