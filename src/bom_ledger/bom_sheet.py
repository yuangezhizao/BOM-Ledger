"""读嘉立创 EDA 导出的 BOM 与由它生成的整理表（docs/superpowers/specs/2026-12-28-bom-import-design.md §3.2）。"""

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import openpyxl

from bom_ledger.bom_values import doubts
from bom_ledger.sheets import blank, read_rows
from bom_ledger.taobao_map import IPN

DEFAULT_COLUMNS = (
    "No.",
    "Quantity",
    "Comment",
    "Designator",
    "Footprint",
    "Value",
    "Manufacturer Part",
    "Manufacturer",
    "Supplier Part",
    "Supplier",
)
EXTRA_COLUMNS = ("Secondary Category", "Datasheet", "Description", "LCSC Part Name", "Supplier Footprint")
CHOSEN, REMARK, NOT_NEEDED = "选用", "备注", "不需要"
_SEPARATORS = re.compile(r"[\s,，、;；]+")
_WIDTHS = {"Comment": 24, CHOSEN: 18, REMARK: 18, "Designator": 24, "Footprint": 24, "Manufacturer Part": 24}
# 嘉立创 EDA 有些器件的编号形如 C9900042517，不是商城的商品编号，买不到（spec §2.2）
_NOT_FOR_SALE = re.compile(r"C9900\d{6}")
# 这几列变了就不是同一种料，以前填的选用不能照搬
_SAME_PART = ("Comment", "Footprint", "Value", "Manufacturer Part", "Supplier Part")


@dataclass(frozen=True)
class BomRow:
    row: int
    """表格中的行号，报错用。"""
    quantity: int
    designators: tuple[str, ...]
    comment: str
    value: str
    footprint: str
    model: str
    design: str | None
    """设计料的编号；Supplier Part 不是 C 或 TB- 编号时为空。"""
    datasheet: str
    chosen: tuple[str, ...]
    remark: str
    needed: bool
    doubt: str = ""
    """设计料的编号与值对不上、又没有填「选用」的理由，这时 design 为空。"""


@dataclass
class PrepareResult:
    rows: int = 0
    carried: int = 0
    lost: list[str] = field(default_factory=list)
    """旧整理表中填过、没有带回来的内容。"""


@dataclass(frozen=True)
class Table:
    header: list[str]
    rows: list[tuple[int, dict[str, str]]]
    """（行号, 列名到文字）；空行已去掉。"""


def read_table(path: Path) -> Table:
    """按列名读出第一个工作表，单元格都转成文字；缺默认的 10 列时报错。"""
    data = read_rows(path)
    header = [_text(value) for value in data[0]] if data else []
    missing = [column for column in DEFAULT_COLUMNS if column not in header]
    if missing:
        raise ValueError(f"{path}：不是嘉立创 EDA 导出的 BOM，缺列 {'、'.join(missing)}")
    if repeated := [column for column in dict.fromkeys(header) if column and header.count(column) > 1]:
        raise ValueError(f"{path}：有几列都叫 {'、'.join(repeated)}，只留一列")
    # 有的软件导出时省略行尾的空单元格，读出来的行比表头短
    rows = [
        (number, {column: _text(row[index]) if index < len(row) else "" for index, column in enumerate(header)})
        for number, row in enumerate(data[1:], 2)
        if not all(blank(value) for value in row)
    ]
    if not rows:
        raise ValueError(f"{path}：表头下面没有数据；导入会清空这块板的 BOM，所以不接受空表")
    return Table(header, rows)


def read_bom(path: Path) -> list[BomRow]:
    """读整理表；编号与值对不上的行当作没有编号，作者在「选用」中填对的。"""
    table = read_table(path)
    _check_filled(path, table)
    rows = [_bom_row(number, row, f"{path} 第 {number} 行") for number, row in table.rows]
    checked = [index for index, row in enumerate(rows) if row.design]
    reasons = doubts(
        [(rows[i].design, rows[i].comment or rows[i].value, table.rows[i][1].get("Description", "")) for i in checked]
    )
    for index, reason in zip(checked, reasons, strict=True):
        row = rows[index]
        # 「选用」中填了同一个编号，就是作者确认过它是对的
        if reason and row.needed and row.design not in row.chosen:
            rows[index] = replace(row, design=None, datasheet="", doubt="" if row.chosen else reason)
    return rows


def _check_filled(path: Path, table: Table) -> None:
    """列名改错时会当成都没有填，再导入就删掉已有的行。"""
    if missing := [column for column in (CHOSEN, REMARK) if column not in table.header]:
        raise ValueError(f"{path}：缺列 {'、'.join(missing)}；这里要给出 prepare-bom 生成的整理表")


def prepare_bom(raw: Path, out: Path, old: Path | None = None) -> PrepareResult:
    """由原始导出生成整理表：在 Comment 后加「选用」「备注」两列；old 为以前的整理表，按位号带回填过的内容。

    out 已存在时报错：其中可能有作者填的内容。
    """
    if Path(out).exists():
        raise ValueError(f"{out}：已存在，不覆盖；换一个文件名，要带回填过的内容时用 --from 给出它")
    table = read_table(raw)
    if CHOSEN in table.header or REMARK in table.header:
        raise ValueError(f"{raw}：已经是整理表；这里要给出嘉立创 EDA 的原始导出")
    rows = [row for _, row in table.rows]
    result = PrepareResult()
    if old is not None:
        before = read_table(old)
        _check_filled(old, before)
        rows += _carry_over(rows, [row for _, row in before.rows], result)
    at = table.header.index("Comment") + 1
    _write(out, [*table.header[:at], CHOSEN, REMARK, *table.header[at:]], rows)
    result.rows = len(rows)
    return result


def _carry_over(rows: list[dict[str, str]], old: list[dict[str, str]], result: PrepareResult) -> list[dict[str, str]]:
    """把旧表填过的内容写进 rows 中位号与料都相同的行，返回旧表中手工加的行（没有位号）。"""
    filled = [row for row in old if row.get(CHOSEN) or row.get(REMARK)]
    added = [row for row in filled if not _designators(row)]
    by_designator: dict[str, list[dict[str, str]]] = {}
    # 没有填过的行也要算上：它与填过的合并成一行时，不能照搬填过的
    for row in old:
        for name in _designators(row):
            by_designator.setdefault(name, []).append(row)
    kept: set[str] = set()
    for row in rows:
        names = _designators(row)
        before = [source for name in names for source in by_designator.get(name, [])]
        answers = {(source.get(CHOSEN, ""), source.get(REMARK, "")) for source in before}
        same = all(source.get(column, "") == row.get(column, "") for source in before for column in _SAME_PART)
        new = any(name not in by_designator for name in names)
        if len(answers) == 1 and same and any(answer := answers.pop()) and not (new and answer[0] == NOT_NEEDED):
            row[CHOSEN], row[REMARK] = answer
            kept.update(names)
            result.carried += 1
    for row in filled:
        if lost := [name for name in _designators(row) if name not in kept]:
            answer = [f"{column} {row[column]}" for column in (CHOSEN, REMARK) if row.get(column)]
            result.lost.append(f"{','.join(lost)}（{row['Comment']}）：{'，'.join(answer)}")
    result.carried += len(added)
    return added


def _write(path: Path, header: list[str], rows: list[dict[str, str]]) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(header)
    for row in rows:
        ws.append([row.get(column) or None for column in header])
    for index, column in enumerate(header, 1):
        ws.column_dimensions[ws.cell(1, index).column_letter].width = _WIDTHS.get(column, 14)
        for cells in ws.iter_rows(min_row=2, min_col=index, max_col=index):
            cell = cells[0]
            if column in ("No.", "Quantity"):
                cell.value = int(cell.value) if (cell.value or "").isdecimal() else cell.value
            else:
                # 文本格式：在 Excel 中保存后，封装 0603 不会变成 603
                cell.number_format = "@"
                if cell.value is not None:
                    # 以等号开头的文字会被当成公式，再读出来是空的
                    cell.data_type = "s"
    ws.freeze_panes = "D2"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def _bom_row(number: int, row: dict[str, str], where: str) -> BomRow:
    quantity = row["Quantity"]
    if not quantity.isdecimal() or int(quantity) == 0:
        raise ValueError(f"{where}：Quantity「{quantity}」不是正整数")
    chosen, needed = _chosen(row.get(CHOSEN, ""), where)
    design = row["Supplier Part"].upper()
    result = BomRow(
        row=number,
        quantity=int(quantity),
        designators=_designators(row),
        comment=row["Comment"],
        value=row["Value"],
        footprint=row["Footprint"],
        model=row["Manufacturer Part"],
        design=design if _can_buy(design) else None,
        datasheet=row.get("Datasheet", ""),
        chosen=chosen,
        remark=row.get(REMARK, ""),
        needed=needed,
    )
    if needed and not (result.comment or result.value or result.model or result.design or chosen):
        raise ValueError(f"{where}：认不出是什么料，Comment、Value、型号、编号与「选用」都是空的")
    return result


def _chosen(text: str, where: str) -> tuple[tuple[str, ...], bool]:
    """「选用」中的编号，与是否需要料；填了别的内容时报错，不猜。"""
    codes = tuple(dict.fromkeys(code.upper() for code in _SEPARATORS.split(text) if code))
    if codes == (NOT_NEEDED,):
        return (), False
    for code in codes:
        if not _can_buy(code):
            raise ValueError(f"{where}：「选用」中的「{code}」不是能买到的编号；填 C 编号、TB- 编号，或只填「不需要」")
    return codes, True


def _can_buy(code: str) -> bool:
    return code.isascii() and bool(IPN.match(code)) and not _NOT_FOR_SALE.fullmatch(code)


def _designators(row: dict[str, str]) -> tuple[str, ...]:
    return tuple(name.strip() for name in row["Designator"].split(",") if name.strip())


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()
