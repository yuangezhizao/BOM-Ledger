from pathlib import Path

import click

from bom_ledger import __version__
from bom_ledger.accounts import IMPORTER, ensure_accounts
from bom_ledger.archive import archive_orders
from bom_ledger.boards import Board, board_for, check_accounts, read_boards
from bom_ledger.bom_archive import archive_bom
from bom_ledger.bom_sheet import prepare_bom, read_bom
from bom_ledger.bom_sync import BomSyncResult, check_board, read_parts, sync_bom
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
    PLUGINS,
    SETTINGS,
    check_plugins,
    check_timezone,
    drawer_specs,
    ensure_basics,
    ensure_drawers,
    ensure_plugins,
    ensure_settings,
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


def _echo_skipped_parameters(skipped: dict[str, list[str]]) -> None:
    if not skipped:
        return
    click.echo(f"{len(skipped)} 张已完成的采购单缺参数，InvenTree 不允许再写，没有写入（要补时见 docs/orders.md §1）：")
    for order_no, names in skipped.items():
        click.echo(f"  {order_no}：{'、'.join(names)}")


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
    """OSHWHub 复刻项目的物料台账：立创商城与淘宝订单、嘉立创 EDA 的 BOM → InvenTree。"""


@main.command()
def setup():
    """创建库位树与元件柜抽屉、立创商城供应商与零件分类，固化系统设置，启用插件，库存归零不删（可重复执行）。"""
    client = _client()
    # 先检查再写：缺了哪一样都停在这里，不留下写了一半的实例
    check_timezone(client)
    check_plugins(client)
    b = ensure_basics(client)
    click.echo(f"待分拣区={b.inbox} 元件柜={b.cabinet} 项目袋={b.bags} 立创商城={b.lcsc}")
    drawers, created, moved = ensure_drawers(client, b.cabinet)
    # 先改设置：插件的定时任务打开后，启用插件时才会注册；归零不删的默认值改掉后，新库存项才不用再改
    changes = ensure_settings(client)
    ensure_plugins(client)
    changed = keep_depleted_stock(client)
    limit = ensure_upload_limit(client)
    click.echo(
        f"抽屉 {drawers}（新建 {created}，移回 {moved}），插件 {len(PLUGINS)} 个已启用，"
        f"归零不删 改动库存项 {changed}，单个文件最大 {limit} MB"
    )
    click.echo(f"系统设置 {len(SETTINGS)} 项，改动 {len(changes)}" + (f"：{'，'.join(changes)}" if changes else ""))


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
    if r.awaiting_invoice:
        click.echo(f"已签收但还没有发票号，先不收货，开票后重新导出再导入：{'、'.join(r.awaiting_invoice)}")
    _echo_skipped_parameters(r.parameters_skipped)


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
    _echo_skipped_parameters(r.parameters_skipped)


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


def _account_names(ctx, param, values) -> dict[int, str]:
    names = {}
    for value in values:
        number, _, name = value.partition("=")
        if not number.isdecimal() or not name.strip():
            raise click.BadParameter(f"「{value}」应写成 编号=收货人，如 1=张三")
        names[int(number)] = name.strip()
    return names


@main.command("import-bom")
@click.argument("files", nargs=-1, required=True, type=_FILE)
@click.option(
    "--account",
    "names",
    multiple=True,
    callback=_account_names,
    help="嘉立创账号的编号与收货人，如 1=张三，可以给几个；索引是公开的，只写编号。",
)
@_BOARDS
@click.option(
    "--images",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="PCB 仿真图的目录，文件名为 <编号>_<下单日期>_<订单号>_顶视图.png 与 底视图.png；已有的不覆盖。",
)
@click.option("--sets", default=5, show_default=True, type=click.IntRange(min=1), help="按做几套算缺料。")
def import_bom_command(files, names, boards, images, sets):
    """导入整理表并列出缺料；几份一起给时，按索引的顺序（首次下单的时间）导入。可重复执行，以整理表为准。"""
    index = read_boards(boards)
    sheets: dict[Board, Path] = {}
    for path in files:
        board = board_for(index, path)
        if board in sheets:
            raise ValueError(f"{path}：两份整理表都是 {board.ipn}，只给一份")
        sheets[board] = path
    check_accounts(list(sheets), names)
    rows = {board: read_bom(sheets[board]) for board in index if board in sheets}
    client = _client()
    parts = read_parts(client)
    for board, bom in rows.items():
        # 每块板都能导入才开始写，免得写了一半才报错
        check_board(client, board, bom, parts, images)
    for number, (board, bom) in enumerate(rows.items()):
        if number:
            click.echo()
        r = sync_bom(client, parts, board, bom, sets, names, images)
        _show_bom(board, r, sets)
        if r.pictures:
            click.echo(f"已上传图片 {r.pictures} 张")
        if r.missing_pictures:
            click.echo(f"没有找到图片：{'、'.join(r.missing_pictures)}")


def _show_bom(board: Board, r: BomSyncResult, sets: int) -> None:
    click.echo(
        f"{board.ipn} | {board.name} | {board.revision}：BOM {r.lines} 行，新增 {r.added}，改动 {r.changed}，删去 {r.removed}"
    )
    click.echo(f"已导入的料，现有库存够做 {r.buildable} 套")
    if r.short:
        click.echo(f"按 {sets} 套，缺 {len(r.short)} 种：")
        for s in r.short:
            click.echo(
                f"  {s.line.buy} {s.line.label}：需要 {s.need}，库存 {s.stock.normalize():f}，"
                f"在途 {s.ordering.normalize():f}，缺 {s.short.normalize():f}"
                f"{f'（{s.taken.normalize():f} 已分给别的行）' if s.taken else ''}"
            )
    for title, unbought in (
        ("还没有买过，每套要用：", [u for u in r.unbought if u.code]),
        ("没有编号，在整理表中补上再导入：", [u for u in r.unbought if not u.code and not u.doubt]),
        ("编号与值对不上，在「选用」中填对的再导入：", [u for u in r.unbought if not u.code and u.doubt]),
    ):
        if unbought:
            click.echo(title)
        for u in unbought:
            where = f"（{','.join(u.designators)}）" if u.designators else ""
            click.echo(
                f"  {f'{u.code} ' if u.code else ''}{u.label} ×{u.quantity}{where}{''.join(f'，{text}' for text in (u.doubt, u.remark) if text)}"
            )
    if not r.short and not r.unbought:
        click.echo("不缺料")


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
