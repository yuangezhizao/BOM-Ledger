"""把下过单的板的原始导出归档为 CSV（docs/superpowers/specs/2026-12-28-bom-import-design.md §3.9）。"""

import re
from pathlib import Path

from bom_ledger.archive import ArchiveResult, csv_text
from bom_ledger.boards import Board, board_for, file_stem
from bom_ledger.bom_sheet import CHOSEN, DEFAULT_COLUMNS, EXTRA_COLUMNS, REMARK, read_table

COLUMNS = (*DEFAULT_COLUMNS, *EXTRA_COLUMNS)
BOARDS_DIR = "boards"
_PACKAGES = ("Footprint", "Supplier Footprint")
# 链接到空白、逗号、分号、顿号、句号、括号为止；网址中可能有没编码的中文，所以中文不算结尾
_TAOBAO_LINK = re.compile(
    r"(https?://(?:[\w-]+\.)*(?:taobao|tmall)\.com(?![\w.-])[^\s?#,;，；、。()（）]*)([^\s,;，；、。()（）]*)",
    re.IGNORECASE,
)


def archive_bom(files: list[Path], boards: list[Board], out: Path) -> ArchiveResult:
    """每块板写成 <out>/boards/<编号>_<版本>.csv；内容变了就覆盖，差别在 git 中看。全部检查通过后才写入。"""
    contents: dict[Path, str] = {}
    for path in files:
        board = board_for(boards, path)
        target = Path(out) / BOARDS_DIR / f"{file_stem(board.ipn)}_{board.revision}.csv"
        if target in contents:
            raise ValueError(f"{path}：两份原始导出都是 {board.ipn}，只给一份")
        contents[target] = _content(path)
    result = ArchiveResult()
    for path, content in contents.items():
        if path.exists() and path.read_text(encoding="utf-8") == content:
            result.unchanged += 1
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="")
        result.written += 1
    return result


def _content(path: Path) -> str:
    table = read_table(path)
    # 归档是公开的，备注中可能有私人内容
    if CHOSEN in table.header or REMARK in table.header:
        raise ValueError(f"{path}：是整理表，只归档嘉立创 EDA 的原始导出")
    if missing := [column for column in COLUMNS if column not in table.header]:
        raise ValueError(f"{path}：缺列 {'、'.join(missing)}；导出时要有全部 15 列（docs/bom.md §1）")
    return csv_text([list(COLUMNS), *([_cell(column, row[column]) for column in COLUMNS] for _, row in table.rows)])


def _cell(column: str, value: str) -> str:
    """封装是四位数字，表格软件会把 0603 变成 603，这里补回来。"""
    if column in _PACKAGES and re.fullmatch(r"\d{3}", value):
        return f"0{value}"
    return _TAOBAO_LINK.sub(_without_tracking, value)


def _without_tracking(link: re.Match) -> str:
    """设计者可以在任何一列填淘宝链接；mi_id 等参数可能与账号有关，归档是公开的，只留商品与规格。"""
    page, rest = link.groups()
    kept = [f"{name}={found[1]}" for name in ("id", "skuId") if (found := re.search(rf"[?&]{name}=(\d+)", rest))]
    return page + ("?" + "&".join(kept) if kept else "")
