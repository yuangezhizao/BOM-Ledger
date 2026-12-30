import requests
from inventree.api import InvenTreeAPI

FORBIDDEN_HINT = (
    "令牌所属的账号没有这项权限：setup 与 accounts 用超级管理员的令牌，导入用 bom-ledger 的令牌（docs/deploy.md §3）"
)


class InvenTreeError(RuntimeError):
    pass


class Client:
    """官方 InvenTreeAPI 的薄封装；路径相对于 /api/，开头不带斜杠（如 "part/"）。"""

    def __init__(self, api: InvenTreeAPI):
        self.api = api

    @classmethod
    def connect(cls, host: str, token: str) -> "Client":
        # 官方库建连失败时抛出的异常类型各不相同（拒绝连接、认证失败、超时、地址格式），且端口不通也报认证失败。
        try:
            return cls(InvenTreeAPI(host, token=token, timeout=120))
        except Exception as exc:  # noqa: BLE001
            raise InvenTreeError(f"连接 InvenTree {host} 失败（{exc}）；检查地址、端口、防火墙与 API 令牌") from None

    def _call(self, method: str, /, *args, **kwargs):
        # 官方库的 HTTPError 信息带请求头，其中有 API 令牌。
        try:
            return getattr(self.api, method)(*args, **kwargs)
        except requests.exceptions.HTTPError as exc:
            detail = exc.args[0] if exc.args else None
            if not isinstance(detail, dict):
                raise InvenTreeError(f"InvenTree {method.upper()} 请求失败") from None
            hint = f"；{FORBIDDEN_HINT}" if str(detail.get("status_code")) == "403" else ""
            raise InvenTreeError(
                f"{detail.get('method')} {detail.get('url')} -> {detail.get('status_code')}: {detail.get('body')}{hint}"
            ) from None
        except requests.exceptions.RequestException as exc:
            raise InvenTreeError(
                f"InvenTree {method.upper()} {args[0]} 请求失败（{type(exc).__name__}）；检查网络后重新执行"
            ) from None

    def list(self, path: str, **params) -> list[dict]:
        """不带 limit 时 InvenTree 返回全量列表；带 limit 时返回分页结果，按 offset 取到最后一页。"""
        data = self.get(path, **params)
        if not isinstance(data, dict) or "results" not in data:
            return data
        start = int(params.get("offset", 0))
        items = [*data["results"]]
        while data.get("next") and data["results"]:
            data = self.get(path, **{**params, "offset": start + len(items)})
            items += data["results"]
        return items

    def get(self, path: str, **params):
        # 官方库在没有响应或 JSON 解码失败时只记日志并返回 None。
        data = self._call("get", path, params=params)
        if data is None:
            raise InvenTreeError(f"GET {path} 失败")
        return data

    def post(self, path: str, data: dict) -> dict:
        result = self._call("post", path, data)
        if result is None:
            raise InvenTreeError(f"POST {path} 失败")
        return result

    def patch(self, path: str, data: dict) -> dict:
        result = self._call("patch", path, data)
        if result is None:
            raise InvenTreeError(f"PATCH {path} 失败")
        return result

    def upload(self, path: str, field: str, name: str, content: bytes) -> dict:
        """把文件写进对象的一个字段，如零件的图片；name 是存在 InvenTree 中的文件名。"""
        result = self._call("patch", path, {}, files={field: (name, content)})
        if result is None:
            raise InvenTreeError(f"PATCH {path} 失败")
        return result

    def attach(self, model_type: str, model_id: int, name: str, content: bytes, comment: str) -> dict:
        """上传一个附件，返回保存后的附件。"""
        # 官方库的 post 在带文件时仍把数据作为 json 传，请求中会没有 model_type 等，所以直接用 request
        data = {"model_type": model_type, "model_id": model_id, "comment": comment}
        response = self._call("request", "attachment/", method="post", data=data, files={"attachment": (name, content)})
        if response is None:
            raise InvenTreeError("POST attachment/ 失败")
        return response.json()

    def delete(self, path: str) -> None:
        # 官方库的 delete 在非 204 时只记日志，返回响应；没有响应时返回 None。
        response = self._call("delete", path)
        if response is None or response.status_code != 204:
            raise InvenTreeError(f"DELETE {path} 失败（{getattr(response, 'status_code', '无响应')}）")

    def find_one(self, path: str, field: str, value, **params) -> dict | None:
        """按一个字段精确匹配；InvenTree 的部分列表过滤（如 IPN）不是精确匹配。"""
        if value is None:
            return None
        return next(
            (
                item
                for item in self.list(path, **params)
                if item.get(field) is not None and str(item[field]) == str(value)
            ),
            None,
        )
