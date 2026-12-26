"""给 InvenTree 中没有图的零件上传商品图（docs/superpowers/specs/2026-12-27-product-images-design.md §3.2）。"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from bom_ledger.image_sources import Unavailable
from bom_ledger.inventree_client import Client
from bom_ledger.setup_data import LCSC_SUPPLIER
from bom_ledger.taobao_orders import TAOBAO, TMALL

C_CODE = re.compile(r"C\d+")
Source = Callable[[str], Path | None]


@dataclass
class ImageSyncResult:
    uploaded: int = 0
    missing: list[str] = field(default_factory=list)
    """各来源都明确没有图的编号。"""
    failed: list[str] = field(default_factory=list)
    """这次没取到、下次再试的编号。"""


@dataclass(frozen=True)
class _Wanted:
    pk: int
    code: str
    lcsc: str | None
    taobao: tuple[str, ...]
    """淘宝、天猫供应商零件的 SKU，最早购买的在前。"""


def sync_images(
    client: Client, lcsc: Source, taobao: Source, progress: Callable[[int, int], None] = lambda done, total: None
) -> ImageSyncResult:
    """幂等补图，不改已有的图；自己建的、既没有 C 编号也没在淘宝买过的零件不处理。"""
    result = ImageSyncResult()
    wanted = _wanted(client)
    for done, part in enumerate(wanted, 1):
        try:
            found = _find(part, lcsc, taobao)
        except Unavailable:
            result.failed.append(part.code)
        else:
            if found is None:
                result.missing.append(part.code)
            # 首次运行要一个多小时，其间作者可能在 App 中拍了图
            elif not client.get(f"part/{part.pk}/")["image"]:
                name, path = found
                client.upload(f"part/{part.pk}/", "image", name, path.read_bytes())
                result.uploaded += 1
        progress(done, len(wanted))
    return result


def _find(part: _Wanted, lcsc: Source, taobao: Source) -> tuple[str, Path] | None:
    """返回存在 InvenTree 中的文件名与图片：编号加来源，如 C1_szlcsc.jpg、TB-1_taobao.jpg。立创的沿用本机的名称。

    没取到时抛出 Unavailable，不改用后面的来源：已有的图不再覆盖，用了就换不回来。
    """
    if part.lcsc and (path := lcsc(part.lcsc)):
        return path.name, path
    path = next((path for sku in part.taobao if (path := taobao(sku))), None)
    return (f"{part.code}_taobao{path.suffix}", path) if path else None


def _wanted(client: Client) -> list[_Wanted]:
    names = {company["pk"]: company["name"] for company in client.list("company/")}
    lcsc: dict[int, str] = {}
    taobao: dict[int, list[dict]] = {}
    for sp in client.list("company/part/"):
        name = names.get(sp["supplier"])
        if name == LCSC_SUPPLIER and C_CODE.fullmatch(sp["SKU"]):
            lcsc.setdefault(sp["part"], sp["SKU"])
        elif name in (TAOBAO, TMALL):
            taobao.setdefault(sp["part"], []).append(sp)
    bought = _first_purchases(client)
    wanted = []
    for part in client.list("part/"):
        if part["image"]:
            continue
        ipn = part["IPN"] or ""
        # IPN 可以在 InvenTree 中修改，所以先看立创的供应商零件（PR1 spec Q6）
        code = lcsc.get(part["pk"]) or (ipn if C_CODE.fullmatch(ipn) else None)
        products = sorted(taobao.get(part["pk"], []), key=lambda sp: (bought.get(sp["pk"], ("9999", "")), sp["pk"]))
        if code or products:
            skus = tuple(sp["SKU"] for sp in products)
            wanted.append(_Wanted(part["pk"], code or ipn or str(part["pk"]), code, skus))
    return wanted


def _first_purchases(client: Client) -> dict[int, tuple[str, str]]:
    """供应商零件到最早一次购买的（日期, 下单时间）；下单时间由导入写在采购单的描述中。"""
    # 两份列表不是同一时刻的：其间新建或删去的采购单对不上，跳过，下次运行再算
    lines = client.list("order/po-line/")
    ordered = {po["pk"]: (po["start_date"] or "9999", po["description"] or "") for po in client.list("order/po/")}
    first: dict[int, tuple[str, str]] = {}
    for line in lines:
        if (when := ordered.get(line["order"])) is None:
            continue
        first[line["part"]] = min(when, first.get(line["part"], when))
    return first
