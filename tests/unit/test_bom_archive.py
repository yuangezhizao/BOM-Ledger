import csv

import pytest
from click.testing import CliRunner

from bom_ledger.boards import read_boards
from bom_ledger.bom_archive import archive_bom
from bom_ledger.cli import main
from tests.conftest import BOM_HEADER, bom_row
from tests.unit.test_boards import write


@pytest.fixture
def boards(tmp_path):
    return read_boards(write(tmp_path / "boards.csv"))


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def test_a_raw_export_becomes_a_csv(tmp_path, make_bom, boards):
    raw = make_bom([bom_row(2, "10uF", "C1,C2", Value=6.2)], "raw/P29-V1.3.1.xlsx")
    result = archive_bom([raw], boards, tmp_path / "bom")
    rows = read(tmp_path / "bom/boards/P29-V1.3.1_260131.csv")
    assert (result.written, result.unchanged, rows[0]) == (1, 0, BOM_HEADER)
    assert rows[1:] == [["1", "2", "10uF", "C1,C2", "", "6.2", *[""] * 9]]


def test_packages_get_four_digits(tmp_path, make_bom, boards):
    """表格软件把 0603 变成 603 时补回来；别的列与别的位数不动。"""
    rows = [
        bom_row(1, 301, "R1", **{"Footprint": 603, "Supplier Footprint": 402}),
        bom_row(1, "x", "R2", **{"Footprint": 51005, "Supplier Footprint": "1206", "Value": 100}),
    ]
    archive_bom([make_bom(rows, "raw/P0-灯.xlsx")], boards, tmp_path)
    found = [(r[2], r[4], r[5], r[14]) for r in read(tmp_path / "boards/P0-灯_241201.csv")[1:]]
    assert found == [("301", "0603", "", "0402"), ("x", "51005", "100", "1206")]


def test_taobao_links_lose_tracking_parameters(tmp_path, make_bom, boards):
    """归档是公开的，参数可能与账号有关；链接可以在任何一列，前后可以有别的文字，别的网站不动。"""
    item = "https://item.taobao.com/item.htm"
    other = "https://atta.szlcsc.com/a.pdf?spm=1&id=2"
    row = bom_row(
        1,
        "x",
        "U1",
        Datasheet=f"{item}?id=96&mi_id=0000a&spm=b.c/d.1",
        Description=f"见{item}?spm=1&id=60&_u=q&skuId=7#top，或 http://detail.tmall.com/item.htm?mi_id=9",
        **{"LCSC Part Name": other},
    )
    archive_bom([make_bom([row], "raw/P0-灯.xlsx")], boards, tmp_path)
    found = dict(zip(*read(tmp_path / "boards/P0-灯_241201.csv"), strict=True))
    assert found["Datasheet"] == f"{item}?id=96"
    assert found["Description"] == f"见{item}?id=60&skuId=7，或 http://detail.tmall.com/item.htm"
    assert found["LCSC Part Name"] == other


ITEM, TMALL, PDF = "https://item.taobao.com/item.htm", "http://detail.tmall.com/item.htm", "https://x.test/a.pdf"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # 嘉立创 EDA 用英文逗号连接一格中的几条链接
        (f"{ITEM}?id=1&spm=X,{TMALL}?mi_id=Y&id=2&skuId=5", f"{ITEM}?id=1,{TMALL}?id=2&skuId=5"),
        (f"{ITEM}?id=1&spm=X,{PDF}?spm=1&id=3", f"{ITEM}?id=1,{PDF}?spm=1&id=3"),
        (f"{ITEM}?id=1&spm=X;5V", f"{ITEM}?id=1;5V"),
        (f"见({ITEM}?spm=X&id=1)，黑色", f"见({ITEM}?id=1)，黑色"),
        # 没有编码的中文后面还有参数
        (f"{ITEM}?id=1&q=开关&mi_id=Y&skuId=5&_u=X", f"{ITEM}?id=1&skuId=5"),
        ("https://s.taobao.com/search?q=贴片&spm=X", "https://s.taobao.com/search"),
        ("https://item.taobao.com/商品?id=1&spm=X", "https://item.taobao.com/商品?id=1"),
        ("HTTPS://DETAIL.M.TMALL.COM/item.htm?mi_id=1&id=2#top", "HTTPS://DETAIL.M.TMALL.COM/item.htm?id=2"),
        # 别的网站
        ("https://item.taobao.company/a?key=2&spm=Y", "https://item.taobao.company/a?key=2&spm=Y"),
        ("https://item.taobao.com.other.org/a?spm=Y", "https://item.taobao.com.other.org/a?spm=Y"),
    ],
)
def test_where_a_taobao_link_ends(tmp_path, make_bom, boards, text, expected):
    archive_bom([make_bom([bom_row(1, "x", "U1", Datasheet=text)], "raw/P0-灯.xlsx")], boards, tmp_path)
    found = dict(zip(*read(tmp_path / "boards/P0-灯_241201.csv"), strict=True))
    assert found["Datasheet"] == expected


def test_same_content_is_unchanged_and_new_content_overwrites(tmp_path, make_bom, boards):
    out = tmp_path / "bom"
    archive_bom([make_bom([bom_row(1, "1k", "R1")], "raw/P0-灯.xlsx")], boards, out)
    again = archive_bom([make_bom([bom_row(1, "1k", "R1")], "raw/P0-灯.xlsx")], boards, out)
    changed = archive_bom([make_bom([bom_row(1, "2k", "R1")], "raw/P0-灯.xlsx")], boards, out)
    assert [(r.written, r.unchanged) for r in (again, changed)] == [(0, 1), (1, 0)]
    assert read(out / "boards/P0-灯_241201.csv")[1][2] == "2k"


def test_only_raw_exports_and_nothing_is_written_when_one_is_wrong(tmp_path, make_bom, boards):
    """整理表中的备注可能有私人内容，不能误放进公开的归档。"""
    good = make_bom([bom_row(1, "1k", "R1")], "raw/P0-灯.xlsx")
    filled = make_bom([bom_row(1, "1k", "R1", 备注="私人")], "raw/P29-V1.3.1.xlsx")
    short = make_bom([bom_row(1, "1k", "R1")], "short/P29-V1.3.1.xlsx", BOM_HEADER[:10])
    for bad, message in ((filled, "是整理表"), (short, "缺列 Secondary Category")):
        with pytest.raises(ValueError, match=message):
            archive_bom([good, bad], boards, tmp_path / "bom")
        assert not (tmp_path / "bom").exists()


def test_the_command(tmp_path, make_bom, monkeypatch):
    monkeypatch.delenv("INVENTREE_API_HOST", raising=False)
    index = write(tmp_path / "boards.csv")
    raw = make_bom([bom_row(1, "1k", "R1")], "raw/P0-灯.xlsx")
    result = CliRunner().invoke(main, ["archive-bom", str(raw), "--boards", str(index), "--out", str(tmp_path / "bom")])
    assert result.output == "归档 1 份，新写入或改动 1，相同 0\n"


def test_two_exports_of_one_board(tmp_path, make_bom, boards):
    files = [make_bom([bom_row(1, value, "R1")], f"{value}/P0-灯.xlsx") for value in ("1k", "2k")]
    with pytest.raises(ValueError, match="两份原始导出都是 P0-灯"):
        archive_bom(files, boards, tmp_path / "bom")
    assert not (tmp_path / "bom").exists()


def test_an_empty_export_is_not_archived(tmp_path, make_bom, boards):
    with pytest.raises(ValueError, match="没有数据"):
        archive_bom([make_bom([], "raw/P0-灯.xlsx")], boards, tmp_path / "bom")
