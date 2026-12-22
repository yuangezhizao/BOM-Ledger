from pathlib import Path

import click

from bom_ledger import __version__
from bom_ledger.archive import archive_orders
from bom_ledger.config import ConfigError, load_settings
from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.lcsc_orders import read_order_files
from bom_ledger.orders_sync import sync_orders
from bom_ledger.setup_data import ensure_basics, ensure_drawers, ensure_plugin, keep_depleted_stock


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
    """OSHWHub 复刻项目的物料台账：立创商城订单 → InvenTree。"""


@main.command()
def setup():
    """创建库位树与元件柜抽屉、立创商城供应商与零件分类，启用条码插件，库存归零不删（可重复执行）。"""
    client = _client()
    b = ensure_basics(client)
    click.echo(f"待分拣区={b.inbox} 元件柜={b.cabinet} 项目袋={b.bags} 立创商城={b.lcsc}")
    drawers, created, moved = ensure_drawers(client, b.cabinet)
    ensure_plugin(client)
    changed = keep_depleted_stock(client)
    click.echo(f"抽屉 {drawers}（新建 {created}，移回 {moved}），条码插件已启用，归零不删 改动库存项 {changed}")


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


@main.command("archive-orders")
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--out", required=True, type=click.Path(file_okay=False, path_type=Path), help="归档目录，如仓库中的 lcsc/。")
def archive_orders_command(files, out):
    """把已签收的订单去掉个人信息后写成 CSV，每张订单一个文件（不连接 InvenTree）。"""
    r = archive_orders(read_order_files(list(files)), out)
    click.echo(f"已签收订单 {r.written + r.unchanged}，新写入 {r.written}，已存在且相同 {r.unchanged}")
