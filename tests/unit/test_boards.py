from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from bom_ledger.boards import COLUMNS, PcbOrder, Picture, board_for, file_stem, pictures, read_boards

ROWS = [
    [
        "P0-灯",
        "雪花灯",
        "241201",
        "灯",
        "https://oshwhub.com/a",
        "https://j.test/1",
        "2024-12-01 17:29:00 ×5（账号1 Y4）",
        "2层 1.6mm 哑黑色 沉金",
        "0",
        "5",
        "2026-12-30",
    ],
    [
        "P29-V1.3.1",
        "掌机",
        "260131",
        "V1.3.1",
        "https://oshwhub.com/b",
        "https://j.test/2",
        "2026-01-31 23:12:00 ×5（账号1 Y35）、2026-06-01 00:05:00 ×10（账号2 Y4）",
        "4层 0.8mm 绿色 沉金、4层 1.0mm 绿色 有铅喷锡",
        "8、2.5",
        "15",
        "2026-12-30",
    ],
]


def write(path, rows=ROWS, header=COLUMNS):
    path.write_text("\n".join(",".join(row) for row in [header, *rows]) + "\n", encoding="utf-8")
    return path


def changed(row, **values):
    cells = list(ROWS[row])
    for column, value in values.items():
        cells[COLUMNS.index(column.replace("_", " "))] = value
    return cells


def test_reads_the_index(tmp_path):
    lamp, console = read_boards(write(tmp_path / "boards.csv"))
    assert (lamp.ipn, lamp.name, lamp.revision, lamp.board, lamp.pieces) == ("P0-灯", "雪花灯", "241201", "灯", 5)
    assert (console.link, console.jira) == ("https://oshwhub.com/b", "https://j.test/2")
    assert console.orders == (
        PcbOrder("2026-01-31 23:12:00", 5, 1, "Y35", "4", "0.8", "绿色", "沉金", Decimal(8)),
        PcbOrder("2026-06-01 00:05:00", 10, 2, "Y4", "4", "1.0", "绿色", "有铅喷锡", Decimal("2.5")),
    )


def test_a_board_is_found_by_its_file_name(tmp_path):
    boards = read_boards(write(tmp_path / "boards.csv"))
    assert board_for(boards, Path("x/P29-V1.3.1.xlsx")).revision == "260131"
    with pytest.raises(ValueError, match="P9-V1.xlsx：索引中没有编号为 P9-V1 的板"):
        board_for(boards, Path("P9-V1.xlsx"))


def test_the_newest_revision_wins(tmp_path):
    later = changed(
        1,
        版本="270101",
        PCB_下单="2027-01-01 09:00:00 ×5（账号1 Y9）",
        PCB_工艺="2层 1.6mm 白色 无铅OSP",
        PCB_实付="0",
        PCB_片数="5",
    )
    boards = read_boards(write(tmp_path / "boards.csv", [*ROWS, later]))
    assert board_for(boards, Path("P29-V1.3.1.xlsx")).revision == "270101"


def test_pictures_are_named_after_the_board_and_the_order(tmp_path):
    lamp, console = read_boards(write(tmp_path / "boards.csv"))
    assert pictures(lamp, lamp.orders[0]) == [
        Picture("顶视图", "P0-灯_241201_Y4_顶视图.png", "P0_241201_Y4_top.png"),
        Picture("底视图", "P0-灯_241201_Y4_底视图.png", "P0_241201_Y4_bottom.png"),
    ]
    assert pictures(console, console.orders[1])[0].file == "P29-V1.3.1_260601_Y4_顶视图.png"
    slash = replace(console, ipn="P29-V1/3")
    assert pictures(slash, slash.orders[0])[0].file == "P29-V1_3_260131_Y35_顶视图.png"


def test_characters_a_file_name_cannot_hold():
    assert file_stem('P1-a/b:c*d?"e"<f>|g\\h') == "P1-a_b_c_d__e__f__g_h"


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([changed(1, 版本="260201")], "第 2 行：版本应为首次下单的日期 260131"),
        ([changed(1, PCB_片数="10")], "第 2 行：PCB 片数应为 15"),
        ([changed(1, 板子="V2")], "第 2 行：编号应为「项目号-板子」"),
        ([changed(1, 编号="V1.3.1")], "第 2 行：编号应为「项目号-板子」"),
        ([changed(0, PCB_下单="2026-01-31 ×5（账号1 Y35）")], "第 2 行：认不出 PCB 下单「2026-01-31 ×5（账号1 Y35）」"),
        ([changed(0, PCB_下单="2026-01-31 23:12 ×5（账号1 Y35）")], "第 2 行：认不出 PCB 下单「2026-01-31 23:12 ×5"),
        (
            [changed(1, PCB_下单="2026-06-01 00:05:00 ×10（账号2 Y4）、2026-01-31 23:12:00 ×5（账号1 Y35）")],
            "第 2 行：PCB 下单要按时间升序",
        ),
        ([changed(1, PCB_工艺="4层 0.8mm 绿色 沉金")], "第 2 行：PCB 工艺有 1 次，PCB 下单有 2 次"),
        ([changed(1, PCB_实付="8")], "第 2 行：PCB 实付有 1 次，PCB 下单有 2 次"),
        ([changed(1, PCB_实付="8、￥2.5")], "第 2 行：认不出 PCB 实付「8、￥2.5」"),
        ([changed(0, PCB_工艺="双面板 1.6 哑黑色 沉金")], "第 2 行：认不出 PCB 工艺「双面板 1.6 哑黑色 沉金」"),
        ([changed(0, PCB_下单="2024-12-01 27:00:00 ×5（账号1 Y4）")], "第 2 行：认不出 PCB 下单「2024-12-01 27:00:00"),
        ([changed(0, PCB_下单="2024-12-01 17:29:00 ×0（账号1 Y4）", PCB_片数="0")], "第 2 行：认不出 PCB 下单"),
        ([changed(0, PCB_工艺="0层 1.6mm 白色 沉金")], "第 2 行：认不出 PCB 工艺「0层"),
        ([changed(0, PCB_工艺="2层 0.0mm 白色 沉金")], "第 2 行：认不出 PCB 工艺「2层 0.0mm"),
        ([changed(0, 导出日期="2026-02-30")], "第 2 行：导出日期「2026-02-30」不对"),
        ([changed(0, OSHWHub="oshwhub.com/a")], "第 2 行：OSHWHub「oshwhub.com/a」不是完整的网址"),
        ([changed(0, OSHWHub="https://oshwhub/a")], "第 2 行：OSHWHub「https://oshwhub/a」不是完整的网址"),
        ([changed(0, Jira="https://?")], "第 2 行：Jira「https://?」不是完整的网址"),
        ([changed(0, Jira="x")], "第 2 行：Jira「x」不是完整的网址"),
        ([[*ROWS[0], "多"]], "第 2 行：有 12 列，应为 11 列"),
        (
            [changed(1, PCB_下单="2026-01-31 08:00:00 ×5（账号1 Y4）、2026-01-31 23:12:00 ×10（账号2 Y4）")],
            "第 2 行：同一天有两次下单的订单号相同",
        ),
        (
            [changed(0, 编号="P0-A/B", 板子="A/B"), changed(0, 编号="P0-A_B", 板子="A_B")],
            "第 3 行：P0-A_B 与 P0-A/B 换成文件名后相同",
        ),
        ([changed(1, 名称="")], "第 2 行：名称是空的"),
        ([ROWS[1], ROWS[0]], "第 3 行：没有按首次下单的时间升序"),
        ([ROWS[0], ROWS[0]], "第 3 行：编号与版本与第 2 行重复"),
    ],
)
def test_the_index_is_checked(tmp_path, rows, message):
    with pytest.raises(ValueError, match="boards.csv") as error:
        read_boards(write(tmp_path / "boards.csv", rows))
    assert message in str(error.value)


def test_boards_of_one_day_are_ordered_by_time(tmp_path):
    same_day = changed(0, 编号="P9-V2", 板子="V2", PCB_下单="2024-12-01 17:28:00 ×5（账号1 Y3）")
    with pytest.raises(ValueError, match="没有按首次下单的时间升序"):
        read_boards(write(tmp_path / "boards.csv", [ROWS[0], same_day]))
    assert len(read_boards(write(tmp_path / "boards.csv", [same_day, ROWS[0]]))) == 2


def test_addresses_may_have_capitals_and_queries(tmp_path):
    row = changed(0, OSHWHub="HTTPS://OSHWHub.com/a", Jira="https://j.test:8080?id=1#x")
    assert read_boards(write(tmp_path / "boards.csv", [row]))[0].link == "HTTPS://OSHWHub.com/a"


def test_a_wrong_header(tmp_path):
    with pytest.raises(ValueError, match="表头应为 编号,名称"):
        read_boards(write(tmp_path / "boards.csv", header=COLUMNS[1:]))
