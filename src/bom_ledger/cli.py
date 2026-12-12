import click

from bom_ledger import __version__
from bom_ledger.config import load_settings
from bom_ledger.inventree_client import Client
from bom_ledger.setup_data import ensure_basics


def _client() -> Client:
    s = load_settings()
    return Client.connect(s.inventree_host, s.inventree_token)


@click.group()
@click.version_option(__version__, prog_name="bom-ledger")
def main():
    """OSHWHub 复刻项目的物料台账：立创商城订单 → InvenTree。"""


@main.command()
def setup():
    """创建库位树、立创商城供应商与零件分类（可重复执行）。"""
    b = ensure_basics(_client())
    click.echo(f"待分拣区={b.inbox} 元件柜={b.cabinet} 项目袋={b.bags} 立创商城={b.lcsc}")
