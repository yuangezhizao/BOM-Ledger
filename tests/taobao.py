"""合成的淘宝订单 HAR，字段的位置与实际返回相同（docs/superpowers/specs/2026-12-24-taobao-orders-design.md §2.3）。"""

import itertools
import json

_sub_orders = itertools.count(9001)


def item(
    title,
    style="",
    quantity=1,
    price="1.00",
    item_id="900000000001",
    list_price="2.00",
    sku="",
    sub="",
    refund="",
    pic="",
):
    """一行商品；有款式而没有 sku 时没有「加入购物车」，与已下架的商品相同。"""
    # skuId 在「加入购物车」的参数里，是一段 JSON 文本
    cart = {
        "fields": {
            "mtopConfig": {"data": {"add": json.dumps({"items": [{"skuId": int(sku or 0), "itemId": int(item_id)}]})}}
        }
    }
    return sub or str(next(_sub_orders)), {
        "fields": {
            "item": {
                "itemId": item_id,
                "itemUrl": f"https://item.taobao.com/item.htm?id={item_id}&mi_id=SECRET{item_id}",
                "title": title,
                "skuText": style,
                "quantity": str(quantity),
                "priceInfo": {"actualTotalFee": f"￥{price}", "promotion": f"￥{list_price}"},
                "refundStatus": refund,
                "pic": pic,
            }
        },
        "events": {"addBagAgain": [cart]} if sku or not style else {},
    }


def order(
    order_no, status, items, paid, freight="0.00", shop="测试电子", at="2026-04-07 12:00:00", tmall=False, package=None
):
    """一张订单的全部组件；package 为在途订单的（物流公司, 物流单号）。"""
    detail = (
        "//trade.tmall.com/detail/orderDetail.htm?bizOrderId="
        if tmall
        else "//trade.taobao.com/trade/detail/trade_order_detail.htm?biz_order_id="
    )
    page = {
        f"shopInfo_{order_no}": {
            "fields": {
                "createTime": at,
                "shopName": shop,
                "tradeTitle": status,
                "orderDetailUrl": f"{detail}{order_no}",
            }
        },
        f"orderPayment_{order_no}": {
            "fields": {
                "actualFee": {"value": f"￥{paid}"},
                "pcPostFee": {"value": f"￥{freight}"},
                "totalFee": {"value": "￥1,002.00"},
                "discountFee": {"value": "￥3.00"},
            }
        },
        **{f"orderItemInfo_{order_no}_{sub}": component for sub, component in items},
    }
    if package:
        page[f"orderLogistics_{order_no}"] = {
            "fields": {"packagePreview": {"packageViewList": [{"cpName": package[0], "mailNo": package[1]}]}}
        }
    return page


def write_har(path, *orders, jsonp=False):
    """每单一次请求，另有一个无关的请求。"""
    entries = [{"request": {"url": "https://example.test/other"}, "response": {"content": {}}}]
    for page in orders:
        text = json.dumps({"data": {"data": page}}, ensure_ascii=False)
        entries.append(
            {
                "request": {"url": "https://h5api.m.taobao.com/h5/mtop.taobao.order.queryboughtlistv2/1.0/"},
                "response": {"content": {"text": f" mtopjsonp1({text})" if jsonp else text}},
            }
        )
    path.write_text(json.dumps({"log": {"entries": entries}}, ensure_ascii=False), encoding="utf-8")
    return path
