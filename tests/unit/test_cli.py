import openpyxl
import pytest
from click.testing import CliRunner

from bom_ledger import cli
from bom_ledger.cli import main
from bom_ledger.image_sync import ImageSyncResult
from bom_ledger.orders_sync import OrderSyncResult
from bom_ledger.setup_data import Basics
from bom_ledger.taobao_map import update_map
from bom_ledger.taobao_orders import read_hars
from bom_ledger.taobao_sync import TaobaoSyncResult
from tests.conftest import bom_row
from tests.taobao import item, order, write_har
from tests.unit import test_bom_sync as bom
from tests.unit.test_boards import write as write_index
from tests.unit.test_orders_sync import BASICS, FakeInvenTree

PNG = b"\x89PNG\r\n\x1a\n" + b"x" + b"\x00\x00\x00\x00IEND\xaeB`\x82"


def test_version():
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == "bom-ledger, version 0.1.0"


def test_import_orders_rejects_a_bad_file_before_connecting(tmp_path, monkeypatch):
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    monkeypatch.delenv("INVENTREE_API_TOKEN", raising=False)
    path = tmp_path / "no-header.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["合计", "￥9.99"])
    wb.save(path)
    result = CliRunner().invoke(main, ["import-orders", str(path)])
    assert result.exit_code == 1
    assert "no-header.xlsx：前 10 行中没有含「订单编号」的表头行" in result.output
    assert "Traceback" not in result.output
    assert "需要设置" not in result.output


def test_import_orders_reports_changed_orders_only_when_there_are_some(order_file, monkeypatch):
    monkeypatch.setattr(cli, "_client", lambda: None)
    monkeypatch.setattr(cli, "ensure_basics", lambda client: None)
    outputs = []
    for changed in (0, 2):
        monkeypatch.setattr(cli, "sync_orders", lambda *args, changed=changed: OrderSyncResult(orders_changed=changed))
        outputs.append(CliRunner().invoke(main, ["import-orders", str(order_file)]).output.splitlines())
    assert [len(lines) for lines in outputs] == [1, 2]
    assert outputs[1][1] == "改了 2 张在途采购单的商品行，与本次导出一致"


def test_import_orders_lists_the_orders_waiting_for_an_invoice(order_file, monkeypatch):
    monkeypatch.setattr(cli, "_client", lambda: None)
    monkeypatch.setattr(cli, "ensure_basics", lambda client: None)
    monkeypatch.setattr(cli, "sync_orders", lambda *args: OrderSyncResult(awaiting_invoice=["SO-A", "SO-B"]))
    output = CliRunner().invoke(main, ["import-orders", str(order_file)]).output.splitlines()
    assert output[1:] == ["已签收但还没有发票号，先不收货，开票后重新导出再导入：SO-A、SO-B"]


SKIPPED = {"SO-A": ["快递公司", "开票时间"], "SO-B": ["bom标识"]}
SKIPPED_LINES = [
    "2 张已完成的采购单缺参数，InvenTree 不允许再写，没有写入（要补时见 docs/orders.md §1）：",
    "  SO-A：快递公司、开票时间",
    "  SO-B：bom标识",
]


def test_import_orders_lists_the_parameters_it_could_not_write(order_file, monkeypatch):
    monkeypatch.setattr(cli, "_client", lambda: None)
    monkeypatch.setattr(cli, "ensure_basics", lambda client: None)
    monkeypatch.setattr(cli, "sync_orders", lambda *args: OrderSyncResult(parameters_skipped=SKIPPED))
    output = CliRunner().invoke(main, ["import-orders", str(order_file)]).output.splitlines()
    assert output[1:] == SKIPPED_LINES


def test_import_orders_rejects_a_directory(tmp_path):
    result = CliRunner().invoke(main, ["import-orders", str(tmp_path)])
    assert result.exit_code == 2
    assert "is a directory" in result.output


def test_missing_settings_print_one_line_instead_of_a_traceback(monkeypatch):
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    monkeypatch.delenv("INVENTREE_API_TOKEN", raising=False)
    result = CliRunner().invoke(main, ["setup"])
    assert result.exit_code == 1
    assert "需要设置 INVENTREE_API_HOST 与 INVENTREE_API_TOKEN" in result.output
    assert "Traceback" not in result.output


def run_setup(monkeypatch, changes):
    """setup 的各步换成替身，calls 记下调用的顺序。"""
    calls = []

    def step(name, result=None):
        return lambda *args: calls.append(name) or result

    monkeypatch.setattr(cli, "_client", lambda: None)
    for name, result in {
        "check_timezone": None,
        "check_plugins": None,
        "ensure_basics": Basics(inbox=1, cabinet=2, bags=3, lcsc=4, component_root=5),
        "ensure_drawers": (45, 0, 1),
        "ensure_settings": changes,
        "ensure_plugins": None,
        "keep_depleted_stock": 6,
        "ensure_upload_limit": 30,
    }.items():
        monkeypatch.setattr(cli, name, step(name, result))
    result = CliRunner().invoke(main, ["setup"])
    assert result.exit_code == 0, result.output
    return result.output.splitlines(), calls


def test_setup_lists_the_settings_it_changed(monkeypatch):
    lines, calls = run_setup(monkeypatch, ["启用报告 否 → 是", "库存历史 否 → 是"])
    assert lines == [
        "待分拣区=1 元件柜=2 项目袋=3 立创商城=4",
        "抽屉 45（新建 0，移回 1），插件 2 个已启用，归零不删 改动库存项 6，单个文件最大 30 MB",
        "系统设置 9 项，改动 2：启用报告 否 → 是，库存历史 否 → 是",
    ]
    # 先查时区与插件，有缺的什么都不写；先改设置再启用插件，定时任务才会注册；先改默认值再逐条改库存项
    assert calls[:2] == ["check_timezone", "check_plugins"]
    assert calls.index("ensure_settings") < calls.index("ensure_plugins")
    assert calls.index("ensure_settings") < calls.index("keep_depleted_stock")


@pytest.mark.parametrize("leftover", [[], [{"key": "bom-ledger-stock-history", "active": True, "is_installed": False}]])
def test_setup_writes_nothing_when_a_plugin_is_missing(monkeypatch, leftover):
    """只更新了代码、没有重新装插件时：先关掉自带的自动记录再报错，库存历史就没有人记了。

    从备份恢复到新实例时，插件的记录在数据库中、仍是启用的，文件却不在，同样算缺。
    """

    class OnlyBarcodes:
        def list(self, path, **params):
            if path == "admin/config/":
                return [{"key": "INVENTREE_TIMEZONE", "source": "env"}]
            assert path == "plugins/", "报错之前不应再读写别的"
            return [{"key": "bom-ledger-barcodes", "active": True, "is_installed": True}, *leftover]

    monkeypatch.setattr(cli, "_client", OnlyBarcodes)
    result = CliRunner().invoke(main, ["setup"])
    assert result.exit_code == 1
    assert "没有插件 bom-ledger-stock-history" in result.output
    assert "scripts/inventree-plugin.sh" in result.output


def test_setup_without_changes(monkeypatch):
    lines, _ = run_setup(monkeypatch, [])
    assert lines[2] == "系统设置 9 项，改动 0"


class FakeLocations:
    """只实现 labels 用到的 stock/location/ 列表：按 name、parent 过滤，不带时返回全部。"""

    def __init__(self, locations):
        self.locations = locations

    def list(self, path, **params):
        assert path == "stock/location/"
        return [
            loc
            for loc in self.locations
            if all(loc.get(key) == value for key, value in params.items() if key in ("name", "parent"))
        ]


def cabinet_locations(extra=()):
    from bom_ledger.setup_data import drawer_specs

    locations = [
        {"pk": 1, "name": "元件柜", "parent": None},
        {"pk": 2, "name": "A", "parent": 1},
        {"pk": 3, "name": "B", "parent": 1},
    ]
    for i, (cabinet, name, description) in enumerate(drawer_specs()):
        locations.append(
            {"pk": 100 + i, "name": name, "parent": 2 if cabinet == "A" else 3, "description": description}
        )
    return locations + list(extra)


def test_drawer_labels_cover_every_drawer():
    from bom_ledger.cli import _drawer_labels

    groups = _drawer_labels(FakeLocations(cabinet_locations()))
    assert {k: len(v) for k, v in groups.items()} == {"A-L": 18, "A-R": 9, "B-L": 9, "B-R": 9}
    assert groups["A-L"][0].pk == 100


def test_drawer_labels_refuse_a_duplicate_drawer_name():
    """B 柜下误建了一个 A-L01：批量打印不能静默选中其中一个，否则标签会指向错误的库位。"""
    import pytest

    from bom_ledger.cli import _drawer_labels

    with pytest.raises(ValueError, match="2 个名为 A-L01"):
        _drawer_labels(FakeLocations(cabinet_locations([{"pk": 999, "name": "A-L01", "parent": 3}])))


def test_drawer_labels_refuse_a_moved_drawer():
    import pytest

    from bom_ledger.cli import _drawer_labels

    for parent in (101, 3):  # A-L01 被 App 挪到了 A-L02 下，或被挪到 B 柜下
        locations = cabinet_locations()
        locations[3]["parent"] = parent
        with pytest.raises(ValueError, match="元件柜/A 下没有抽屉 A-L01"):
            _drawer_labels(FakeLocations(locations))


def test_drawer_labels_refuse_a_missing_cabinet():
    """A 柜被删、抽屉落到顶层时，抽屉的 parent 与「不存在的柜」都是 None，也要报错。"""
    import pytest

    from bom_ledger.cli import _drawer_labels

    locations = [loc for loc in cabinet_locations() if loc["name"] != "A"]
    for loc in locations:
        if loc["parent"] == 2:
            loc["parent"] = None
    with pytest.raises(ValueError, match="元件柜/A 下没有抽屉 A-L01"):
        _drawer_labels(FakeLocations(locations))


def test_taobao_commands_read_files_without_inventree(tmp_path, monkeypatch):
    """match 与 archive 不连接 InvenTree；对应表核对后再归档。"""
    from bom_ledger import cli
    from bom_ledger.taobao_map import read_map, write_map
    from tests.taobao import item, order, write_har

    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    monkeypatch.delenv("INVENTREE_API_TOKEN", raising=False)
    monkeypatch.setattr(cli, "EdaSearch", lambda cache: lambda word: [])
    export = write_har(tmp_path / "淘宝.har", order("1001", "交易成功", [item("灯珠（100只）")], "1.00"))
    table = tmp_path / "map.csv"
    result = CliRunner().invoke(main, ["match-taobao", str(export), "--map", str(table)])
    assert (result.exit_code, result.output) == (0, "商品 1 种，新增 1，还没核对完 1\n")
    write_map(table, [row | {"处理": "入账", "编号": "C81"} for row in read_map(table)])
    result = CliRunner().invoke(
        main, ["archive-taobao", str(export), "--map", str(table), "--account", "1", "--out", str(tmp_path / "taobao")]
    )
    assert (result.exit_code, result.output) == (0, "已归档订单 1，新写入 1，已存在且相同 0\n")
    result = CliRunner().invoke(
        main,
        ["archive-taobao", str(export), "--map", str(table), "--account", "昵称", "--out", str(tmp_path / "taobao")],
    )
    assert result.exit_code == 2


def test_import_taobao_reports_unchecked_products(tmp_path, monkeypatch):
    export = write_har(tmp_path / "淘宝.har", order("1001", "交易成功", [item("甲"), item("乙", item_id="2")], "2.00"))
    update_map(tmp_path / "map.csv", read_hars([export]), lambda word: [])
    monkeypatch.setattr(cli, "_client", FakeInvenTree)
    monkeypatch.setattr(cli, "ensure_basics", lambda client: BASICS)
    result = CliRunner().invoke(
        main, ["import-taobao", str(export), "--map", str(tmp_path / "map.csv"), "--account", "账号甲"]
    )
    assert result.exit_code == 0
    assert "没有导入 1 单：其中 2 种商品在对应表中还没核对完" in result.output
    assert "在途采购单" not in result.output


def test_import_taobao_reports_changed_orders_only_when_there_are_some(tmp_path, monkeypatch):
    export, table = (
        write_har(tmp_path / "淘宝.har", order("1001", "交易成功", [item("甲")], "1.00")),
        tmp_path / "map.csv",
    )
    update_map(table, read_hars([export]), lambda word: [])
    monkeypatch.setattr(cli, "_client", lambda: None)
    monkeypatch.setattr(cli, "ensure_basics", lambda client: None)
    outputs = []
    for changed in (0, 2):
        monkeypatch.setattr(cli, "sync_taobao", lambda *args, changed=changed: TaobaoSyncResult(orders_changed=changed))
        outputs.append(
            CliRunner()
            .invoke(main, ["import-taobao", str(export), "--map", str(table), "--account", "账号甲"])
            .output.splitlines()
        )
    assert [len(lines) for lines in outputs] == [1, 2]
    assert outputs[1][1] == "改了 2 张在途采购单的商品行，与本次导出和对应表一致"


def test_import_taobao_lists_the_parameters_it_could_not_write(tmp_path, monkeypatch):
    export = write_har(tmp_path / "淘宝.har", order("1001", "交易成功", [item("甲")], "1.00"))
    update_map(tmp_path / "map.csv", read_hars([export]), lambda word: [])
    monkeypatch.setattr(cli, "_client", lambda: None)
    monkeypatch.setattr(cli, "ensure_basics", lambda client: None)
    monkeypatch.setattr(cli, "sync_taobao", lambda *args: TaobaoSyncResult(parameters_skipped=SKIPPED))
    args = ["import-taobao", str(export), "--map", str(tmp_path / "map.csv"), "--account", "账号甲"]
    assert CliRunner().invoke(main, args).output.splitlines()[1:] == SKIPPED_LINES


def test_import_images_reads_both_folders_and_lists_parts_without_a_picture(tmp_path, monkeypatch):
    export = write_har(
        tmp_path / "淘宝.har", order("1", "交易成功", [item("甲", item_id="11", pic="//t/a.jpg")], "1.00")
    )
    seen = {}

    def sync(client, lcsc, taobao, progress):
        seen.update(lcsc=lcsc.folder, taobao=taobao.folder, new=list(taobao._lines))
        progress(1, 3)
        progress(3, 3)
        return seen["result"]

    monkeypatch.setattr(cli, "_client", lambda: None)
    monkeypatch.setattr(cli, "sync_images", sync)
    outputs = []
    for r in (ImageSyncResult(uploaded=3), ImageSyncResult(uploaded=1, missing=["C1", "TB-2"], failed=["C3"])):
        seen["result"] = r
        result = CliRunner().invoke(main, ["import-images", "--images", str(tmp_path), str(export)])
        assert result.exit_code == 0
        outputs.append(result.stdout.splitlines())
    assert result.stderr == "已处理 3/3\n"
    assert (seen["lcsc"], seen["taobao"]) == (tmp_path / "lcsc/images", tmp_path / "taobao/images")
    assert seen["new"] == ["11"]
    assert CliRunner().invoke(main, ["import-images", "--images", str(tmp_path)]).exit_code == 0
    assert seen["new"] == []
    assert outputs == [
        ["上传图片 3，没有图 0，没取到 0"],
        ["上传图片 1，没有图 2，没取到 1", "没有图，可以在 App 中补拍：C1、TB-2", "没取到，再运行一次：C3"],
    ]


def test_import_images_rejects_a_bad_har_before_connecting(tmp_path, monkeypatch):
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    bad = tmp_path / "a.har"
    bad.write_text("{}", encoding="utf-8")
    result = CliRunner().invoke(main, ["import-images", "--images", str(tmp_path), str(bad)])
    assert result.exit_code == 1
    assert "不是含订单列表的 HAR" in result.output


def test_prepare_bom_without_inventree(tmp_path, make_bom, make_sheet, monkeypatch):
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    monkeypatch.delenv("INVENTREE_API_TOKEN", raising=False)
    raw = make_bom([bom_row(1, "1k", "R1"), bom_row(1, "2k", "R2")])
    old = make_sheet([bom_row(1, "1k", "R1", 选用="C1"), bom_row(1, "9k", "R9", 选用="C9")], "old.xlsx")
    out = tmp_path / "out.xlsx"
    result = CliRunner().invoke(main, ["prepare-bom", str(raw), "--out", str(out), "--from", str(old)])
    assert result.output.splitlines() == [
        "整理表 2 行，带回 1 行",
        "没有带回来，要重新确认：",
        "  R9（9k）：选用 C9",
    ]
    again = CliRunner().invoke(main, ["prepare-bom", str(raw), "--out", str(out)])
    assert (again.exit_code, "已存在，不覆盖" in again.output) == (1, True)


def import_bom(tmp_path, *files, accounts=("1=甲", "2=乙")):
    index = write_index(tmp_path / "boards.csv")
    options = [option for account in accounts for option in ("--account", account)]
    return CliRunner().invoke(main, ["import-bom", *map(str, files), "--boards", str(index), *options])


def test_import_bom_lists_what_to_buy(tmp_path, make_sheet, monkeypatch):
    inv = bom.FakeInvenTree()
    inv.part("C1", stock=10, ordering=3)
    inv.part("C2", stock=100)
    monkeypatch.setattr(cli, "_client", lambda: inv)
    console = make_sheet(
        [
            bom_row(7, "1kΩ", "R1,R2", **{"Supplier Part": "C1"}, 选用="C1"),
            bom_row(2, "按键", "K1,K2", **{"Supplier Part": "C9", "Manufacturer Part": "SKR"}, 备注="淘宝"),
            bom_row(1, "锅仔片", "K3"),
        ],
        "P29-V1.3.1.xlsx",
    )
    lamp = make_sheet([bom_row(2, "LED", "D1,D2", **{"Supplier Part": "C2"})], "P0-灯.xlsx")
    result = import_bom(tmp_path, console, lamp)
    assert result.output.splitlines() == [
        "P0-灯 | 雪花灯 | 241201：BOM 1 行，新增 1，改动 0，删去 0",
        "已导入的料，现有库存够做 50 套",
        "不缺料",
        "",
        "P29-V1.3.1 | 掌机 | 260131：BOM 1 行，新增 1，改动 0，删去 0",
        "已导入的料，现有库存够做 1 套",
        "按 5 套，缺 1 种：",
        "  C1 1kΩ：需要 35，库存 10，在途 3，缺 22",
        "还没有买过，每套要用：",
        "  C9 SKR ×2（K1,K2），淘宝",
        "没有编号，在整理表中补上再导入：",
        "  锅仔片 ×1（K3）",
    ]
    assert [p["IPN"] for p in inv.rows["part/"][2:]] == ["P0-灯", "P29-V1.3.1"]


def test_import_bom_uploads_pictures_named_after_the_board(tmp_path, make_sheet, monkeypatch):
    inv = bom.FakeInvenTree()
    inv.part("C2", stock=100)
    monkeypatch.setattr(cli, "_client", lambda: inv)
    pictures = tmp_path / "pictures"
    pictures.mkdir()
    for side in ("顶视图", "底视图"):
        (pictures / f"P0-灯_241201_Y4_{side}.png").write_bytes(PNG)
    sheets = [
        make_sheet([bom_row(1, "LED", "D1", **{"Supplier Part": "C2"})], f"{n}.xlsx") for n in ("P0-灯", "P29-V1.3.1")
    ]
    result = import_bom(tmp_path, *sheets, "--images", pictures)
    lamp, console = (line for line in result.output.split("\n\n"))
    assert "已上传图片 3 张" in lamp
    assert "没有找到图片：P29-V1.3.1_260131_Y35_顶视图.png、P29-V1.3.1_260131_Y35_底视图.png、" in console
    again = import_bom(tmp_path, sheets[0], "--images", pictures)
    assert "图片" not in again.output
    inv.writes.clear()
    for content in (PNG[:-1], PNG[1:]):
        (pictures / "P29-V1.3.1_260601_Y4_底视图.png").write_bytes(content)
        broken = import_bom(tmp_path, *sheets, "--images", pictures)
        assert "P29-V1.3.1_260601_Y4_底视图.png：不是完整的 PNG 图片" in broken.output
        assert (broken.exit_code, inv.writes) == (1, [])


def test_import_bom_checks_everything_before_connecting(tmp_path, make_sheet, monkeypatch):
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    good = make_sheet([bom_row(1, "x", "R1")], "P0-灯.xlsx")
    bad = make_sheet([bom_row(1, "x", "R1", 选用="富捷")], "P29-V1.3.1.xlsx")
    unknown = make_sheet([bom_row(1, "x", "R1")], "P9-V1.xlsx")
    twice = make_sheet([bom_row(1, "x", "R1")], "copy/P0-灯.xlsx")
    for files, message in (
        ((good, bad), "P29-V1.3.1.xlsx 第 2 行"),
        ((good, unknown), "索引中没有编号为 P9-V1 的板"),
        ((good, twice), "两份整理表都是 P0-灯"),
        ((good,), "需要设置"),
    ):
        result = import_bom(tmp_path, *files)
        assert (result.exit_code, message in result.output) == (1, True), result.output
    result = import_bom(tmp_path, good, accounts=())
    assert "没有给出账号 1 的收货人" in result.output


def test_import_bom_lists_numbers_that_do_not_match(tmp_path, make_sheet, monkeypatch):
    inv = bom.FakeInvenTree()
    inv.part("C1", stock=50)
    monkeypatch.setattr(cli, "_client", lambda: inv)
    rows = [
        bom_row(1, "10uF", "C1", **{"Supplier Part": "C7"}, 选用="C1"),
        bom_row(2, "1uF", "C2,C3", **{"Supplier Part": "C7"}, 备注="淘宝"),
        bom_row(1, "x", "U1", 选用="C1"),
        bom_row(1, "电池"),
    ]
    result = import_bom(tmp_path, make_sheet(rows, "P0-灯.xlsx"))
    assert result.output.splitlines()[1:] == [
        "已导入的料，现有库存够做 25 套",
        "没有编号，在整理表中补上再导入：",
        "  电池 ×1",
        "编号与值对不上，在「选用」中填对的再导入：",
        "  1uF ×2（C2,C3），编号 C7 同时用在 10uF、1uF 上，淘宝",
    ]
    assert "<p>编号 C7 同时用在 10uF、1uF 上；淘宝</p>" in str(inv.rows["note/"])


def test_import_bom_shows_what_other_lines_have_taken(tmp_path, make_sheet, monkeypatch):
    inv = bom.FakeInvenTree()
    inv.part("C1", stock=5)
    inv.part("C2")
    inv.part("C3")
    monkeypatch.setattr(cli, "_client", lambda: inv)
    rows = [bom_row(1, "x", f"R{i}", **{"Supplier Part": f"C{i}"}, 选用="C1") for i in (2, 3)]
    result = import_bom(tmp_path, make_sheet(rows, "P0-灯.xlsx"))
    assert "需要 5，库存 5，在途 0，缺 5（5 已分给别的行）" in result.output


def test_import_bom_writes_nothing_when_one_board_is_wrong(tmp_path, make_sheet, monkeypatch):
    inv = bom.FakeInvenTree()
    inv.part("C1")
    inv.part("C2")
    monkeypatch.setattr(cli, "_client", lambda: inv)
    part = {"Supplier Part": "C1"}
    good = make_sheet([bom_row(1, "x", "R1", **part)], "P0-灯.xlsx")
    bad = make_sheet([bom_row(1, "x", "R1", **part, 选用="C2"), bom_row(1, "y", "R2", **part)], "P29-V1.3.1.xlsx")
    result = import_bom(tmp_path, good, bad)
    assert "Error: P29-V1.3.1：整理表第 2、3 行都用 C1，但选用的替代料不同" in result.output
    assert (result.exit_code, inv.writes) == (1, [])
    fine = make_sheet([bom_row(1, "x", "R1", **part)], "P29-V1.3.1.xlsx")
    inv._add("part/", {"IPN": "P29-V1.3.1", "revision": "260131"})
    result = import_bom(tmp_path, good, fine)
    assert "P29-V1.3.1 的零件不是装配件" in result.output
    assert (result.exit_code, inv.writes) == (1, [])


def test_import_bom_usage(tmp_path, make_sheet):
    sheet = make_sheet([bom_row(1, "x", "R1")], "P0-灯.xlsx")
    for result, message in (
        (import_bom(tmp_path, sheet, accounts=("甲",)), "编号=收货人"),
        (import_bom(tmp_path, sheet, "--sets", "0"), "--sets"),
    ):
        assert (result.exit_code, message in result.output) == (2, True), result.output
