import uuid

import pytest
from click.testing import CliRunner

from bom_ledger.cli import main
from bom_ledger.labels import location_barcode
from bom_ledger.lcsc_orders import read_order_file
from bom_ledger.orders_sync import sync_orders
from bom_ledger.setup_data import ensure_drawers, ensure_plugin, keep_depleted_stock

pytestmark = pytest.mark.integration


@pytest.fixture
def received(client, basics, make_order_file):
    """一张已签收的合成订单，收货后的库存项；先改设置，新收货的库存项归零不删。"""
    ensure_plugin(client)
    keep_depleted_stock(client)
    run = uuid.uuid4().int % 10**9
    order_no, c_code = f"SO-B{run}", f"C96{run:09d}1"
    row = (
        order_no,
        "已发货",
        c_code,
        "HRE(芯声)",
        "贴片电容(MLCC)",
        "220nF ±10% 10V 编带",
        "CGA0402X5R224K100GT",
        "0402",
        100,
        0.01,
    )
    sync_orders(client, basics, read_order_file(make_order_file("bag.xlsx", row)))
    po = client.find_one("order/po/", "supplier_reference", order_no, supplier=basics.lcsc)
    [item] = client.list("stock/", purchase_order=po["pk"])
    return order_no, c_code, po, item


def scan(client, data):
    return client.post("barcode/", {"barcode": data})


def test_lcsc_bag_opens_its_stock_item(client, received):
    order_no, c_code, _, item = received
    result = scan(
        client,
        f"{{pbn:PICK0000000001,on:{order_no},pc:{c_code},pm:CGA0402X5R224K100GT,qty:100,mc:null,cc:1,pdi:1,hp:12,wc:JS}}",
    )
    assert result["plugin"] == "BomLedgerBarcodes"
    assert result["stockitem"]["pk"] == item["pk"]


def test_delivery_note_opens_its_purchase_order(client, received):
    order_no, _, po, _ = received
    result = scan(client, f"{order_no}-ZH")
    assert result["plugin"] == "BomLedgerBarcodes"
    assert result["purchaseorder"]["pk"] == po["pk"]


def test_label_codes_open_their_location(client, basics, received):
    """标签上的二维码与 InvenTree 自带的库位码相同，条码插件启用后照旧由 InvenTree 自己识别。"""
    result = scan(client, location_barcode(basics.inbox))
    assert result["stocklocation"]["pk"] == basics.inbox


def test_labels_command_writes_drawer_columns(client, basics, tmp_path):
    ensure_drawers(client, basics.cabinet)
    one = CliRunner().invoke(main, ["labels", "A-L01", "--out", str(tmp_path / "one")])
    assert (one.exit_code, one.output) == (0, "labels.png 1 张\n")
    every = CliRunner().invoke(main, ["labels", "--out", str(tmp_path / "all")])
    assert (every.exit_code, every.output) == (0, "A-L.png 18 张\nA-R.png 9 张\nB-L.png 9 张\nB-R.png 9 张\n")
    small = CliRunner().invoke(main, ["labels", "A-L01", "B-R09", "--small", "--out", str(tmp_path / "small")])
    assert (small.exit_code, small.output) == (0, "labels.png 2 张\n")
    missing = CliRunner().invoke(main, ["labels", "Z-L99", "--out", str(tmp_path / "missing")])
    assert missing.exit_code == 1 and "不存在" in missing.output


def test_empty_bag_keeps_the_stock_item(client, received):
    *_, item = received
    assert item["delete_on_deplete"] is False
    client.post("stock/count/", {"items": [{"pk": item["pk"], "quantity": 0}]})
    counted = client.get(f"stock/{item['pk']}/")
    assert float(counted["quantity"]) == 0
    assert counted["stocktake_date"] is not None
    assert item["pk"] not in {i["pk"] for i in client.list("stock/", in_stock="true", part=item["part"])}
