"""把库存与在途分给 BOM 的各行，算出还缺多少（docs/superpowers/specs/2026-12-28-bom-import-design.md §3.4）。"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from bom_ledger.bom_lines import BomLine

ZERO = Decimal(0)


@dataclass(frozen=True)
class Shortage:
    line: BomLine
    need: int
    stock: Decimal
    """这一行能用的几种料的库存合计；几行共用的料在每行都计入，只供显示。"""
    ordering: Decimal
    short: Decimal
    taken: Decimal
    """库存与在途中已经分给别的行的。"""


def shortages(
    lines: list[BomLine], stock: Mapping[str, Decimal], ordering: Mapping[str, Decimal], sets: int
) -> list[Shortage]:
    """做 sets 套时还缺的行。先用库存再算在途，同一颗料只分一次。"""
    needs = [Decimal(line.quantity * sets) for line in lines]
    missing = _allocate(lines, _allocate(lines, needs, stock), ordering)
    return [
        Shortage(line, need, on_hand, on_order, short, on_hand + on_order + short - need)
        for line, short in zip(lines, missing, strict=True)
        for need, on_hand, on_order in [(line.quantity * sets, _total(line, stock), _total(line, ordering))]
        if short > 0
    ]


def buildable(lines: list[BomLine], stock: Mapping[str, Decimal]) -> int:
    """现有库存够做几套；没有行时为 0。"""
    if not lines:
        return 0
    low, high = 0, min(int(_total(line, stock) // line.quantity) for line in lines)
    while low < high:
        middle = (low + high + 1) // 2
        if shortages(lines, stock, {}, middle):
            high = middle - 1
        else:
            low = middle
    return low


def _allocate(lines: list[BomLine], needs: list[Decimal], supply: Mapping[str, Decimal]) -> list[Decimal]:
    """返回各行还差多少。先分只有这一行能用的料，再分共用的；共用料少的行先分，它的选择更少。"""
    users = Counter(code for line in lines for code in _codes(line))
    left = {code: supply.get(code, ZERO) for code in users}
    missing = list(needs)

    def take(index: int, codes: list[str]) -> None:
        for code in codes:
            used = min(missing[index], left[code])
            missing[index] -= used
            left[code] -= used

    shared = [[code for code in _codes(line) if users[code] > 1] for line in lines]
    for index, line in enumerate(lines):
        take(index, [code for code in _codes(line) if users[code] == 1])
    for index in sorted(range(len(lines)), key=lambda i: len(shared[i])):
        take(index, shared[index])
    return missing


def _codes(line: BomLine) -> tuple[str, ...]:
    return line.main, *line.substitutes


def _total(line: BomLine, supply: Mapping[str, Decimal]) -> Decimal:
    return sum((supply.get(code, ZERO) for code in _codes(line)), ZERO)
