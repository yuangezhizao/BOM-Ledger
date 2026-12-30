"""下过单的板的索引 bom/boards.csv（docs/superpowers/specs/2026-12-28-bom-import-design.md §3.9）。"""

import csv
import re
from collections.abc import Container
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

COLUMNS = (
    "编号",
    "名称",
    "版本",
    "板子",
    "OSHWHub",
    "Jira",
    "PCB 下单",
    "PCB 工艺",
    "PCB 实付",
    "PCB 片数",
    "导出日期",
)
_EACH_ORDER = ("PCB 下单", "PCB 工艺", "PCB 实付")
_ORDER = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ×(\d+)（账号(\d+) (\w+)）")
_PROCESS = re.compile(r"(\d+)层 (\d+\.\d+)mm (\S+) (\S+)")
WEB_ADDRESS = re.compile(r"https?://([a-z0-9-]+\.)+[a-z0-9-]+(:\d+)?([/?#]\S*)?", re.IGNORECASE)
_PAID = re.compile(r"\d+(\.\d{1,2})?")
_SIDES = {"顶视图": "top", "底视图": "bottom"}


@dataclass(frozen=True)
class PcbOrder:
    ordered_at: str
    """北京时间，如 2026-01-31 23:12:05；按文字排序就是时间顺序。"""
    pieces: int
    account: int
    """嘉立创账号的编号；索引是公开的，不写收货人。"""
    number: str
    layers: str
    thickness: str
    """成品板厚，毫米。"""
    color: str
    finish: str
    paid: Decimal
    """实付金额，含运费；几块板拼在一张订单中时已平分。"""

    @property
    def process(self) -> str:
        return f"{self.layers}层 {self.thickness}mm {self.color} {self.finish}"


@dataclass(frozen=True)
class Board:
    ipn: str
    name: str
    revision: str
    board: str
    link: str
    jira: str
    orders: tuple[PcbOrder, ...]
    pieces: int

    @property
    def project(self) -> str:
        """项目号中的数字，如 P29-V1.3.1 的 29。"""
        return self.ipn[1:].partition("-")[0]


@dataclass(frozen=True)
class Picture:
    side: str
    file: str
    """目录中的文件名。"""
    attachment: str
    """在 InvenTree 附件中的名字：附件页把中文文件名显示成网址编码，所以不含中文（spec §2.8）。"""


def file_stem(text: str) -> str:
    """编号用作文件名时，不能出现的字符换成 _。"""
    return re.sub(r'[\\/:*?"<>|]', "_", text)


def pictures(board: Board, order: PcbOrder) -> list[Picture]:
    """一次下单的两面仿真图；同一天可以下单两次，所以文件名带订单号。"""
    when = f"{order.ordered_at[2:10].replace('-', '')}_{order.number}"
    return [
        Picture(side, f"{file_stem(board.ipn)}_{when}_{side}.png", f"P{board.project}_{when}_{english}.png")
        for side, english in _SIDES.items()
    ]


def read_boards(path: Path) -> list[Board]:
    """读索引并核对每一行；索引由人维护，工具只读。顺序就是导入的顺序。"""
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or tuple(rows[0]) != COLUMNS:
        raise ValueError(f"{path}：表头应为 {','.join(COLUMNS)}")
    boards: list[Board] = []
    seen: dict[tuple[str, str], int] = {}
    stems: dict[str, str] = {}
    for number, row in enumerate(rows[1:], 2):
        if not any(row):
            continue
        board = _board(row, f"{path} 第 {number} 行")
        if (first := seen.setdefault((board.ipn, board.revision), number)) != number:
            raise ValueError(f"{path} 第 {number} 行：编号与版本与第 {first} 行重复")
        if (other := stems.setdefault(file_stem(board.ipn), board.ipn)) != board.ipn:
            raise ValueError(f"{path} 第 {number} 行：{board.ipn} 与 {other} 换成文件名后相同，分不清是哪块板")
        if boards and board.orders[0].ordered_at < boards[-1].orders[0].ordered_at:
            raise ValueError(f"{path} 第 {number} 行：没有按首次下单的时间升序")
        boards.append(board)
    return boards


def board_for(boards: list[Board], path: Path) -> Board:
    """按文件名（编号）找到板；同一编号有几个版本时取最新的。"""
    stem = Path(path).stem
    found = [board for board in boards if file_stem(board.ipn) == stem]
    if not found:
        raise ValueError(f"{path}：索引中没有编号为 {stem} 的板；文件名要用编号，新下单的板先在索引中加一行")
    return max(found, key=lambda board: board.revision)


def check_accounts(boards: list[Board], names: Container[int]) -> None:
    """索引只写账号的编号，写进 InvenTree 时要换成收货人。"""
    for account in sorted({order.account for board in boards for order in board.orders}):
        if account not in names:
            raise ValueError(f"没有给出账号 {account} 的收货人，加上 --account {account}=<名字>")


def _board(row: list[str], where: str) -> Board:
    if len(row) > len(COLUMNS):
        raise ValueError(f"{where}：有 {len(row)} 列，应为 {len(COLUMNS)} 列；单元格中有逗号时要加引号")
    cells = dict(zip(COLUMNS, [cell.strip() for cell in row], strict=False))
    if empty := [column for column in COLUMNS if not cells.get(column)]:
        raise ValueError(f"{where}：{'、'.join(empty)}是空的")
    if not re.fullmatch(rf"P\d+-{re.escape(cells['板子'])}", cells["编号"]):
        raise ValueError(f"{where}：编号应为「项目号-板子」")
    for column in ("OSHWHub", "Jira"):
        if not WEB_ADDRESS.fullmatch(cells[column]):
            raise ValueError(f"{where}：{column}「{cells[column]}」不是完整的网址")
    if not _is_date(cells["导出日期"]):
        raise ValueError(f"{where}：导出日期「{cells['导出日期']}」不对，写法如 2026-12-30")
    placed, *others = (cells[column].split("、") for column in _EACH_ORDER)
    for column, values in zip(_EACH_ORDER[1:], others, strict=True):
        if len(values) != len(placed):
            raise ValueError(f"{where}：{column}有 {len(values)} 次，PCB 下单有 {len(placed)} 次，要一一对应")
    orders = tuple(_order(*texts, cells, where) for texts in zip(placed, *others, strict=True))
    if list(orders) != sorted(orders, key=lambda order: order.ordered_at):
        raise ValueError(f"{where}：PCB 下单要按时间升序")
    keys = [(order.ordered_at[:10], order.number) for order in orders]
    if len(set(keys)) < len(keys):
        raise ValueError(f"{where}：同一天有两次下单的订单号相同，仿真图会重名")
    revision = orders[0].ordered_at[2:10].replace("-", "")
    if cells["版本"] != revision:
        raise ValueError(f"{where}：版本应为首次下单的日期 {revision}")
    pieces = sum(order.pieces for order in orders)
    if cells["PCB 片数"] != str(pieces):
        raise ValueError(f"{where}：PCB 片数应为 {pieces}")
    return Board(
        ipn=cells["编号"],
        name=cells["名称"],
        revision=revision,
        board=cells["板子"],
        link=cells["OSHWHub"],
        jira=cells["Jira"],
        orders=orders,
        pieces=pieces,
    )


def _order(text: str, process: str, paid: str, cells: dict[str, str], where: str) -> PcbOrder:
    match = _ORDER.fullmatch(text)
    if not match or not _is_time(match[1]) or int(match[2]) == 0:
        raise ValueError(
            f"{where}：认不出 PCB 下单「{cells['PCB 下单']}」，写法如 2026-01-31 23:12:05 ×5（账号1 Y35），几次用顿号分开"
        )
    made = _PROCESS.fullmatch(process)
    if not made or int(made[1]) == 0 or float(made[2]) == 0:
        raise ValueError(
            f"{where}：认不出 PCB 工艺「{cells['PCB 工艺']}」，写法如 2层 1.6mm 哑黑色 沉金，与各次下单对应，用顿号分开"
        )
    if not _PAID.fullmatch(paid):
        raise ValueError(
            f"{where}：认不出 PCB 实付「{cells['PCB 实付']}」，写法如 8 或 2.5，与各次下单对应，用顿号分开"
        )
    return PcbOrder(match[1], int(match[2]), int(match[3]), match[4], *made.groups(), Decimal(paid))


def _is_time(text: str) -> bool:
    try:
        datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return True


def _is_date(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False
