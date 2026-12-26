import pytest

from bom_ledger.config import ConfigError, load_settings


def test_token_is_not_in_repr():
    settings = load_settings(
        {"INVENTREE_API_HOST": " http://inventree.local ", "INVENTREE_API_TOKEN": "inv-secret-token\n"}
    )
    assert (settings.inventree_host, settings.inventree_token) == ("http://inventree.local", "inv-secret-token")
    assert "inv-secret-token" not in repr(settings)


@pytest.mark.parametrize(
    "env",
    [
        {"INVENTREE_API_HOST": "  ", "INVENTREE_API_TOKEN": "t"},
        {"INVENTREE_API_HOST": "http://inventree.local", "INVENTREE_API_TOKEN": " \t\n"},
    ],
)
def test_whitespace_only_values_are_missing(env):
    with pytest.raises(ConfigError):
        load_settings(env)


@pytest.mark.parametrize(
    "token",
    ["inv-secret\npart2", "inv-secret part2", "inv-secret\x00part2", "inv-secret令牌"],
    ids=["newline", "space", "control", "non-ascii"],
)
def test_token_with_characters_outside_visible_ascii_is_rejected(token):
    with pytest.raises(ConfigError, match="INVENTREE_API_TOKEN") as info:
        load_settings({"INVENTREE_API_HOST": "http://inventree.local", "INVENTREE_API_TOKEN": token})
    assert "inv-secret" not in str(info.value)
