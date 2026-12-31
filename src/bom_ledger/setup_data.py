from dataclasses import dataclass

from bom_ledger.inventree_client import Client, InvenTreeError

INBOX, CABINET, BAGS = "待分拣区", "元件柜", "项目袋"
LCSC_SUPPLIER = "立创商城"
COMPONENT_ROOT = "元器件"
# 两个元件柜：(柜, ((列, 抽屉数, 抽屉高 cm), …))，抽屉从上往下编号（spec 2026-12-22 §2.1、Q3）。
CABINET_LAYOUT = (("A", (("L", 18, 4), ("R", 9, 8))), ("B", (("L", 9, 8), ("R", 9, 8))))
SIDES = {"L": "左", "R": "右"}
BARCODES_SLUG = "bom-ledger-barcodes"
STOCK_HISTORY_SLUG = "bom-ledger-stock-history"
PLUGINS = (BARCODES_SLUG, STOCK_HISTORY_SLUG)
UPLOAD_LIMIT_MB = 30


@dataclass(frozen=True)
class Setting:
    key: str
    value: bool | int | str
    name: str


# 固化的系统设置：在网页上改了，再运行 setup 时会改回；不在表中的不动。只放已经稳定的，各项的作用见 docs/settings.md §1。
SETTINGS = (
    # 默认为美元。空实例上先设好再导入，否则已有零件的价格要由后台分批重算，每次最多 250 种。
    Setting("INVENTREE_DEFAULT_CURRENCY", "CNY", "默认货币"),
    Setting("STOCK_DELETE_DEPLETED_DEFAULT", False, "归零时删除库存项"),
    Setting("REPORT_ENABLE", True, "启用报告"),
    Setting("BARCODE_STORE_RESULTS", True, "存储条形码结果"),
    # 默认 100 条，盘点时很快就被挤掉。
    Setting("BARCODE_RESULTS_MAX_NUM", 5000, "扫码记录条数"),
    # 0 为关掉自带的自动记录，它给全部零件各记一条；由库存历史插件代替，插件要用定时任务。
    # 要在打开库存历史之前：两次写入之间断开时，自带的每日任务会给全部零件各记一条。
    Setting("STOCKTAKE_AUTO_DAYS", 0, "自动盘点周期"),
    Setting("STOCKTAKE_ENABLE", True, "库存历史"),
    Setting("ENABLE_PLUGINS_SCHEDULE", True, "插件的定时任务"),
    Setting("REGIONAL_LOCALE", "zh-Hans-CN", "地区格式"),
)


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


def check_timezone(client: Client) -> None:
    """时区没有写在实例的 .env 中时报错。它是启动配置，接口改不了，也只给出来源、不给出值。

    漏设时没有任何提示，而北京时间 0–8 点的盘点日期与库存历史会记成前一天，事后改不了（spec 2026-12-30 §2.10）。
    """
    if not any(c["key"] == "INVENTREE_TIMEZONE" and c["source"] == "env" for c in client.list("admin/config/")):
        raise InvenTreeError(
            "InvenTree 没有设时区，日期会按 UTC 记；在实例目录的 .env 中加一行 INVENTREE_TIMEZONE=Asia/Shanghai，"
            "运行 docker compose up -d 后再试"
        )


def check_plugins(client: Client) -> dict[str, bool]:
    """本仓库的插件是否已启用；插件文件不在实例中时报错。

    要在改设置之前调用：SETTINGS 会关掉自带的自动记录，插件没有装好时库存历史就没有人记了。
    """
    # 文件不在时，列表中仍有以前的记录，is_installed 为否：从备份恢复到新实例时就是这样。
    active = {p["key"]: bool(p.get("active")) for p in client.list("plugins/") if p.get("is_installed")}
    if missing := [slug for slug in PLUGINS if slug not in active]:
        raise InvenTreeError(
            f"InvenTree 中没有插件 {'、'.join(missing)}；先在实例所在的机器上运行 bash scripts/inventree-plugin.sh <实例目录>"
        )
    return {slug: active[slug] for slug in PLUGINS}


def ensure_plugins(client: Client) -> None:
    """启用本仓库的插件；缺任何一个时报错，一个都不启用。"""
    for slug, active in check_plugins(client).items():
        if not active:
            client.patch(f"plugins/{slug}/activate/", {"active": True})


def _show(value) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    return str(value) or "空"


def ensure_settings(client: Client) -> list[str]:
    """把 SETTINGS 中的设置改成固化的值，返回改动的说明，如「启用报告 否 → 是」。"""
    changed = []
    for setting in SETTINGS:
        path = f"settings/global/{setting.key}/"
        current = client.get(path)["value"]
        if current != setting.value:
            client.patch(path, {"value": setting.value})
            changed.append(f"{setting.name} {_show(current)} → {_show(setting.value)}")
    return changed


def ensure_upload_limit(client: Client) -> int:
    """单个文件的上限至少 30 MB，返回现在的值；默认 10 MB，彩色丝印的 PCB 仿真图传不上去。已经更高时不改。"""
    path = "settings/global/INVENTREE_UPLOAD_MAX_SIZE/"
    limit = int(client.get(path)["value"])
    if limit < UPLOAD_LIMIT_MB:
        client.patch(path, {"value": UPLOAD_LIMIT_MB})
    return max(limit, UPLOAD_LIMIT_MB)


def keep_depleted_stock(client: Client) -> int:
    """已有的库存项归零时也不删：逐条改掉，返回改动的库存项数（spec 2026-12-22 Q7）。新库存项的默认值在 SETTINGS 中。

    InvenTree 1.8.0 的库存列表仍不能按 delete_on_deplete 过滤，只能全部列出后逐条检查。
    """
    changed = 0
    for item in client.list("stock/"):
        if item.get("delete_on_deplete"):
            client.patch(f"stock/{item['pk']}/", {"delete_on_deplete": False})
            changed += 1
    return changed
