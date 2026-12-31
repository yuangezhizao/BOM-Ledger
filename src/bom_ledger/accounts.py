"""InvenTree 的账号分配：作者与命令导入各用一个账号，操作记录中能分清是谁做的（docs/superpowers/specs/2026-12-24-taobao-orders-design.md §3.6）。"""

from dataclasses import dataclass

from bom_ledger.inventree_client import Client

IMPORTER = "bom-ledger"
IMPORT_GROUP = "导入"
_ALL = ("view", "add", "change", "delete")
_EDIT = ("view", "add", "change")
_VIEW = ("view",)
# 对象类别到权限；没有列出的类别没有权限，也不给「管理」（admin）。运费被退回、在途时退款时，要删采购单的附加行与商品行；
# BOM 改动后要删行与替代料。
IMPORT_RULES = {
    "part_category": _EDIT,
    "part": _EDIT,
    "bom": _ALL,
    "stock_location": _VIEW,
    "stock": _EDIT,
    "purchase_order": _ALL,
}


@dataclass
class AccountsResult:
    changed: int = 0
    token: str | None = None


def ensure_accounts(client: Client, username: str, new_token: bool = False) -> AccountsResult:
    """幂等建作者的账号（超级管理员）与 bom-ledger（组「导入」）；bom-ledger 的令牌只在新建账号或 new_token 时生成。

    新建的作者账号没有密码，由作者用已有的管理员登录网页设置。需要超级管理员的令牌。
    """
    if username == IMPORTER:
        raise ValueError(f"{IMPORTER} 是导入用的账号，不能设为超级管理员；--user 填自己的用户名")
    result = AccountsResult()
    _ensure_user(client, username, {"is_superuser": True, "is_staff": True}, None, result)
    importer, created = _ensure_user(
        client,
        IMPORTER,
        {"is_superuser": False, "is_staff": True},
        _ensure_group(client, IMPORT_GROUP, IMPORT_RULES, result),
        result,
    )
    if created or new_token:
        number = len(client.list("user/tokens/", all_users=True, user=importer)) + 1
        result.token = client.post("user/tokens/", {"name": f"{IMPORTER}-{number}", "user": importer})["token"]
    return result


def _ensure_group(client: Client, name: str, rules: dict[str, tuple[str, ...]], result: AccountsResult) -> int:
    group = client.find_one("user/group/", "name", name)
    if group is None:
        group = client.post("user/group/", {"name": name})
        result.changed += 1
    for rule in client.list("user/ruleset/", group=group["pk"]):
        wanted = {f"can_{action}": action in rules.get(rule["name"], ()) for action in _ALL}
        if any(rule[key] != value for key, value in wanted.items()):
            client.patch(f"user/ruleset/{rule['pk']}/", wanted)
            result.changed += 1
    return group["pk"]


def _ensure_user(
    client: Client, username: str, flags: dict[str, bool], group: int | None, result: AccountsResult
) -> tuple[int, bool]:
    """账号已有的其他组不改。InvenTree 新建账号时不接受 is_staff 与 is_superuser，要另外改。"""
    user = client.find_one("user/", "username", username)
    created = user is None
    if created:
        user = client.post("user/", {"username": username, "first_name": "", "last_name": "", "email": ""})
        result.changed += 1
        user = client.get(f"user/{user['pk']}/")
    changes: dict = {name: value for name, value in flags.items() if user[name] != value}
    groups = {g["pk"] for g in user["groups"]}
    if group is not None and group not in groups:
        changes["group_ids"] = sorted(groups | {group})
    if changes:
        client.patch(f"user/{user['pk']}/", changes)
        result.changed += 1
    return user["pk"], created
