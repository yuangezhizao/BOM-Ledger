from click.testing import CliRunner

from bom_ledger.cli import main


def test_version():
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == "bom-ledger, version 0.1.0"
