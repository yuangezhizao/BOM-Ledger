"""由整理表定下 BOM 的每一行用什么料（docs/superpowers/specs/2026-12-28-bom-import-design.md §3.3）。"""

from collections.abc import Mapping
from dataclasses import dataclass

from bom_ledger.bom_sheet import BomRow

NOTE_LENGTH = 500
# InvenTree 拒绝含 HTML 标签的备注，换成全角
_ANGLES = str.maketrans("<>", "＜＞")


@dataclass(frozen=True)
class BomLine:
    main: str
    substitutes: tuple[str, ...]
    quantity: int
    designators: tuple[str, ...]
    note: str
    label: str
    buy: str
    """缺料时提示买的编号。"""
    datasheet: str
    """只有主料就是设计料时才有：手册是设计料的。"""


@dataclass(frozen=True)
class Unbought:
    label: str
    code: str
    """要买的编号；空表示整理表中没有编号。"""
    designators: tuple[str, ...]
    quantity: int
    remark: str
    doubt: str = ""


def plan_lines(rows: list[BomRow], known: Mapping[str, str]) -> tuple[list[BomLine], list[Unbought]]:
    """返回能导入的行与还没有买过的行；known 是系统中有的编号到统一的编号，一个零件可以有几个编号。

    主料依次取设计料、选用的料中第一个系统里有的，其余系统里有的作替代料；主料相同的行合并。
    主料相同而选用不同时报错，还没有买过的也算：合并后会把选用的料用到没有选它的位号上，缺料也会少报。
    """
    lines: dict[str, list[BomRow]] = {}
    unbought: dict[tuple, list[BomRow]] = {}
    for row in rows:
        if not row.needed:
            continue
        if usable := _usable(row, known):
            lines.setdefault(usable[0], []).append(row)
        else:
            part = (row.design,) if row.design else (row.comment, row.value, row.footprint, row.model, row.doubt)
            unbought.setdefault((part, row.chosen), []).append(row)
    for main, group in lines.items():
        if len({frozenset(known.get(code, code) for code in row.chosen) - {main} for row in group}) > 1:
            numbers = "、".join(str(row.row) for row in group)
            used = next(code for code in _codes(group[0]) if known.get(code) == main)
            raise ValueError(f"整理表第 {numbers} 行都用 {used}，但选用的替代料不同；把「选用」改成一样再导入")
    return [_line(main, group, known) for main, group in lines.items()], [_unbought(g) for g in unbought.values()]


def _codes(row: BomRow) -> list[str]:
    return [code for code in (row.design, *row.chosen) if code]


def _usable(row: BomRow, known: Mapping[str, str]) -> list[str]:
    return list(dict.fromkeys(known[code] for code in _codes(row) if code in known))


def _line(main: str, rows: list[BomRow], known: Mapping[str, str]) -> BomLine:
    """main 与替代料用统一的编号，写给人看的用整理表中的编号：改过的 IPN 在商城中买不到。"""
    first = rows[0]
    buy = next((row.chosen[0] for row in rows if row.chosen), first.design or main)
    designs = [row.design for row in rows if row.design and known.get(row.design) != main]
    notes = [
        " / ".join(_unique(_comment(row) for row in rows)),
        *(f"设计料 {code}" for code in _unique(designs)),
        *_unique(row.remark for row in rows),
    ]
    return BomLine(
        main=main,
        substitutes=tuple(_usable(first, known)[1:]),
        quantity=sum(row.quantity for row in rows),
        designators=tuple(name for row in rows for name in row.designators),
        note=one_line("；".join(note for note in notes if note), NOTE_LENGTH).translate(_ANGLES),
        label=_shared_label(rows, buy),
        buy=buy,
        datasheet=next(
            (row.datasheet for row in rows if row.design and known.get(row.design) == main and row.datasheet), ""
        ),
    )


def one_line(text: str, length: int) -> str:
    """InvenTree 保存时去掉换行与首尾的空白，写入前先整理成一样的，否则核对响应时不符。"""
    return " ".join(text.split())[:length].strip()


def _unbought(rows: list[BomRow]) -> Unbought:
    first = rows[0]
    return Unbought(
        label=(first.model if first.design else "") or _names(rows),
        code=first.chosen[0] if first.chosen else first.design or "",
        designators=tuple(name for row in rows for name in row.designators),
        quantity=sum(row.quantity for row in rows),
        remark="；".join(_unique(row.remark for row in rows)),
        doubt=first.doubt,
    )


def _shared_label(rows: list[BomRow], buy: str) -> str:
    """名称不同的几行用要买的料的型号；整理表中没有它的型号时，列出各行的名称。"""
    if len({_label(row) for row in rows}) == 1:
        return _label(rows[0])
    return next((row.model for row in rows if row.design == buy and row.model), _names(rows))


def _names(rows: list[BomRow]) -> str:
    return " / ".join(_unique(_label(row) for row in rows))


def _label(row: BomRow) -> str:
    """编号为空时，型号往往是改值之前的，所以先用 Comment（spec §2.2）。"""
    return row.comment or row.value or row.model or (row.chosen[0] if row.chosen else row.design or "")


def _comment(row: BomRow) -> str:
    if row.comment and row.value and row.comment != row.value:
        return f"{row.comment}（{row.value}）"
    return row.comment or row.value


def _unique(texts) -> list[str]:
    return [text for text in dict.fromkeys(texts) if text]
