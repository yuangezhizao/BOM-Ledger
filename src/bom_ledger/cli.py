from pathlib import Path

import click

from bom_ledger import __version__
from bom_ledger.accounts import IMPORTER, ensure_accounts
from bom_ledger.archive import archive_orders
from bom_ledger.boards import read_boards
from bom_ledger.bom_archive import archive_bom
from bom_ledger.bom_sheet import prepare_bom
from bom_ledger.config import ConfigError, load_settings
from bom_ledger.eda_search import EdaSearch
from bom_ledger.image_sources import LcscImages, TaobaoImages
from bom_ledger.image_sync import sync_images
from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.labels import Label, ascii_note, render
from bom_ledger.lcsc_orders import read_order_files
from bom_ledger.orders_sync import sync_orders
from bom_ledger.setup_data import (
    CABINET,
    CURRENCY,
    drawer_specs,
    ensure_basics,
    ensure_currency,
    ensure_drawers,
    ensure_plugin,
    ensure_upload_limit,
    keep_depleted_stock,
)
from bom_ledger.taobao_archive import archive_taobao
from bom_ledger.taobao_map import read_map, update_map
from bom_ledger.taobao_orders import read_hars
from bom_ledger.taobao_sync import sync_taobao


def _client() -> Client:
    s = load_settings()
    return Client.connect(s.inventree_host, s.inventree_token)


class _Group(click.Group):
    """配置、InvenTree 与文件格式的错误输出一行提示，不打印 traceback。"""

    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except (ConfigError, InvenTreeError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc


@click.group(cls=_Group)
@click.version_option(__version__, prog_name="bom-ledger")
def main():
    """OSHWHub 复刻项目的物料台账：立创商城与淘宝订单 → InvenTree。"""


@main.command()
def setup():
    """创建库位树与元件柜抽屉、立创商城供应商与零件分类，启用条码插件，库存归零不删，默认货币设为人民币，上传上限调到 30 MB（可重复执行）。"""
    client = _client()
    b = ensure_basics(client)
    click.echo(f"待分拣区={b.inbox} 元件柜={b.cabinet} 项目袋={b.bags} 立创商城={b.lcsc}")
    drawers, created, moved = ensure_drawers(client, b.cabinet)
    ensure_plugin(client)
    changed = keep_depleted_stock(client)
    ensure_currency(client)
    limit = ensure_upload_limit(client)
    click.echo(
        f"抽屉 {drawers}（新建 {created}，移回 {moved}），条码插件已启用，归零不删 改动库存项 {changed}，"
        f"默认货币 {CURRENCY}，单个文件最大 {limit} MB"
    )


@main.command()
@click.option("--user", required=True, help="自己在 App 与网页中用的账号，建为超级管理员；不存在时新建。")
@click.option("--new-token", is_flag=True, help=f"为 {IMPORTER} 再生成一个令牌，旧令牌仍有效。")
def accounts(user, new_token):
    """建自己用的与导入用的两个账号并授权，生成导入用的令牌（可重复执行，用超级管理员的令牌运行）。"""
    r = ensure_accounts(_client(), user, new_token)
    click.echo(f"账号 {user}（超级管理员）与 {IMPORTER} 已就绪，改动 {r.changed}")
    if r.token:
        click.echo(f"{IMPORTER} 的令牌，只显示这一次：{r.token}")


@main.command("import-orders")
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
def import_orders(files):
    """导入立创商城「导出物料明细」文件（可一次传多个季度）。"""
    lines = read_order_files(list(files))
    client = _client()
    r = sync_orders(client, ensure_basics(client), lines)
    click.echo(
        f"订单行 {r.lines}，新建零件 {r.parts_created}，新建采购单 {r.orders_created}，收货 {r.orders_received}，"
        f"更新状态 {r.states_updated}，取消 {r.orders_cancelled}，写入参数 {r.parameters_written}，写入运费 {r.freight_written}"
    )
    if r.orders_changed:
        click.echo(f"改了 {r.orders_changed} 张在途采购单的商品行，与本次导出一致")


@main.command("archive-orders")
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--out", required=True, type=click.Path(file_okay=False, path_type=Path), help="归档目录，如仓库中的 lcsc/。"
)
def archive_orders_command(files, out):
    """把已签收的订单去掉个人信息后写成 CSV，每张订单一个文件（不连接 InvenTree）。"""
    r = archive_orders(read_order_files(list(files)), out)
    click.echo(f"已签收订单 {r.written + r.unchanged}，新写入 {r.written}，已存在且相同 {r.unchanged}")


_HARS = click.argument("files", nargs=-1, required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))


@main.command("match-taobao")
@_HARS
@click.option(
    "--map",
    "map_path",
    required=True,
    type=click.Path(dir_okay=False, path_type=Path),
    help="对应表 CSV，不存在时新建；含私人商品，不要放进仓库。",
)
@click.option(
    "--cache",
    default=Path.home() / ".cache/bom-ledger/eda.json",
    type=click.Path(dir_okay=False, path_type=Path),
    help="查询结果的缓存。",
)
def match_taobao(files, map_path, cache):
    """读取淘宝订单的 HAR，更新「淘宝商品 → 编号」的对应表，查立创编号作候选（不连接 InvenTree）。"""
    r = update_map(map_path, read_hars(list(files)), EdaSearch(cache))
    click.echo(f"商品 {r.total} 种，新增 {r.added}，还没核对完 {r.pending}")


_MAP = click.option(
    "--map",
    "map_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="核对过的对应表 CSV。",
)


@main.command("import-taobao")
@_HARS
@_MAP
@click.option("--account", required=True, help="这些 HAR 所属的淘宝账号，写进采购单参数「淘宝账号」。")
def import_taobao(files, map_path, account):
    """按对应表导入一个淘宝账号的订单；还有商品没核对完的订单不导入。"""
    orders, rows = read_hars(list(files)), read_map(map_path)
    client = _client()
    r = sync_taobao(client, ensure_basics(client), orders, rows, account)
    click.echo(
        f"订单行 {r.lines}，新建零件 {r.parts_created}，新建采购单 {r.orders_created}，收货 {r.orders_received}，"
        f"更新状态 {r.states_updated}，取消 {r.orders_cancelled}，写入参数 {r.parameters_written}，写入运费 {r.freight_written}"
    )
    if r.orders_changed:
        click.echo(f"改了 {r.orders_changed} 张在途采购单的商品行，与本次导出和对应表一致")
    if r.pending_orders:
        click.echo(f"没有导入 {r.pending_orders} 单：其中 {len(r.pending_products)} 种商品在对应表中还没核对完")


@main.command("archive-taobao")
@_HARS
@_MAP
@click.option(
    "--account",
    required=True,
    type=click.IntRange(min=1),
    help="账号的编号，归档写进 account-<编号>.csv；归档是公开的，不用昵称。",
)
@click.option(
    "--out", required=True, type=click.Path(file_okay=False, path_type=Path), help="归档目录，如仓库中的 taobao/。"
)
def archive_taobao_command(files, map_path, account, out):
    """把一个账号交易成功且核对完的淘宝订单写进 CSV，只含入账的商品（不连接 InvenTree）。"""
    r = archive_taobao(read_hars(list(files)), read_map(map_path), str(account), out)
    click.echo(f"已归档订单 {r.written + r.unchanged}，新写入 {r.written}，已存在且相同 {r.unchanged}")


def _show_progress(done: int, total: int) -> None:
    if done % 50 == 0 or done == total:
        click.echo(f"已处理 {done}/{total}", err=True)


@main.command("import-images")
@click.argument("files", nargs=-1, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--images",
    required=True,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="图片目录，下载的图存在其中的 lcsc/images/ 与 taobao/images/；不要放进仓库。",
)
def import_images(files, images):
    """给没有图的零件补上立创与淘宝的商品图，不改已有的图（可重复执行）；给出淘宝订单的 HAR 时，也下载新商品的图。"""
    lines = [line for order in read_hars(list(files)) for line in order.lines]
    sources = LcscImages(images / "lcsc/images"), TaobaoImages(images / "taobao/images", lines)
    r = sync_images(_client(), *sources, _show_progress)
    click.echo(f"上传图片 {r.uploaded}，没有图 {len(r.missing)}，没取到 {len(r.failed)}")
    if r.missing:
        click.echo(f"没有图，可以在 App 中补拍：{'、'.join(r.missing)}")
    if r.failed:
        click.echo(f"没取到，再运行一次：{'、'.join(r.failed)}")


_FILE = click.Path(exists=True, dir_okay=False, path_type=Path)


@main.command("prepare-bom")
@click.argument("raw", type=_FILE)
@click.option("--out", required=True, type=click.Path(dir_okay=False, path_type=Path), help="整理表，已存在时不覆盖。")
@click.option("--from", "old", type=_FILE, help="以前的整理表，按位号带回其中填过的内容。")
def prepare_bom_command(raw, out, old):
    """由嘉立创 EDA 导出的 BOM 生成整理表，加上「选用」「备注」两列供填写（不连接 InvenTree）。"""
    r = prepare_bom(raw, out, old)
    click.echo(f"整理表 {r.rows} 行，带回 {r.carried} 行")
    if r.lost:
        click.echo("没有带回来，要重新确认：")
        for text in r.lost:
            click.echo(f"  {text}")


_BOARDS = click.option("--boards", default=Path("bom/boards.csv"), type=_FILE, help="板子的索引，默认 bom/boards.csv。")


@main.command("archive-bom")
@click.argument("files", nargs=-1, required=True, type=_FILE)
@_BOARDS
@click.option(
    "--out", default=Path("bom"), type=click.Path(file_okay=False, path_type=Path), help="归档目录，默认 bom/。"
)
def archive_bom_command(files, boards, out):
    """把下过单的板的原始导出转成 CSV，每块板一个文件（不连接 InvenTree）。"""
    r = archive_bom(list(files), read_boards(boards), out)
    click.echo(f"归档 {r.written + r.unchanged} 份，新写入或改动 {r.written}，相同 {r.unchanged}")


def _label(loc: dict) -> Label:
    return Label(loc["pk"], loc["name"], ascii_note(loc.get("description")))


def _drawer_labels(client: Client) -> dict[str, list[Label]]:
    """元件柜的全部抽屉，按列分组：{"A-L": [...], ...}。

    与 setup 一样按名称在全部库位中查找：抽屉缺失、重名或不在它的柜下时报错，不静默选中其中一个，
    否则批量打出的标签会指向错误的库位。
    """
    root = next((loc for loc in client.list("stock/location/", name=CABINET) if loc.get("parent") is None), None)
    if root is None:
        raise ValueError(f"InvenTree 中没有库位「{CABINET}」；先运行 bom-ledger setup")
    cabinets = {loc["name"]: loc["pk"] for loc in client.list("stock/location/", parent=root["pk"])}
    specs = drawer_specs()
    names = {name for _, name, _ in specs}
    found: dict[str, list[dict]] = {}
    for loc in client.list("stock/location/"):
        if loc["name"] in names:
            found.setdefault(loc["name"], []).append(loc)
    groups: dict[str, list[Label]] = {}
    for cabinet, name, _ in specs:
        locs = found.get(name, [])
        if len(locs) > 1:
            where = "、".join(loc.get("pathstring", name) for loc in locs)
            raise ValueError(
                f"InvenTree 中有 {len(locs)} 个名为 {name} 的库位：{where}；删掉多余的，再运行 bom-ledger setup"
            )
        # 柜本身不存在时 cabinets 中没有它，不能用 get 得到 None 去和顶层库位的 parent（也是 None）比较
        if cabinet not in cabinets or not locs or locs[0].get("parent") != cabinets[cabinet]:
            raise ValueError(f"元件柜/{cabinet} 下没有抽屉 {name}；先运行 bom-ledger setup")
        groups.setdefault(name[:3], []).append(_label(locs[0]))
    return groups


def _named_labels(client: Client, names: tuple[str, ...]) -> list[Label]:
    labels = []
    for name in names:
        matches = [loc for loc in client.list("stock/location/", name=name) if loc["name"] == name]
        if len(matches) != 1:
            where = "、".join(loc.get("pathstring", loc["name"]) for loc in matches)
            raise ValueError(f"库位「{name}」{'不存在' if not matches else f'有 {len(matches)} 个：{where}'}")
        labels.append(_label(matches[0]))
    return labels


@main.command("labels")
@click.argument("names", nargs=-1)
@click.option("--out", required=True, type=click.Path(file_okay=False, path_type=Path), help="输出目录。")
@click.option("--small", is_flag=True, help="小标签（48×14 mm，只印库位名），贴在抽屉把手上。")
def labels_command(names, out, small):
    """生成咕咕机 GT1 打印的库位标签 PNG：不给库位名时为元件柜的全部抽屉，每列一个文件；给库位名时写成 labels.png。"""
    client = _client()
    groups = {"labels": _named_labels(client, names)} if names else _drawer_labels(client)
    out.mkdir(parents=True, exist_ok=True)
    for stem, labels in groups.items():
        render(labels, small=small).save(out / f"{stem}.png")
        click.echo(f"{stem}.png {len(labels)} 张")
