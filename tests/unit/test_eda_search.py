import pytest
import requests

from bom_ledger import eda_search
from bom_ledger.eda_search import Candidate, EdaSearch, parse

ITEM = {
    "product_code": "C88000000001",
    "attributes": {
        "Manufacturer Part": "ES8311",
        "Manufacturer": "Everest-semi(顺芯)",
        "Supplier Footprint": "QFN-20-EP(3x3)",
        "LCSC Part Name": "低功耗单声道音频编解码器",
    },
    "tags": {"parent_tag": {"name_cn": "通信接口芯片"}, "child_tag": {"name_cn": "音频接口芯片"}},
}
FOUND = Candidate(
    "C88000000001", "ES8311", "Everest-semi(顺芯)", "QFN-20-EP(3x3)", "音频接口芯片", "低功耗单声道音频编解码器"
)


class Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_parse_keeps_only_products_with_a_c_code():
    assert parse(
        {"result": [ITEM, {"attributes": {}}, {"product_code": "C88000000002", "attributes": None, "tags": []}]}
    ) == [FOUND, Candidate("C88000000002", "", "", "", "", "")]
    assert parse({"success": False}) == []


def test_results_are_cached_on_disk(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(eda_search, "INTERVAL", 0)
    monkeypatch.setattr(
        requests.Session,
        "get",
        lambda self, url, **kw: calls.append(kw["params"]["wd"]) or Response({"result": [ITEM]}),
    )
    path = tmp_path / "cache" / "eda.json"
    assert EdaSearch(path)("ES8311") == [FOUND]
    assert EdaSearch(path)("ES8311") == [FOUND]
    assert calls == ["ES8311"]


@pytest.mark.parametrize("error", [requests.ConnectionError("断网"), ValueError("不是 JSON")])
def test_failures_are_not_cached_and_stop_after_three(tmp_path, monkeypatch, error):
    calls = []

    def fail(self, url, **kwargs):
        calls.append(url)
        raise error

    monkeypatch.setattr(eda_search, "INTERVAL", 0)
    monkeypatch.setattr(requests.Session, "get", fail)
    search = EdaSearch(tmp_path / "eda.json")
    assert [search(word) for word in ("ES8311", "ES7210", "ES8388", "ES8156", "ES8311")] == [None] * 5
    assert len(calls) == 3
    assert not (tmp_path / "eda.json").exists()
