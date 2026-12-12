import openpyxl
from click.testing import CliRunner

from bom_ledger.cli import main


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
