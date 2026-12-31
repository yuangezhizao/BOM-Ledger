import uuid

import pytest

from bom_ledger.accounts import ensure_accounts
from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.lcsc_orders import read_order_file
from bom_ledger.orders_sync import PO_MODEL, sync_orders
from bom_ledger.setup_data import ensure_drawers
from bom_ledger.taobao_map import read_map, update_map, write_map
from bom_ledger.taobao_orders import TAOBAO, read_hars
from bom_ledger.taobao_sync import sync_taobao
from tests.taobao import item, order, write_har

pytestmark = pytest.mark.integration
USER = "test-owner"


@pytest.fixture
def importer(client):
    """用 bom-ledger 账号的令牌连接：导入应只需要这个账号的权限。"""
    return Client.connect(client.api.base_url, ensure_accounts(client, USER, new_token=True).token)


def fill(path, **values):
    """模仿作者核对对应表：按商品名称填写各行，返回重新读出的表。"""
    rows = [row | values[row["商品名称"]] for row in read_map(path)]
    write_map(path, rows)
    return read_map(path)


def test_import_with_the_importer_account(client, importer, basics, tmp_path):
    ensure_drawers(client, basics.cabinet)
    run = uuid.uuid4().int % 10**9
    no, code = f"7{run:09d}", f"C96{run:09d}"
    lines = [
        item("灯珠", "0603红色（100个）", 2, "5.00", f"{run}1"),
        item("锅仔片", "", 1, "1.00", f"{run}2"),
        item("零食", "", 1, "9.00", f"{run}3"),
    ]

    def export(name, status, **extra):
        return read_hars([write_har(tmp_path / name, order(no, status, lines, "23.00", "3.00", **extra))])

    paid = export("paid.har", "买家已付款")
    path = tmp_path / "map.csv"
    update_map(path, paid, lambda word: [])
    rows = fill(
        path,
        灯珠={
            "处理": "入账",
            "编号": code,
            "型号": f"LED{run}",
            "品牌": "测试(品牌)",
            "封装": "0603",
            "分类": "发光二极管/LED",
            "库位": "A-R03",
        },
        锅仔片={"处理": "入账", "编号": f"TB-{run}2-SUB-{run}", "分类": "锅仔片"},
        零食={"处理": "跳过"},
    )

    def sync(orders):
        return sync_taobao(importer, basics, orders, rows, "账号甲")

    first = sync(paid)
    assert (first.lines, first.orders_created, first.states_updated, first.orders_received) == (2, 1, 1, 0)
    assert sync(export("shipped.har", "卖家已发货", package=("中通快递", "78001"))).states_updated == 1
    done = export("done.har", "交易成功")
    assert sync(done).orders_received == 1
    again = sync(done)
    assert (
        again.parts_created,
        again.orders_created,
        again.orders_received,
        again.states_updated,
        again.parameters_written,
        again.freight_written,
    ) == (0,) * 6

    supplier = client.find_one("company/", "name", TAOBAO, is_supplier=True)
    po = client.find_one("order/po/", "supplier_reference", no, supplier=supplier["pk"])
    assert (po["status"], float(po["total_price"])) == (30, pytest.approx(14.00, abs=0.001))
    assert po["link"].endswith(f"biz_order_id={no}")
    assert client.get(f"order/po/{po['pk']}/")["created_by"]["username"] == "bom-ledger"
    templates = {t["pk"]: t["name"] for t in client.list("parameter/template/", model_type=PO_MODEL)}
    params = {
        templates[p["template"]]: p["data"] for p in client.list("parameter/", model_type=PO_MODEL, model_id=po["pk"])
    }
    assert params == {
        "下单时间": "2026-04-07 12:00:00",
        "店铺": "测试电子",
        "淘宝账号": "账号甲",
        "快递公司": "中通快递",
        "快递单号": "78001",
    }
    drawer = client.find_one("stock/location/", "name", "A-R03")["pk"]
    stock = sorted(
        (float(i["quantity"]), i["location"], i["batch"]) for i in client.list("stock/", purchase_order=po["pk"])
    )
    assert stock == [(1, basics.inbox, no), (200, drawer, no)]


def test_refunds_in_transit_are_not_received(client, importer, basics, tmp_path):
    run = uuid.uuid4().int % 10**9
    orders = {"1": ["甲", "乙"], "2": ["丙"]}

    def export(status, refunded=()):
        pages = [
            order(
                f"6{run:09d}{no}",
                status,
                [
                    item(name, "", 3, "1.00", f"{run}{ord(name)}", refund="退款成功" if name in refunded else "")
                    for name in names
                ],
                f"{len(names)}.00",
            )
            for no, names in orders.items()
        ]
        return read_hars([write_har(tmp_path / "a.har", *pages)])

    path = tmp_path / "map.csv"
    update_map(path, export("买家已付款"), lambda word: [])
    rows = fill(path, **{name: {"处理": "入账", "编号": f"TB-{run}{ord(name)}", "分类": "锅仔片"} for name in "甲乙丙"})

    def sync(taobao_orders):
        r = sync_taobao(importer, basics, taobao_orders, rows, "账号甲")
        return r.orders_changed, r.orders_received, r.orders_cancelled

    assert sync(export("买家已付款")) == (0, 0, 0)
    assert sync(export("买家已付款")) == (0, 0, 0)
    assert sync(export("交易成功", refunded="乙丙")) == (1, 1, 1)
    assert sync(export("交易成功", refunded="乙丙")) == (0, 0, 0)
    supplier = client.find_one("company/", "name", TAOBAO, is_supplier=True)
    pos = {
        no: client.find_one("order/po/", "supplier_reference", f"6{run:09d}{no}", supplier=supplier["pk"])
        for no in orders
    }
    assert {no: po["status"] for no, po in pos.items()} == {"1": 30, "2": 40}
    assert [float(i["quantity"]) for i in client.list("stock/", purchase_order=pos["1"]["pk"])] == [3]


def test_the_importer_account_can_import_lcsc_orders(importer, basics, make_order_file):
    run = uuid.uuid4().int % 10**9
    row = (
        f"SO-V{run}",
        "已发货",
        f"C95{run:09d}",
        "FOJAN(富捷)",
        "贴片电阻",
        "10kΩ",
        "FRC0603F1002TS",
        "0603",
        50,
        0.008,
    )
    r = sync_orders(importer, basics, read_order_file(make_order_file("a.xlsx", row)))
    assert (r.parts_created, r.orders_received) == (1, 1)


def test_accounts_are_idempotent_and_the_importer_is_limited(client, importer, basics):
    again = ensure_accounts(client, USER)
    assert (again.changed, again.token) == (0, None)
    users = {u["username"]: u for u in client.list("user/")}
    assert (users[USER]["is_superuser"], users["bom-ledger"]["is_superuser"]) == (True, False)
    with pytest.raises(InvenTreeError, match="403.*令牌所属的账号没有这项权限"):
        importer.post("user/", {"username": f"x{uuid.uuid4().hex[:8]}", "first_name": "", "last_name": "", "email": ""})
    with pytest.raises(InvenTreeError, match="403"):
        importer.delete(f"stock/location/{basics.bags}/")


def test_the_importer_can_edit_boms(importer, basics):
    """再次导入 BOM 时要删行与替代料，买齐后要标记验证，零件的权限不含这几项。"""
    run = uuid.uuid4().int % 10**9
    parts = [
        importer.post("part/", {"name": f"R{i}-{run}", "category": basics.component_root, "component": True})["pk"]
        for i in range(2)
    ]
    board = importer.post(
        "part/", {"name": f"板-{run}", "category": basics.component_root, "assembly": True, "component": False}
    )["pk"]
    line = importer.post("bom/", {"part": board, "sub_part": parts[0], "quantity": 2})["pk"]
    substitute = importer.post("bom/substitute/", {"bom_item": line, "part": parts[1]})["pk"]
    importer.delete(f"bom/substitute/{substitute}/")
    importer.delete(f"bom/{line}/")
    assert importer.list("bom/", part=board) == []
    # 放在最后：标记的后台任务会保存全部 BOM 行，做完之前删掉的行会被它存回来
    importer.patch(f"part/{board}/bom-validate/", {"valid": True})
