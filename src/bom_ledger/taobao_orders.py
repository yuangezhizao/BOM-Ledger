"""解析淘宝的订单：在网页上「导出订单」时，浏览器记录下的 HAR（docs/superpowers/specs/2026-12-24-taobao-orders-design.md §2.3）。

不读导出的 .xlsx：其中没有退款状态、skuId 与平台，照它入账会出错。
"""

import base64
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

SUCCESS, SHIPPED, PAID = "交易成功", "卖家已发货", "买家已付款"
CLOSED = ("交易关闭", "超时未付款，订单已关闭")
IN_TRANSIT = (PAID, SHIPPED)
TOP_UP = "充值成功"
REFUNDED = "退款成功"
TAOBAO, TMALL = "淘宝", "天猫"
ITEM_HOSTS = {TAOBAO: "item.taobao.com", TMALL: "detail.tmall.com"}
_PROGRESS = {PAID: 1, SHIPPED: 2, SUCCESS: 3, TOP_UP: 3, **dict.fromkeys(CLOSED, 3)}
# 不认识的状态排在最前，不会被同一订单的其他记录盖掉，留给导入时报错
_UNKNOWN = 4


@dataclass(frozen=True)
class TaobaoLine:
    item_id: str
    style: str
    """型号款式；没有款式时为空。"""
    title: str
    link: str
    quantity: int
    price: Decimal
    """商品金额：优惠后的单件价格，四舍五入到分。"""
    sku_id: str = ""
    """款式的编号；没有款式，或商品已下架、网页上没有「加入购物车」时为空。"""
    sub_order_no: str = ""
    list_price: str = ""
    """优惠前的单价。"""
    refund: str = ""
    picture: str = ""
    """商品图原图的地址；没有时为空。"""

    @property
    def key(self) -> tuple[str, str]:
        return self.item_id, self.style


@dataclass(frozen=True)
class TaobaoOrder:
    order_no: str
    ordered_at: str
    status: str
    shop: str
    paid: Decimal
    freight: Decimal
    lines: tuple[TaobaoLine, ...]
    courier: str = ""
    tracking_no: str = ""
    platform: str = ""
    """淘宝或天猫，从订单详情的地址区分。"""
    link: str = ""
    total: str = ""
    discount: str = ""


def read_har(path: Path) -> list[TaobaoOrder]:
    """每页订单是一次 queryboughtlist 请求；同一订单出现多次时取进度最高的一次。"""
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8"))["log"]["entries"]
        pages = [_page(entry) for entry in entries if "queryboughtlist" in entry["request"]["url"].lower()]
        components = [dict(page["data"]["data"]) for page in pages]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{path}：不是含订单列表的 HAR（{type(exc).__name__}: {exc}）") from None
    if not components:
        raise ValueError(f"{path}：HAR 中没有订单列表的请求 queryboughtlist")
    orders: dict[str, TaobaoOrder] = {}
    for page in components:
        known = {key.split("_")[1] for key in page if key.startswith("shopInfo_")}
        for key, value in page.items():
            if key.startswith(("orderPayment_", "orderItemInfo_")) and key.split("_")[1] not in known:
                raise ValueError(f"{path}：订单 {key.split('_')[1]} 缺少 shopInfo，淘宝的接口可能改版了")
            if key.startswith("shopInfo_"):
                order_no = key.split("_")[1]
                try:
                    _keep_furthest(orders, _order(path, order_no, value["fields"], page))
                except (KeyError, TypeError, AttributeError) as exc:
                    raise ValueError(
                        f"{path}：订单 {order_no} 的字段与预期不同，淘宝的接口可能改版了（{type(exc).__name__}: {exc}）"
                    ) from None
    if not orders:
        raise ValueError(f"{path}：没有读到订单；导出时订单列表为空，或淘宝的接口改版了")
    return list(orders.values())


def read_hars(paths: list[Path]) -> list[TaobaoOrder]:
    """合并多份 HAR；同一订单取进度更高的一份，进度相同时取后读的，旧记录因此不会让订单回退。"""
    merged: dict[str, TaobaoOrder] = {}
    for path in paths:
        for order in read_har(path):
            _keep_furthest(merged, order)
    return list(merged.values())


def _keep_furthest(orders: dict[str, TaobaoOrder], order: TaobaoOrder) -> None:
    old = orders.get(order.order_no)
    if old is None or _PROGRESS.get(order.status, _UNKNOWN) >= _PROGRESS.get(old.status, _UNKNOWN):
        orders[order.order_no] = order


def _page(entry: dict) -> dict:
    content = entry["response"]["content"]
    text = content.get("text", "")
    if content.get("encoding") == "base64":
        text = base64.b64decode(text).decode()
    # dataType=jsonp 时外面包着回调函数
    wrapped = re.fullmatch(r"\s*\w+\((.*)\)\s*;?\s*", text, re.DOTALL)
    return json.loads(wrapped[1] if wrapped else text)


def _order(path: Path, order_no: str, shop: dict, page: dict) -> TaobaoOrder:
    pay = page[f"orderPayment_{order_no}"]["fields"]
    where = f"{path}：订单 {order_no} "
    if not (
        isinstance(shop["createTime"], str)
        and shop["createTime"]
        and isinstance(shop["tradeTitle"], str)
        and shop["tradeTitle"]
    ):
        raise ValueError(f"{where}没有下单时间或状态，淘宝的接口可能改版了")
    logistics = page.get(f"orderLogistics_{order_no}") or {}
    packages = ((logistics.get("fields") or {}).get("packagePreview") or {}).get("packageViewList") or [{}]
    link = shop.get("orderDetailUrl") or ""
    link = f"https:{link}" if link.startswith("//") else link
    platform = TMALL if "tmall.com" in link else TAOBAO
    lines = tuple(
        _line(path, order_no, key.split("_")[2], platform, component["fields"]["item"], component)
        for key, component in page.items()
        if key.startswith(f"orderItemInfo_{order_no}_")
    )
    if not lines:
        raise ValueError(f"{where}没有商品")
    return TaobaoOrder(
        order_no=order_no,
        ordered_at=shop["createTime"],
        status=shop["tradeTitle"],
        shop=_text(shop["shopName"]),
        paid=_money(where, "实付金额", pay["actualFee"]["value"]),
        freight=_money(where, "运费", pay["pcPostFee"]["value"]),
        lines=lines,
        courier=packages[0].get("cpName") or "",
        tracking_no=packages[0].get("mailNo") or "",
        platform=platform,
        link=link,
        total=_yuan(pay.get("totalFee")),
        discount=_yuan(pay.get("discountFee")),
    )


def _line(path: Path, order_no: str, sub_order_no: str, platform: str, item: dict, component: dict) -> TaobaoLine:
    where = f"{path}：订单 {order_no} 的商品「{item['title']}」"
    prices = item["priceInfo"]
    item_id = item_id_of(item["itemUrl"])
    if item_id is None:
        raise ValueError(f"{where}的商品链接中没有商品 ID")
    if not str(item["quantity"]).isdigit() or int(item["quantity"]) == 0:
        raise ValueError(f"{where}的商品数量「{item['quantity']}」不是正整数")
    # skuId 只出现在「加入购物车」的参数中；没有款式的商品是 0
    sku = re.search(r'skuId\\*":\s*\\*"?([1-9]\d*)', json.dumps(component))
    # 天猫的商品在返回中也写 item.taobao.com
    link = item["itemUrl"].replace("item.taobao.com", ITEM_HOSTS[platform]) + (f"&skuId={sku[1]}" if sku else "")
    return TaobaoLine(
        item_id=item_id,
        style=_text(item.get("skuText")),
        title=_text(item["title"]),
        link=link,
        quantity=int(item["quantity"]),
        price=_money(where, "商品金额", prices.get("actualTotalFee") or prices["promotion"]),
        sku_id=sku[1] if sku else "",
        sub_order_no=sub_order_no,
        list_price=_yuan({"value": prices["promotion"]}),
        refund=item.get("refundStatus") or "",
        picture=_picture(item.get("pic")),
    )


def _picture(url: str | None) -> str:
    """返回中多是缩略图，去掉「_200x200.jpg」即为原图；地址常省略协议。"""
    url = re.sub(r"_\d+x\d+\.\w+$", "", url or "")
    return f"https:{url}" if url.startswith("//") else url


def _yuan(fee: dict | None) -> str:
    return ((fee or {}).get("value") or "").lstrip("￥¥").replace(",", "")


def item_id_of(link: str) -> str | None:
    match = re.search(r"[?&]id=(\d+)", link)
    return match[1] if match else None


def sku_id_of(link: str) -> str:
    match = re.search(r"[?&]skuId=(\d+)", link)
    return match[1] if match else ""


def _money(where: str, name: str, text: str) -> Decimal:
    try:
        value = Decimal(text.lstrip("￥¥").replace(",", ""))
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or value < 0:
        raise ValueError(f"{where}的{name}「{text}」不是非负的金额")
    return value


def _text(value) -> str:
    """款式中有制表符与连续空格，统一成一个空格，与对应表中存的一致。"""
    return " ".join(str(value or "").split())
