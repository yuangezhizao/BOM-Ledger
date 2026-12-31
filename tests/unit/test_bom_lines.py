import pytest

from bom_ledger.bom_lines import Unbought, plan_lines
from bom_ledger.bom_sheet import BomRow


def row(**values):
    defaults = {
        "row": 2,
        "quantity": 1,
        "designators": ("R1",),
        "comment": "x",
        "value": "",
        "footprint": "R0603",
        "model": "",
        "design": None,
        "datasheet": "",
        "chosen": (),
        "remark": "",
        "needed": True,
    }
    return BomRow(**{**defaults, **values})


def known(*codes):
    return {code: code for code in codes}


def test_the_design_part_is_the_main_part():
    [line], unbought = plan_lines([row(design="C1", chosen=("C2", "C3"))], known("C1", "C2"))
    assert (line.main, line.substitutes, line.buy, line.note, unbought) == ("C1", ("C2",), "C2", "x", [])


def test_a_chosen_part_takes_over():
    [line], _ = plan_lines([row(design="C1", chosen=("C2", "C3", "C4"), comment="10uF")], known("C3", "C4"))
    assert (line.main, line.substitutes, line.note) == ("C3", ("C4",), "10uF；设计料 C1")


def test_rows_with_the_same_main_part_are_merged():
    rows = [
        row(design="C1", chosen=("C2",), quantity=2, designators=("R1", "R2")),
        row(design="C2", designators=("R3",)),
    ]
    [line], _ = plan_lines(rows, known("C2"))
    assert (line.main, line.substitutes, line.quantity) == ("C2", (), 3)
    assert line.designators == ("R1", "R2", "R3")


def test_a_main_part_is_never_its_own_substitute():
    [line], _ = plan_lines([row(design="C1", chosen=("C1", "C2")), row(design="C1", chosen=("C2",))], known("C1", "C2"))
    assert (line.main, line.substitutes, line.quantity) == ("C1", ("C2",), 2)


def test_not_needed_rows_are_left_out():
    assert plan_lines([row(needed=False, design="C1")], known("C1")) == ([], [])


def test_nothing_bought():
    rows = [
        row(design="C1", chosen=("C2",), model="AO3400", quantity=2, designators=("Q1", "Q2"), remark="淘宝"),
        row(design="C5", model="ME6118", designators=("U1",)),
    ]
    assert plan_lines(rows, {}) == (
        [],
        [Unbought("AO3400", "C2", ("Q1", "Q2"), 2, "淘宝"), Unbought("ME6118", "C5", ("U1",), 1, "")],
    )


def test_the_first_chosen_part_is_the_one_to_buy():
    [unbought] = plan_lines([row(design="C1", chosen=("C2", "C3"))], {})[1]
    assert unbought.code == "C2"


def test_nothing_bought_without_a_model():
    rows = [row(design="C5", comment="SET", model=""), row(design="C5", comment="SIGNAL", model="")]
    assert [u.label for u in plan_lines(rows, {})[1]] == ["SET / SIGNAL"]


def test_no_number():
    """编号为空时，型号往往是改值之前的，所以显示 Comment（spec §2.2）。"""
    _, unbought = plan_lines([row(comment="2kΩ", model="0603WAF1002T5E", quantity=3)], known("C1"))
    assert unbought == [Unbought("2kΩ", "", ("R1",), 3, "")]


def test_unbought_rows_of_the_same_part_are_merged():
    rows = [row(design="C97437", model="SKRRAAE010", comment=f"键{i}", designators=(f"KEY{i}",)) for i in range(8)]
    [part] = plan_lines(rows, {})[1]
    assert (part.quantity, part.designators[-1], part.label) == (8, "KEY7", "SKRRAAE010")


def test_notes_keep_every_comment_and_remark():
    rows = [
        row(design="C1", comment="10uF", value="10uF", remark="优惠券"),
        row(design="C1", comment="输入电容", value="10uF"),
        row(design="C1", comment="", value="10uF", remark="优惠券"),
    ]
    [line], _ = plan_lines(rows, known("C1"))
    assert line.note == "10uF / 输入电容（10uF）；优惠券"
    [long], _ = plan_lines([row(design="C1", remark="长" * 600)], known("C1"))
    assert len(long.note) == 500
    [tag], _ = plan_lines([row(design="C1", remark="<b> & >5V")], known("C1"))
    assert tag.note == "x；＜b＞ & ＞5V"


def test_the_datasheet_only_goes_with_the_design_part():
    rows = [
        row(design="C1", datasheet="https://x/1.pdf"),
        row(design="C2", chosen=("C3",), datasheet="https://x/2.pdf"),
    ]
    assert [line.datasheet for line in plan_lines(rows, known("C1", "C3"))[0]] == ["https://x/1.pdf", ""]


@pytest.mark.parametrize("bought", [("C1", "C2"), ("C1",)])
def test_the_same_main_part_with_different_substitutes(bought):
    """合并后会把 C2 用到没有选它的 R2 上，缺料也会少报；C2 还没有买过时，会让人整行都买它。"""
    rows = [row(row=3, design="C1", chosen=("C2",)), row(row=5, design="C1", designators=("R2",))]
    with pytest.raises(ValueError, match="第 3、5 行都用 C1，但选用的替代料不同"):
        plan_lines(rows, known(*bought))


def test_the_conflict_names_the_part_in_use():
    rows = [row(design="C9", chosen=("C1", "C2")), row(row=3, design="C1")]
    with pytest.raises(ValueError, match="第 2、3 行都用 C1"):
        plan_lines(rows, known("C1"))


def test_two_numbers_of_one_part_are_the_same_choice():
    rows = [row(design="C1", chosen=("C2", "C7")), row(design="C7", chosen=("C2",)), row(design="C1", chosen=("C2",))]
    [line], _ = plan_lines(rows, {"C1": "C1", "C7": "C1", "C2": "C2"})
    assert (line.main, line.substitutes, line.quantity, line.note) == ("C1", ("C2",), 3, "x")


def test_rows_without_a_number_are_told_apart_by_the_model():
    rows = [row(comment="", model="AO3400"), row(comment="", model="AO3401", designators=("Q2",))]
    assert [u.label for u in plan_lines(rows, {})[1]] == ["AO3400", "AO3401"]


def test_the_model_names_a_part_with_several_comments():
    rows = [row(design="C1", comment="SELECT", model="SKRR"), row(design="C1", comment="START", model="SKRR")]
    assert [line.label for line in plan_lines(rows, known("C1"))[0]] == ["SKRR"]
    assert [line.label for line in plan_lines(rows[:1], known("C1"))[0]] == ["SELECT"]


@pytest.mark.parametrize("reverse", [False, True])
def test_the_model_belongs_to_the_part_to_buy(reverse):
    """编号对不上的行，型号也是错的；没有要买的料的型号时，列出各行的名称。"""
    wrong = row(comment="10k", model="CBG100505U000T", chosen=("C2",))
    other = row(design="C3", comment="10K", model="OTHER", chosen=("C2",))
    right = row(design="C2", comment="10k 1%", model="0402WGF1002TCE")
    empty = row(design="C2", comment="R", model="")

    def label(*rows):
        [line] = plan_lines(list(rows)[:: -1 if reverse else 1], known("C2"))[0]
        return (line.buy, line.label)

    assert label(wrong, right) == ("C2", "0402WGF1002TCE")
    assert label(empty, right) == ("C2", "0402WGF1002TCE")
    assert label(wrong, other) == ("C2", "10K / 10k" if reverse else "10k / 10K")


def test_doubtful_numbers_are_kept_apart():
    rows = [row(comment="1k", doubt="编号 C1"), row(comment="1k"), row(comment="1k", doubt="编号 C2")]
    assert [u.doubt for u in plan_lines(rows, {})[1]] == ["编号 C1", "", "编号 C2"]
