import click

from bom_ledger import __version__


@click.group()
@click.version_option(__version__, prog_name="bom-ledger")
def main():
    """OSHWHub 复刻项目的物料台账：立创商城订单 → InvenTree。"""
