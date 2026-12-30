from decimal import Decimal

import pytest

from bom_ledger.bom_lines import BomLine
from bom_ledger.bom_shortage import buildable, shortages


def line(main, quantity, *substitutes):
    return BomLine(main, substitutes, quantity, (), "", main, main, "")


def amounts(**values):
    return {code: Decimal(value) for code, value in values.items()}


def short(lines, stock, ordering=None, sets=1):
    return {s.line.main: s.short for s in shortages(lines, stock, ordering or {}, sets)}


def test_stock_then_orders():
    lines = [line("C1", 3)]
    [s] = shortages(lines, amounts(C1=10), amounts(C1=2), 5)
    assert (s.need, s.stock, s.ordering, s.short) == (15, 10, 2, 3)
    assert shortages(lines, amounts(C1=10), amounts(C1=5), 5) == []


def test_substitutes_count():
    assert short([line("C1", 3, "C2")], amounts(C1=0, C2=15), sets=5) == {}


def test_a_shared_part_is_counted_once():
    lines = [line("C2", 5, "C1"), line("C3", 5, "C1")]
    [s] = shortages(lines, amounts(C1=5), amounts(C3=2), 1)
    assert (s.need, s.stock, s.ordering, s.short, s.taken) == (5, 5, 2, 3, 5)


@pytest.mark.parametrize("flip", [False, True])
def test_private_parts_go_first(flip):
    lines = [line("C1", 5), line("C2", 5, "C1")]
    assert short(lines[::-1] if flip else lines, amounts(C1=5, C2=5)) == {}


def test_a_shared_order_is_counted_once():
    lines = [line("C2", 5, "C1"), line("C3", 5, "C1")]
    assert sum(short(lines, {}, amounts(C1=5)).values()) == 5


def test_buildable():
    assert buildable([line("C1", 2), line("C2", 1)], amounts(C1=7, C2=9)) == 3
    assert buildable([line("C2", 1, "C1"), line("C3", 1, "C1")], amounts(C1=7)) == 3
    assert buildable([line("C1", 1)], {}) == 0
    assert buildable([], {}) == 0


def test_halves_add_up():
    assert short([line("C1", 1)], amounts(C1="0.5"), amounts(C1="0.5")) == {}


@pytest.mark.parametrize("flip", [False, True])
def test_the_line_with_fewer_choices_goes_first(flip):
    lines = [line("C8", 5, "C1", "C2"), line("C9", 5, "C1"), line("C7", 0, "C2")]
    assert short(lines[::-1] if flip else lines, amounts(C1=5, C2=5)) == {}
