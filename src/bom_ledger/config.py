import os
from dataclasses import dataclass, field


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    inventree_host: str
    inventree_token: str = field(repr=False)


def load_settings(env: dict | None = None) -> Settings:
    env = os.environ if env is None else env
    host, token = (env.get("INVENTREE_API_HOST") or "").strip(), (env.get("INVENTREE_API_TOKEN") or "").strip()
    if not host or not token:
        raise ConfigError("需要设置 INVENTREE_API_HOST 与 INVENTREE_API_TOKEN")
    # 令牌夹换行时，requests 拒绝请求头并把整个令牌写进异常信息。
    if not all("!" <= c <= "~" for c in token):
        raise ConfigError("INVENTREE_API_TOKEN 只能含可见的 ASCII 字符，检查复制时是否混入了空格或换行")
    return Settings(inventree_host=host, inventree_token=token)
