import importlib.util
import sys
import types
from pathlib import Path

import pytest

PLUGIN_FILE = Path(__file__).resolve().parents[2] / "inventree_plugins" / "bom_ledger_barcodes.py"
# 真实袋码的写法（spec §2.2），订单编号与拣货号换成合成值。
BAG = "{pbn:PICK0000000001,on:SO-T1,pc:C10000000001,pm:CGA0402X5R224K100GT,qty:100,mc:null,cc:1,pdi:1,hp:12,wc:JS}"


class FakeQuerySet:
    def __init__(self, items):
        self.items = items

    def count(self):
        return len(self.items)

    def first(self):
        return self.items[0]


class FakeObject:
    def __init__(self, pk):
        self.pk = pk

    def format_matched_response(self, user):
        return {"pk": self.pk, "user": user}


class FakeModel:
    """替身模型：objects.filter(**kw) 返回 results 中预设的结果，并记下查询条件。"""

    def __init__(self, model_type):
        self.model_type = model_type
        self.results = []
        self.queries = []
        self.objects = self

    def filter(self, **kwargs):
        self.queries.append(kwargs)
        return FakeQuerySet(self.results)

    def barcode_model_type(self):
        return self.model_type


@pytest.fixture
def plugin(monkeypatch):
    """在 sys.modules 中放 InvenTree 的替身后按路径导入插件；插件在 InvenTree 进程中运行，不是 bom_ledger 的一部分。"""
    stock, purchase = FakeModel("stockitem"), FakeModel("purchaseorder")

    class Plugin:
        pass

    class Mixin:
        pass

    modules = {
        "plugin": types.SimpleNamespace(InvenTreePlugin=Plugin),
        "plugin.mixins": types.SimpleNamespace(BarcodeMixin=Mixin),
        "stock": types.ModuleType("stock"),
        "stock.models": types.SimpleNamespace(StockItem=stock),
        "order": types.ModuleType("order"),
        "order.models": types.SimpleNamespace(PurchaseOrder=purchase),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("bom_ledger_barcodes", PLUGIN_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return types.SimpleNamespace(module=module, instance=module.BomLedgerBarcodes(), stock=stock, purchase=purchase)


def test_lcsc_bag_gives_order_and_c_code(plugin):
    assert plugin.module.parse_lcsc_bag(BAG) == ("SO-T1", "C10000000001")
    assert plugin.module.parse_lcsc_bag(f"  {BAG}\n") == ("SO-T1", "C10000000001")


@pytest.mark.parametrize(
    "data",
    [
        "{pbn:PICK1,pc:C10000000001,qty:1}",  # 没有订单编号
        "{pbn:PICK1,on:SO-T1,qty:1}",  # 没有 C 编号
        "{pbn:PICK1,on:,pc:C10000000001}",  # 订单编号为空
        '{"stocklocation": 5}',  # InvenTree 自带的库位码
        "pbn:PICK1,on:SO-T1,pc:C10000000001",  # 没有花括号
        "X000000001",  # 袋子上的一维码（X 加 pdi）
        "",
    ],
)
def test_other_codes_are_not_lcsc_bags(plugin, data):
    assert plugin.module.parse_lcsc_bag(data) is None


@pytest.mark.parametrize(
    "data, order",
    [
        ("SO-T1-ZH", "SO-T1"),
        ("SO26000000001-ZH", "SO26000000001"),
        ("SO-T1-SZ\n", "SO-T1"),
    ],
)
def test_delivery_note_drops_the_warehouse_suffix(plugin, data, order):
    assert plugin.module.parse_delivery_note(data) == order


@pytest.mark.parametrize("data", ["SO-T1", "SO-T1-zh", "XSO-T1-ZH", "SO-ZH", BAG, '{"purchaseorder": 3}'])
def test_other_codes_are_not_delivery_notes(plugin, data):
    assert plugin.module.parse_delivery_note(data) is None


def test_bag_with_one_stock_item_returns_it(plugin):
    plugin.stock.results = [FakeObject(7)]
    assert plugin.instance.scan(BAG, user="admin") == {"stockitem": {"pk": 7, "user": "admin"}}
    assert plugin.stock.queries == [{"batch": "SO-T1", "supplier_part__SKU": "C10000000001"}]


def test_bag_without_stock_item_is_left_to_other_plugins(plugin):
    assert plugin.instance.scan(BAG, user="admin") is None


def test_bag_with_several_stock_items_is_an_error(plugin):
    plugin.stock.results = [FakeObject(7), FakeObject(8)]
    result = plugin.instance.scan(BAG, user="admin")
    assert set(result) == {"error"}
    assert "SO-T1" in result["error"] and "C10000000001" in result["error"] and "2" in result["error"]


def test_delivery_note_returns_the_purchase_order(plugin):
    plugin.purchase.results = [FakeObject(3)]
    assert plugin.instance.scan("SO-T1-ZH", user="admin") == {"purchaseorder": {"pk": 3, "user": "admin"}}
    assert plugin.purchase.queries == [{"supplier_reference": "SO-T1"}]


def test_unknown_codes_are_not_looked_up(plugin):
    assert plugin.instance.scan('{"stocklocation": 5}', user="admin") is None
    assert plugin.instance.scan(None, user="admin") is None
    assert plugin.stock.queries == [] and plugin.purchase.queries == []
