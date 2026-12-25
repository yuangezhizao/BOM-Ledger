import pytest

from bom_ledger.accounts import IMPORTER, ensure_accounts


def test_the_importer_cannot_be_made_a_superuser():
    with pytest.raises(ValueError, match="bom-ledger 是导入用的账号"):
        ensure_accounts(None, IMPORTER)
