from dataclasses import dataclass

from bom_ledger.inventree_client import Client, InvenTreeError

INBOX, CABINET, BAGS = "待分拣区", "元件柜", "项目袋"
LCSC_SUPPLIER = "立创商城"
COMPONENT_ROOT = "元器件"
# 两个元件柜：(柜, ((列, 抽屉数, 抽屉高 cm), …))，抽屉从上往下编号（spec 2026-12-22 §2.1、Q3）。
CABINET_LAYOUT = (("A", (("L", 18, 4), ("R", 9, 8))), ("B", (("L", 9, 8), ("R", 9, 8))))
SIDES = {"L": "左", "R": "右"}
PLUGIN_SLUG = "bom-ledger-barcodes"
CURRENCY = "CNY"
UPLOAD_LIMIT_MB = 30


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
    """幂等创建 spec §3.2 的库位树、立创商城供应商与「元器件」分类根节点。"""
    return Basics(
        inbox=ensure_location(client, INBOX),
        cabinet=ensure_location(client, CABINET),
        bags=ensure_location(client, BAGS),
        lcsc=ensure_supplier(client, LCSC_SUPPLIER, "https://www.szlcsc.com"),
        component_root=ensure_category(client, COMPONENT_ROOT),
    )


def drawer_specs() -> list[tuple[str, str, str]]:
    """(柜, 抽屉名, 描述)，如 ("A", "A-L01", "左列第 1 抽 · 4 cm")。"""
    return [
        (cabinet, f"{cabinet}-{side}{i:02d}", f"{SIDES[side]}列第 {i} 抽 · {height} cm")
        for cabinet, columns in CABINET_LAYOUT
        for side, count, height in columns
        for i in range(1, count + 1)
    ]


def ensure_drawers(client: Client, cabinet_root: int) -> tuple[int, int, int]:
    """幂等创建元件柜下的柜与抽屉，返回 (抽屉总数, 新建数, 移回数)；已有抽屉的描述不改。

    抽屉按名称在全部库位中查找：App 的「扫描库存项」中扫到另一个抽屉的标签时，会把那个抽屉挪成当前库位的子库位，
    这里把它移回原来的柜下，而不是再建一个同名的抽屉。
    """
    cabinets = {cabinet: ensure_location(client, cabinet, cabinet_root) for cabinet, _ in CABINET_LAYOUT}
    specs = drawer_specs()
    names = {name for _, name, _ in specs}
    found: dict[str, list[dict]] = {}
    for loc in client.list("stock/location/"):
        if loc["name"] in names:
            found.setdefault(loc["name"], []).append(loc)
    # 先检查完重名再写入，报错时不留下写了一半的抽屉
    for name, locs in found.items():
        if len(locs) > 1:
            raise InvenTreeError(
                f"InvenTree 中有 {len(locs)} 个名为 {name} 的库位：{'、'.join(loc.get('pathstring', name) for loc in locs)}；删掉多余的再运行"
            )
    created = moved = 0
    for cabinet, name, description in specs:
        locs = found.get(name, [])
        if not locs:
            client.post("stock/location/", {"name": name, "parent": cabinets[cabinet], "description": description})
            created += 1
        elif locs[0].get("parent") != cabinets[cabinet]:
            client.patch(f"stock/location/{locs[0]['pk']}/", {"parent": cabinets[cabinet]})
            moved += 1
    return len(specs), created, moved


def ensure_plugin(client: Client) -> bool:
    """启用条码插件，返回本次是否启用；插件文件不在实例中时报错。"""
    plugin = next((p for p in client.list("plugins/") if p.get("key") == PLUGIN_SLUG), None)
    if plugin is None:
        raise InvenTreeError(
            f"InvenTree 中没有条码插件 {PLUGIN_SLUG}；先在实例所在的机器上运行 bash scripts/inventree-plugin.sh <实例目录>"
        )
    if plugin.get("active"):
        return False
    client.patch(f"plugins/{PLUGIN_SLUG}/activate/", {"active": True})
    return True


def ensure_currency(client: Client) -> bool:
    """把默认货币设为人民币，返回本次是否改动。InvenTree 默认为美元，零件的价格会从人民币换算成美元显示。

    改动后 InvenTree 立即更新汇率，已有零件的价格由后台分批重算，每次最多 250 种；空实例上先设好再导入就不必重算。
    """
    path = "settings/global/INVENTREE_DEFAULT_CURRENCY/"
    if client.get(path)["value"] == CURRENCY:
        return False
    client.patch(path, {"value": CURRENCY})
    return True


def ensure_upload_limit(client: Client) -> int:
    """单个文件的上限至少 30 MB，返回现在的值；默认 10 MB，彩色丝印的 PCB 仿真图传不上去。已经更高时不改。"""
    path = "settings/global/INVENTREE_UPLOAD_MAX_SIZE/"
    limit = int(client.get(path)["value"])
    if limit < UPLOAD_LIMIT_MB:
        client.patch(path, {"value": UPLOAD_LIMIT_MB})
    return max(limit, UPLOAD_LIMIT_MB)


def keep_depleted_stock(client: Client) -> int:
    """库存归零时不删库存项：改全局默认值，并把已有库存项逐条改掉，返回改动的库存项数（spec 2026-12-22 Q7）。

    InvenTree 1.8.0 的库存列表仍不能按 delete_on_deplete 过滤，只能全部列出后逐条检查。
    """
    if client.get("settings/global/STOCK_DELETE_DEPLETED_DEFAULT/")["value"] is not False:
        client.patch("settings/global/STOCK_DELETE_DEPLETED_DEFAULT/", {"value": False})
    changed = 0
    for item in client.list("stock/"):
        if item.get("delete_on_deplete"):
            client.patch(f"stock/{item['pk']}/", {"delete_on_deplete": False})
            changed += 1
    return changed
