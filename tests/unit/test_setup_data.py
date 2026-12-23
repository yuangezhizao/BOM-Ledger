from bom_ledger.setup_data import drawer_specs


def test_drawers_follow_the_two_cabinets():
    specs = drawer_specs()
    assert len(specs) == 45
    assert len({name for _, name, _ in specs}) == 45
    assert specs[0] == ("A", "A-L01", "左列第 1 抽 · 4 cm")
    assert specs[17] == ("A", "A-L18", "左列第 18 抽 · 4 cm")
    assert specs[18] == ("A", "A-R01", "右列第 1 抽 · 8 cm")
    assert specs[27] == ("B", "B-L01", "左列第 1 抽 · 8 cm")
    assert specs[-1] == ("B", "B-R09", "右列第 9 抽 · 8 cm")
    assert sum(1 for cabinet, _, _ in specs if cabinet == "A") == 27
