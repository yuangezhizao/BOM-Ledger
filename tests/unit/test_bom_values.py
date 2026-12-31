import pytest

from bom_ledger.bom_values import doubts, values


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("4.7k", {("R", "4700")}),
        ("4K7", {("R", "4700")}),
        ("0R", {("R", "0")}),
        ("5.1kΩ", {("R", "5100")}),
        ("10 kΩ ±1%", {("R", "10000")}),
        ("200k/1%", {("R", "200000")}),
        ("NC/25℃/10k/0402", {("R", "10000")}),
        ("容值:10µF;精度:±20%;额定电压:10V", {("F", "1e-05")}),
        ("100nF", {("F", "1e-07")}),
        ("0.1uF", {("F", "1e-07")}),
        ("22p", {("F", "2.2e-11")}),
        ("4.7uH", {("H", "4.7e-06")}),
        ("3.3Ω 100nF", {("R", "3.3"), ("F", "1e-07")}),
        ("104", set()),
        ("CL05A106MP5NUNC", set()),
        ("ESP32-S3-WROOM-1-N8R8", set()),
        ("USB Type-C 16P", set()),
    ],
)
def test_values(text, expected):
    assert values(text) == expected


def test_a_description_proves_or_disproves_each_row():
    rows = [("C1", "5.1k", "阻值:10kΩ;"), ("C1", "10k", "阻值:10kΩ;"), ("C2", "0.1uF", "容值:100nF")]
    assert doubts(rows) == ["编号 C1 的描述是「阻值:10kΩ;」", "", ""]


def test_without_a_description_one_number_cannot_have_two_values():
    """分不出哪一行是对的，所以都不可信；读不出值的也在内。"""
    rows = [("C1", "10uF", ""), ("C1", "1uF", ""), ("C1", "TBD", ""), ("C2", "1uF", "")]
    reason = "编号 C1 同时用在 10uF、1uF、TBD 上"
    assert doubts(rows) == [reason, reason, reason, ""]


def test_three_digit_codes_are_compared_with_each_other_only():
    assert [bool(d) for d in doubts([("C1", "104", ""), ("C1", "475", "")])] == [True, True]
    assert doubts([("C1", "100", ""), ("C1", "100R", "")]) == ["", ""]


@pytest.mark.parametrize("texts", [("0Ω", "TBD"), ("SELECT", "START"), ("0.1uF", "100nF"), ("10k", "10k 1%")])
def test_different_names_of_one_part_are_fine(texts):
    assert doubts([("C1", text, "") for text in texts]) == ["", ""]


def test_other_quantities_in_the_description_are_ignored():
    """磁珠的描述写阻抗，电容的写耐压，没有同类的值时不能说对不上。"""
    assert doubts([("C1", "10uF", "阻值:10kΩ")]) == [""]


def test_a_text_with_several_values_is_not_judged():
    assert doubts([("C1", "10uF/22uF", "容值:1uF")]) == [""]
