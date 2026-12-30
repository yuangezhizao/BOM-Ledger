import openpyxl
from click.testing import CliRunner

from bom_ledger import cli
from bom_ledger.cli import main
from bom_ledger.image_sync import ImageSyncResult
from bom_ledger.orders_sync import OrderSyncResult
from bom_ledger.taobao_map import update_map
from bom_ledger.taobao_orders import read_hars
from bom_ledger.taobao_sync import TaobaoSyncResult
from tests.conftest import bom_row
from tests.taobao import item, order, write_har
from tests.unit.test_orders_sync import BASICS, FakeInvenTree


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
