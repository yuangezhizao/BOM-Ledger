"""把一块板的整理表写进 InvenTree（docs/superpowers/specs/2026-12-28-bom-import-design.md §3.3–§3.7）。"""

import html
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from time import sleep

from bom_ledger.boards import WEB_ADDRESS, Board, PcbOrder, check_accounts, pictures
from bom_ledger.bom_lines import BomLine, Unbought, one_line, plan_lines
from bom_ledger.bom_sheet import BomRow
from bom_ledger.bom_shortage import Shortage, buildable, shortages
from bom_ledger.inventree_client import Client, InvenTreeError
from bom_ledger.orders_sync import PART_MODEL, ensure_templates
from bom_ledger.setup_data import LCSC_SUPPLIER, ensure_category

PROJECT_ROOT = "项目"
NOTE_TITLE = "还没有买过的料"
# 工具写的备注的标题；作者自己写的备注可能只是开头相同
_OWN_NOTE = re.compile(rf"{NOTE_TITLE}（\d+ 行）")
# 采购单的状态：待下单、暂挂
UNPLACED = (10, 25)
# 会改验证状态的后台任务
_BOM_TASKS = ("part.tasks.check_bom_valid", "part.tasks.validate_bom")
# 附件的对象类型写法与参数、备注的 part.part 不同
ATTACHMENT_MODEL = "part"
# 项目号只写数字，InvenTree 才按数值排序；写成 P11 时会排在 P2 前面（spec §2.8）
PARAMETERS = (
    "项目号",
    "板子",
    "PCB 下单",
    "PCB 片数",
    "PCB 实付",
    "板子层数",
    "成品板厚",
    "阻焊颜色",
    "焊盘喷镀",
    "收货人",
    "没买过的料",
    "Jira",
    "OSHWHub",
)
_NOTE_COLUMNS = ("料", "编号", "位号", "每套", "备注")
WAIT_SECONDS = 60
_LINK_LENGTH = 2000
_PNG = (b"\x89PNG\r\n\x1a\n", b"\x00\x00\x00\x00IEND\xaeB`\x82")


@dataclass
class BomSyncResult:
    part: int
    created: bool = False
    lines: int = 0
    added: int = 0
    changed: int = 0
    removed: int = 0
    links: int = 0
    """补上手册链接的元件数。"""
    pictures: int = 0
    """本次上传的图片数，主图与附件各算一张。"""
    missing_pictures: list[str] = field(default_factory=list)
    unbought: list[Unbought] = field(default_factory=list)
    short: list[Shortage] = field(default_factory=list)
    buildable: int = 0


def read_parts(client: Client) -> dict[str, dict]:
    """编号到零件，几块板共用。IPN 可以在网页中改，所以立创的 C 编号以供应商零件的 SKU 为准（PR1 spec Q6）。

    一个零件有两个编号时，两个都能查到它；code 是统一使用的那一个。
    """
    rows = [part for part in client.list("part/") if not part["assembly"]]
    by_pk = {part["pk"]: part for part in rows}
    _leave_out_unplaced(client, by_pk)
    parts = {part["IPN"]: part for part in rows if part["IPN"]}
    if lcsc := client.find_one("company/", "name", LCSC_SUPPLIER, is_supplier=True):
        for sp in client.list("company/part/", supplier=lcsc["pk"]):
            if sp["part"] in by_pk:
                parts[sp["SKU"]] = by_pk[sp["part"]]
    for code, part in parts.items():
        part.setdefault("code", code)
    return parts


def _leave_out_unplaced(client: Client, by_pk: dict[int, dict]) -> None:
    """InvenTree 的在途数量包括还没有下单与暂挂的采购单，从中减去（spec §2.4）。"""
    for status in UNPLACED:
        for line in client.list("order/po-line/", order_status=status):
            part = by_pk.get(line["internal_part"])
            if part is None or (left := Decimal(str(line["quantity"])) - Decimal(str(line["received"]))) <= 0:
                continue
            pack = client.get(f"company/part/{line['part']}/")["pack_quantity_native"]
            part["ordering"] = Decimal(str(part["ordering"])) - left * Decimal(str(pack))


def check_board(
    client: Client, board: Board, rows: list[BomRow], parts: dict[str, dict], images: Path | None = None
) -> None:
    """写入任何一块板之前，先把能发现的错误都报出来。"""
    _plan(board, rows, parts)
    _find_boards(client, board)
    for picture in (picture for order in board.orders for picture in pictures(board, order)):
        if images and (path := images / picture.file).exists() and not _is_whole_png(path):
            raise ValueError(f"{path}：不是完整的 PNG 图片，重新下载")


def _is_whole_png(path: Path) -> bool:
    """看开头与结尾；InvenTree 不检查附件的内容，坏的也会存下，以后不再上传。"""
    content = path.read_bytes()
    return content.startswith(_PNG[0]) and content.endswith(_PNG[1])


def _plan(board: Board, rows: list[BomRow], parts: dict[str, dict]) -> tuple[list[BomLine], list[Unbought]]:
    try:
        lines, unbought = plan_lines(rows, {code: part["code"] for code, part in parts.items()})
    except ValueError as exc:
        raise ValueError(f"{board.ipn}：{exc}") from None
    for code in dict.fromkeys(code for line in lines for code in (line.main, *line.substitutes)):
        if parts[code].get("component") is False:
            raise ValueError(f"{board.ipn}：零件 {code} 在 InvenTree 中关掉了「组件」，不能放进 BOM；先打开它")
    return lines, unbought


def sync_bom(
    client: Client,
    parts: dict[str, dict],
    board: Board,
    rows: list[BomRow],
    sets: int,
    names: Mapping[int, str],
    images: Path | None = None,
) -> BomSyncResult:
    """幂等写入一块板：装配件、BOM、参数、备注、手册链接与验证状态，返回改动与缺料。以整理表为准。

    names 是嘉立创账号的编号到收货人，images 是仿真图的目录，已有的图不覆盖。写入的顺序固定，中断后再运行能接着完成。
    """
    lines, unbought = _plan(board, rows, parts)
    parameters = _parameters(board, len(unbought), names)
    complete = bool(lines) and not unbought
    existing, older = _find_boards(client, board)
    if existing and complete:
        # 上次中断时没做完的标记任务会把 BOM 行写回旧的内容
        _settle(client, existing["pk"])
    elif existing:
        # 先撤销再写别的，中途出错时也不会显示已验证
        _set_validated(client, existing["pk"], False)
    part = _write_board(client, board, len(unbought), existing, older)
    result = BomSyncResult(part, existing is None, len(lines), unbought=unbought)
    _write_lines(client, part, lines, parts, result)
    _write_parameters(client, part, parameters)
    if images:
        _write_pictures(client, part, board, names, images, result)
    _write_note(client, part, unbought)
    _fill_links(client, lines, parts, result)
    if complete:
        _set_validated(client, part, True)
    stock, ordering = ({code: Decimal(str(p[key])) for code, p in parts.items()} for key in ("in_stock", "ordering"))
    result.short = shortages(lines, stock, ordering, sets)
    result.buildable = buildable(lines, stock)
    return result


def _parameters(board: Board, unbought: int, names: Mapping[int, str]) -> dict[str, str]:
    check_accounts([board], names)
    values = (
        board.project,
        board.board,
        "、".join(_order_text(o, names) for o in board.orders),
        str(board.pieces),
        _plain(sum(o.paid for o in board.orders)),
        _each(o.layers for o in board.orders),
        _each(o.thickness for o in board.orders),
        _each(o.color for o in board.orders),
        _each(o.finish for o in board.orders),
        _each(names[o.account] for o in board.orders),
        str(unbought),
        board.jira,
        board.link,
    )
    return dict(zip(PARAMETERS, values, strict=True))


def _order_text(order: PcbOrder, names: Mapping[int, str]) -> str:
    return f"{order.ordered_at} ×{order.pieces}（{names[order.account]} {order.number}）"


def _plain(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _each(values: Iterable[str]) -> str:
    """下过几次单就写几个值，相同的也写，按位置能对上「PCB 下单」中的哪一次。"""
    return "、".join(values)


def _saved(response: dict, sent: dict) -> dict:
    """InvenTree 忽略不认识的字段并照样返回成功，所以核对响应中的值。"""
    for key, value in sent.items():
        if response.get(key) != value:
            raise InvenTreeError(f"InvenTree 没有保存 {key}：写入 {value!r}，返回 {response.get(key)!r}")
    return response


def _find_boards(client: Client, board: Board) -> tuple[dict | None, dict | None]:
    """按编号找到这个版本与上一个版本的装配件，没有时为 None。"""
    same = [part for part in client.list("part/", IPN=board.ipn) if part["IPN"] == board.ipn]
    if any(not part["assembly"] for part in same):
        raise ValueError(f"InvenTree 中编号为 {board.ipn} 的零件不是装配件，不是由本工具建的；先改掉它的编号")
    existing = next((part for part in same if part["revision"] == board.revision), None)
    older = [part for part in same if (part["revision"] or "") < board.revision]
    return existing, max(older, key=lambda part: part["revision"] or "", default=None)


def _write_board(client: Client, board: Board, unbought: int, existing: dict | None, older: dict | None) -> int:
    """更新或新建装配件；已有的不改分类，作者可以自己归类。"""
    texts = {
        "name": one_line(board.name, 100),
        "link": board.link,
        "description": f"{board.board}；还有 {unbought} 行没有买过，见备注" if unbought else board.board,
    }
    if existing:
        if changes := {key: value for key, value in texts.items() if existing.get(key) != value}:
            _saved(client.patch(f"part/{existing['pk']}/", changes), changes)
        return existing["pk"]
    data = {
        **texts,
        "IPN": board.ipn,
        "revision": board.revision,
        "category": ensure_category(client, PROJECT_ROOT),
        "assembly": True,
        "component": False,
        "purchaseable": False,
        "salable": False,
    }
    if older:
        data["revision_of"] = older["pk"]
    return _saved(client.post("part/", data), data)["pk"]


def _write_lines(
    client: Client, part: int, lines: list[BomLine], parts: dict[str, dict], result: BomSyncResult
) -> None:
    existing: dict[int, dict] = {}
    extra = []
    for item in client.list("bom/", part=part, substitutes=True):
        if item["sub_part"] in existing:
            extra.append(item)
        else:
            existing[item["sub_part"]] = item
    for line in lines:
        main = parts[line.main]["pk"]
        values = {"quantity": line.quantity, "reference": ",".join(line.designators), "note": line.note}
        item = existing.pop(main, None)
        created = item is None
        changed = False
        if item is None:
            data = {"part": part, "sub_part": main, **values}
            item = {**_saved(client.post("bom/", data), data), "substitutes": []}
        elif changes := {key: value for key, value in values.items() if item[key] != value}:
            _saved(client.patch(f"bom/{item['pk']}/", changes), changes)
            changed = True
        changed |= _write_substitutes(client, item, {parts[code]["pk"] for code in line.substitutes} - {main})
        result.added += created
        result.changed += changed and not created
    for item in [*existing.values(), *extra]:
        client.delete(f"bom/{item['pk']}/")
        result.removed += 1


def _write_substitutes(client: Client, item: dict, wanted: set[int]) -> bool:
    current = {substitute["part"]: substitute["pk"] for substitute in item["substitutes"]}
    for part in sorted(wanted - current.keys()):
        client.post("bom/substitute/", {"bom_item": item["pk"], "part": part})
    for part in current.keys() - wanted:
        client.delete(f"bom/substitute/{current[part]}/")
    return wanted != current.keys()


def _write_parameters(client: Client, part: int, values: dict[str, str]) -> None:
    templates = ensure_templates(client, PART_MODEL, list(values))
    owner = {"model_type": PART_MODEL, "model_id": part}
    current = {parameter["template"]: parameter for parameter in client.list("parameter/", **owner)}
    for name, value in values.items():
        parameter = current.get(templates[name])
        if parameter is None:
            data = {"template": templates[name], **owner, "data": value}
            _saved(client.post("parameter/", data), data)
        elif parameter["data"] != value:
            _saved(client.patch(f"parameter/{parameter['pk']}/", {"data": value}), {"data": value})


def _write_pictures(
    client: Client, part: int, board: Board, names: Mapping[int, str], images: Path, result: BomSyncResult
) -> None:
    """每次下单的两面都放附件，首次的顶视图另作主图；主图与附件是各自的文件，不能共用一份。已有的不覆盖。"""
    main = None if client.get(f"part/{part}/")["image"] else pictures(board, board.orders[0])[0]
    attached = {a["filename"] for a in client.list("attachment/", model_type=ATTACHMENT_MODEL, model_id=part)}
    for order in board.orders:
        for picture in pictures(board, order):
            path = images / picture.file
            if picture.attachment in attached and picture != main:
                continue
            if not path.exists():
                result.missing_pictures.append(picture.file)
                continue
            content = path.read_bytes()
            if picture == main:
                client.upload(f"part/{part}/", "image", picture.file, content)
                result.pictures += 1
            if picture.attachment not in attached:
                comment = f"{picture.side}，{_order_text(order, names)}，{order.process}，实付 {_plain(order.paid)}"
                saved = client.attach(ATTACHMENT_MODEL, part, picture.attachment, content, comment)
                _saved(saved, {"filename": picture.attachment})
                result.pictures += 1


def _write_note(client: Client, part: int, unbought: list[Unbought]) -> None:
    """没有导入的行写在备注中，否则网页会以为料已经齐了；买齐后删去这条备注，别的备注不动。"""
    owner = {"model_type": PART_MODEL, "model_id": part}
    notes = [note for note in client.list("note/", **owner) if _OWN_NOTE.fullmatch(note["title"])]
    if not unbought:
        for note in notes:
            client.delete(f"note/{note['pk']}/")
        return
    values = {"title": f"{NOTE_TITLE}（{len(unbought)} 行）", "content": _note_content(unbought)}
    if not notes:
        _saved(client.post("note/", {**owner, **values}), values)
    elif any(notes[0][key] != value for key, value in values.items()):
        _saved(client.patch(f"note/{notes[0]['pk']}/", values), values)


def _note_content(unbought: list[Unbought]) -> str:
    """InvenTree 的备注是 HTML，Markdown 不会排版。"""

    def cells(tag: str, texts) -> str:
        return "".join(
            f"<{tag}><p>{html.escape(' '.join(str(text).split()), quote=False)}</p></{tag}>" for text in texts
        )

    rows = [cells("th", _NOTE_COLUMNS)]
    rows += [
        cells(
            "td", (u.label, u.code, ",".join(u.designators), u.quantity, "；".join(filter(None, (u.doubt, u.remark))))
        )
        for u in unbought
    ]
    return f"<table><tbody>{''.join(f'<tr>{row}</tr>' for row in rows)}</tbody></table>"


def _fill_links(client: Client, lines: list[BomLine], parts: dict[str, dict], result: BomSyncResult) -> None:
    """设计料的链接空着时写上数据手册，已有的不改；InvenTree 不接受含空格或不完整的网址。"""
    for line in lines:
        part = parts[line.main]
        if part.get("link") or not _is_link(line.datasheet):
            continue
        # parts 是导入开始时读的，作者可能刚在网页中填了链接
        if link := client.get(f"part/{part['pk']}/")["link"]:
            part["link"] = link
            continue
        data = {"link": line.datasheet}
        _saved(client.patch(f"part/{part['pk']}/", data), data)
        result.links += 1


def _is_link(text: str) -> bool:
    """嘉立创 EDA 没有手册的器件会导出 https://atta.szlcsc.comnull。"""
    return bool(WEB_ADDRESS.fullmatch(text)) and ".comnull" not in text and len(text) <= _LINK_LENGTH


def _validation(client: Client, part: int) -> tuple[bool, bool]:
    """是否已验证、有没有保存校验值。只撤销前者不够：BOM 改回原来的内容时，会按校验值恢复成已验证（spec §2.8）。"""
    state = client.get(f"part/{part}/bom-validate/")
    return state["bom_validated"], bool(state["bom_checksum"])


def _set_validated(client: Client, part: int, wanted: bool) -> None:
    """标为已验证或撤销，已经是这个状态时不写。

    标记与改动后的重新检查都由 InvenTree 的后台任务完成，晚完成的会盖掉先完成的，上一次运行中断时也可能留下
    没做完的任务（spec §2.8）。所以先等这块板的任务都做完，再看状态、标记并确认。
    """
    _settle(client, part)
    if _validation(client, part) == (wanted, wanted):
        return
    client.patch(f"part/{part}/bom-validate/", {"valid": wanted})
    _settle(client, part)
    if _validation(client, part) != (wanted, wanted):
        raise InvenTreeError("InvenTree 没有更新 BOM 的验证状态；检查 inventree-worker 的日志后再运行一次")


def _settle(client: Client, part: int) -> None:
    """等到没有这块板的 BOM 任务；任务做完后才从列表中消失。"""
    for _ in range(WAIT_SECONDS):
        tasks = client.list("background-task/pending/")
        if not any(task["func"] in _BOM_TASKS and re.match(rf"\({part}\b", task["args"]) for task in tasks):
            return
        sleep(1)
    raise InvenTreeError(
        f"等了 {WAIT_SECONDS} 秒，InvenTree 的后台任务还没有更新 BOM 的验证状态；检查 inventree-worker 后再运行一次"
    )
