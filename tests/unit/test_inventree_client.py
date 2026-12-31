import pytest
import requests

from bom_ledger import inventree_client
from bom_ledger.inventree_client import Client, InvenTreeError


def _http_error(method):
    return requests.exceptions.HTTPError(
        {
            "detail": "Error occurred during API request",
            "url": "http://inventree.test/api/part/",
            "method": method,
            "status_code": 400,
            "body": '{"name": ["This field is required."]}',
            "headers": {"AUTHORIZATION": "Token secret-token"},
            "data": {"name": ""},
        }
    )


class FailingApi:
    def get(self, url, **kwargs):
        raise _http_error("GET")

    def post(self, url, data, **kwargs):
        raise _http_error("POST")

    def patch(self, url, data, **kwargs):
        raise _http_error("PATCH")

    def delete(self, url, **kwargs):
        raise _http_error("DELETE")

    def request(self, url, **kwargs):
        raise _http_error(kwargs["method"].upper())


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.list("part/"),
        lambda c: c.get("part/1/"),
        lambda c: c.post("part/", {"name": ""}),
        lambda c: c.patch("part/1/", {"name": ""}),
        lambda c: c.upload("part/1/", "image", "C1.jpg", b"x"),
        lambda c: c.attach("part", 1, "a.png", b"x", "备注"),
        lambda c: c.delete("part/1/"),
    ],
    ids=["list", "get", "post", "patch", "upload", "attach", "delete"],
)
def test_http_error_does_not_leak_token(call):
    with pytest.raises(InvenTreeError) as info:
        call(Client(FailingApi()))
    exc = info.value
    assert "secret-token" not in str(exc)
    assert "400" in str(exc)
    assert exc.__cause__ is None and exc.__suppress_context__


@pytest.mark.parametrize(("status", "hinted"), [(403, True), (400, False)])
def test_forbidden_tells_which_account_to_use(status, hinted):
    class Api:
        def patch(self, url, data, **kwargs):
            raise requests.exceptions.HTTPError({"method": "PATCH", "url": url, "status_code": status, "body": "{}"})

    with pytest.raises(InvenTreeError) as info:
        Client(Api()).patch("part/1/", {})
    assert ("导入用 bom-ledger 的令牌" in str(info.value)) is hinted


def test_http_error_without_detail_dict_uses_generic_message():
    class Api:
        def get(self, url, **kwargs):
            raise requests.exceptions.HTTPError("Token secret-token")

    with pytest.raises(InvenTreeError) as info:
        Client(Api()).get("part/")
    assert "secret-token" not in str(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__


@pytest.mark.parametrize(
    "error",
    [
        ConnectionRefusedError("Could not connect to InvenTree server"),
        ConnectionError("Authentication at InvenTree server failed"),
        requests.exceptions.ReadTimeout("Read timed out"),
        Exception("Host 'inventree.test' supplied without valid scheme"),
    ],
    ids=["refused", "auth", "timeout", "scheme"],
)
def test_connect_failure_raises_one_line_error(monkeypatch, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(inventree_client, "InvenTreeAPI", fail)
    with pytest.raises(InvenTreeError, match=r"http://inventree\.test.*地址、端口、防火墙与 API 令牌") as info:
        Client.connect("http://inventree.test", "secret-token")
    assert info.value.__cause__ is None and info.value.__suppress_context__


@pytest.mark.parametrize(
    "error",
    [
        requests.exceptions.ConnectionError("Max retries exceeded with url: /api/part/"),
        requests.exceptions.ReadTimeout("Read timed out"),
        requests.exceptions.InvalidJSONError("Response content-type is not JSON"),
    ],
    ids=["disconnected", "timeout", "not-json"],
)
def test_request_failure_raises_one_line_error(error):
    class Api:
        def get(self, url, **kwargs):
            raise error

    with pytest.raises(InvenTreeError, match=rf"GET part/ 请求失败（{type(error).__name__}）.*检查网络") as info:
        Client(Api()).get("part/")
    assert info.value.__cause__ is None and info.value.__suppress_context__


class NoneApi:
    def get(self, url, **kwargs):
        return None

    def patch(self, url, data, **kwargs):
        return None

    def request(self, url, **kwargs):
        return None


def test_upload_without_a_decoded_response_raises():
    with pytest.raises(InvenTreeError, match="PATCH part/1/"):
        Client(NoneApi()).upload("part/1/", "image", "C1.jpg", b"x")


@pytest.mark.parametrize("call", [lambda c: c.get("part/1/"), lambda c: c.list("part/")], ids=["get", "list"])
def test_get_without_a_decoded_response_raises(call):
    with pytest.raises(InvenTreeError, match="GET part/"):
        call(Client(NoneApi()))


class PagedApi:
    def __init__(self, items, page):
        self.items, self.page, self.calls = items, page, []

    def get(self, url, params=None, **kwargs):
        params = params or {}
        self.calls.append(dict(params))
        if "limit" not in params:
            return list(self.items)
        start = int(params.get("offset", 0))
        end = start + self.page
        return {
            "count": len(self.items),
            "next": f"http://x/api/{url}?offset={end}" if end < len(self.items) else None,
            "previous": None,
            "results": self.items[start:end],
        }


def test_list_returns_an_unpaginated_list_as_is():
    api = PagedApi([{"pk": i} for i in range(5)], page=2)
    assert Client(api).list("part/") == [{"pk": i} for i in range(5)]


def test_list_follows_pagination_until_the_last_page():
    api = PagedApi([{"pk": i} for i in range(5)], page=2)
    assert Client(api).list("part/", limit=2) == [{"pk": i} for i in range(5)]
    assert [call.get("offset", 0) for call in api.calls] == [0, 2, 4]


def test_find_one_does_not_match_a_missing_field_against_the_string_none():
    class Api:
        def get(self, url, **kwargs):
            return [{"pk": 1, "IPN": None}, {"pk": 2, "IPN": "None"}]

    assert Client(Api()).find_one("part/", "IPN", "None")["pk"] == 2
    assert Client(Api()).find_one("part/", "IPN", None) is None


@pytest.mark.parametrize(("response", "message"), [(None, "无响应"), (type("R", (), {"status_code": 403})(), "403")])
def test_delete_without_a_204_raises(response, message):
    class Api:
        def delete(self, url, **kwargs):
            return response

    with pytest.raises(InvenTreeError, match=rf"DELETE order/po-extra-line/1/ 失败（{message}）"):
        Client(Api()).delete("order/po-extra-line/1/")


def test_delete_returns_on_204():
    class Api:
        def delete(self, url, **kwargs):
            return type("R", (), {"status_code": 204})()

    assert Client(Api()).delete("order/po-extra-line/1/") is None


def test_attach_without_a_response_raises():
    with pytest.raises(InvenTreeError, match="POST attachment/ 失败"):
        Client(NoneApi()).attach("part", 1, "a.png", b"x", "备注")


def test_attach_sends_the_owner_with_the_file():
    class Response:
        def __init__(self, sent):
            self.sent = sent

        def json(self):
            return self.sent

    class Api:
        def request(self, url, **kwargs):
            return Response({"url": url, **kwargs})

    assert Client(Api()).attach("part", 1, "a.png", b"x", "备注") == {
        "url": "attachment/",
        "method": "post",
        "data": {"model_type": "part", "model_id": 1, "comment": "备注"},
        "files": {"attachment": ("a.png", b"x")},
    }


def test_upload_sends_the_file_under_the_given_name():
    class Api:
        def patch(self, url, data, **kwargs):
            return {"url": url, "data": data, **kwargs}

    assert Client(Api()).upload("part/1/", "image", "C1.jpg", b"x") == {
        "url": "part/1/",
        "data": {},
        "files": {"image": ("C1.jpg", b"x")},
    }
