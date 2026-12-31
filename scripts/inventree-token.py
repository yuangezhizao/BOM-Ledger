"""取一次性 InvenTree 的 API 令牌并打印：.venv/bin/python scripts/inventree-token.py [令牌名称]。

只用于开发与 CI 的实例，账号由 scripts/inventree-dev.sh 建；地址取自 INVENTREE_API_HOST，默认 http://localhost。
InvenTree 1.8.0 的新实例不能再用 curl -u 取令牌，官方库改为先登录再换取
（docs/superpowers/specs/2026-12-29-inventree-1.8.0-upgrade-design.md §2.5）。
同名的令牌再次请求时旧的立即失效，所以默认每次用不同的名称。
"""

import logging
import os
import re
import sys
import time

from inventree.api import InvenTreeAPI

host = os.environ.get("INVENTREE_API_HOST") or "http://localhost"
name = sys.argv[1] if len(sys.argv) > 1 else f"agent-{time.time_ns()}"
# 官方库优先用环境变量中的令牌，不去登录；上次取的令牌可能属于另一个实例。
os.environ.pop("INVENTREE_API_TOKEN", None)


def _reason_only(record: logging.LogRecord) -> bool:
    """官方库取不到令牌时把整个响应写在冒号之后，其中可能有令牌，而 CI 这时还没有打码；只留冒号之前的原因。"""
    record.msg, record.args = record.getMessage().split(":", 1)[0], ()
    return True


logging.getLogger("inventree").addFilter(_reason_only)
try:
    token = InvenTreeAPI(host, username="admin", password="dev-admin-pass", token_name=name).token
except Exception as exc:  # noqa: BLE001 官方库建连失败时抛出的异常类型各不相同
    sys.exit(f"取令牌失败（{host}）：{exc}；检查实例是否在运行、地址与账号是否正确")
if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
    sys.exit(f"取令牌失败（{host}）：没有返回令牌，或返回的不是单行可见字符")
print(token)
