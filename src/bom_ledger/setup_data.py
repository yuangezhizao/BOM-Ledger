from dataclasses import dataclass

from bom_ledger.inventree_client import Client

INBOX, CABINET, BAGS = "待分拣区", "元件柜", "项目袋"
LCSC_SUPPLIER = "立创商城"
COMPONENT_ROOT = "元件"


@dataclass(frozen=True)
class Basics:
    inbox: int
    cabinet: int
    bags: int
    lcsc: int
    component_root: int


def ensure_location(client: Client, name: str, parent: int | None = None) -> int:
    for loc in client.list("stock/location/", name=name):
        if loc["name"] == name and loc.get("parent") == parent:
            return loc["pk"]
    return client.post("stock/location/", {"name": name, "parent": parent})["pk"]


def ensure_category(client: Client, name: str, parent: int | None = None) -> int:
    for cat in client.list("part/category/", name=name):
        if cat["name"] == name and cat.get("parent") == parent:
            return cat["pk"]
    return client.post("part/category/", {"name": name, "parent": parent})["pk"]


def ensure_supplier(client: Client, name: str, website: str = "") -> int:
    found = client.find_one("company/", "name", name, is_supplier=True)
    if found:
        return found["pk"]
    return client.post("company/", {"name": name, "is_supplier": True, "currency": "CNY", "website": website})["pk"]


def ensure_basics(client: Client) -> Basics:
    """幂等创建 spec §3.2 的库位树、立创商城供应商与元件分类根节点。"""
    return Basics(
        inbox=ensure_location(client, INBOX),
        cabinet=ensure_location(client, CABINET),
        bags=ensure_location(client, BAGS),
        lcsc=ensure_supplier(client, LCSC_SUPPLIER, "https://www.szlcsc.com"),
        component_root=ensure_category(client, COMPONENT_ROOT),
    )
