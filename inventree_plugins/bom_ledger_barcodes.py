"""BOM-Ledger 的 InvenTree 条码插件：立创袋子的二维码解析为库存项，立创送货单的一维码解析为采购单。

在 InvenTree 进程中运行，不是 bom_ledger 包的一部分。由 scripts/inventree-plugin.sh 复制到实例数据目录的 plugins/，
由 bom-ledger setup 启用（docs/superpowers/specs/2026-12-22-stocktake-locations-design.md §3.3）。
"""

import re

from plugin import InvenTreePlugin
from plugin.mixins import BarcodeMixin

# 立创袋码：花括号包着的「键:值」列表，如 {pbn:PICK…,on:SO…,pc:C7503518,qty:100,mc:null,…}（spec §2.2）。
LCSC_BAG = re.compile(r"^\{[^{}:,]+:[^{}:,]*(?:,[^{}:,]+:[^{}:,]*)*\}$")
# 送货单：订单编号加发货仓后缀，如 SO…-ZH（spec §2.10）。
DELIVERY_NOTE = re.compile(r"^(SO\S+)-[A-Z]+$")


def parse_lcsc_bag(data) -> tuple[str, str] | None:
    """返回 (订单编号, C 编号)；不是立创袋码或缺这两项时返回 None。"""
    data = data.strip() if isinstance(data, str) else ""
    if not LCSC_BAG.match(data):
        return None
    fields = dict(pair.split(":", 1) for pair in data[1:-1].split(","))
    order, sku = fields.get("on", ""), fields.get("pc", "")
    return (order, sku) if order and sku else None


def parse_delivery_note(data) -> str | None:
    """返回去掉发货仓后缀的订单编号；不是送货单码时返回 None。"""
    match = DELIVERY_NOTE.match(data.strip()) if isinstance(data, str) else None
    return match.group(1) if match else None


class BomLedgerBarcodes(BarcodeMixin, InvenTreePlugin):
    NAME = "BomLedgerBarcodes"
    SLUG = "bom-ledger-barcodes"
    TITLE = "BOM-Ledger：立创袋码与送货单"
    DESCRIPTION = "扫立创袋子打开对应的库存，扫立创送货单打开对应的采购单"
    VERSION = "1.0.0"
    AUTHOR = "BOM-Ledger"

    def scan(self, barcode_data, user=None, **kwargs):
        """恰好一个匹配时返回该对象；没有匹配或不认识的码返回 None，交给其他插件；多于一个时返回 error。"""
        if bag := parse_lcsc_bag(barcode_data):
            from stock.models import StockItem

            order, sku = bag
            return self._one(
                StockItem, StockItem.objects.filter(batch=order, supplier_part__SKU=sku), user, f"订单 {order} 的 {sku}"
            )
        if order := parse_delivery_note(barcode_data):
            from order.models import PurchaseOrder

            return self._one(
                PurchaseOrder, PurchaseOrder.objects.filter(supplier_reference=order), user, f"订单 {order}"
            )
        return None

    @staticmethod
    def _one(model, items, user, what):
        count = items.count()
        if count == 0:
            return None
        if count > 1:
            return {"error": f"{what} 对应 {count} 条记录，无法确定是哪一条"}
        return {model.barcode_model_type(): items.first().format_matched_response(user)}
