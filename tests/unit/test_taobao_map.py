import pytest

from bom_ledger.eda_search import Candidate
from bom_ledger.taobao_map import IPN, model_words, pack_size, read_map, update_map, write_map
from bom_ledger.taobao_orders import read_hars
from tests.taobao import item, order, write_har


def candidate(c_code, model, brand="Everest-semi(顺芯)", category="音频接口芯片"):
    return Candidate(c_code, model, brand, "QFN-20", category, "音频编解码器")


@pytest.mark.parametrize(
    ("title", "style", "words"),
    [
        ("原装正品 ES8311 丝印8311 贴片QFN-20 音频解码IC", "", ["ES8311"]),
        ("全新原装正品 74HC165PW TSSOP-16 8位移位寄存器", "", ["74HC165PW"]),
        ("原装正品 SGM4056-6.8YTDE8G/TR 丝印SG7 TDFN-8", "", ["SGM4056-6.8YTDE8G/TR"]),
        ("SHT30温湿度传感器芯片31/35/40/C3 SHT30-DIS", "SHT40 ±3% 全新原装", ["SHT40", "SHT30", "SHT30-DIS"]),
        ("原装0402贴片电容10uF(106) ±20% 10V X5R CL05A106MP5NUNC", "", ["CL05A106MP5NUNC"]),
        ("原装 IP5306 ESOP8 移动电源芯片 IP67", "", ["IP5306"]),
        ("咪头 6*5mm 电容式 驻极体话筒 灵敏度52DB", "", []),
        ("1.25mm间距端子线2P3P4P5P6P7P8P 28AWG", "0.1m;4P双头同向线（5条）", []),
    ],
)
def test_model_words(title, style, words):
    assert model_words(title, style) == words


@pytest.mark.parametrize(
    ("title", "style", "size"),
    [
        ("0603贴片LED", "0603蓝色 （100个)", "100"),
        ("0402贴片电容 10UF 精度±10% （100只）", "", "100"),
        ("圆形强力磁铁", "直径3mm;厚度2mm;一件20个（国标N52）", "20"),
        ("原装正品 ES8311", "", "1"),
        ("十字扁平头螺丝", "M2*4=(4.0)(200粒)304洗白", "200"),
        ("云台电机 3205b", "去除限位满10个包邮", "1"),
        ("排座 50个一包", "2*4P（20只）", ""),
        ("端子线 5条 10条 20条", "", ""),
    ],
)
def test_pack_size_is_blank_when_ambiguous(title, style, size):
    assert pack_size(title, style) == size


@pytest.fixture
def run(tmp_path):
    """写一份 HAR 并更新对应表，返回 {(商品 ID, 款式): 行}。"""
    path = tmp_path / "map.csv"

    def _run(*orders, search=lambda word: []):
        export = write_har(tmp_path / "export.har", *orders)
        result = update_map(path, read_hars([export]), search)
        return result, {(row["商品 ID"], row["型号款式"]): row for row in read_map(path)}

    _run.path = path
    return _run


def one(rows):
    return next(iter(rows.values()))


def test_only_an_exact_and_unique_model_is_prefilled(run):
    row = one(
        run(
            order("1", "交易成功", [item("原装 ES8311 QFN-20")], "1.00"),
            search=lambda word: [candidate("C81", "ES8311")],
        )[1]
    )
    assert (row["匹配"], row["编号"], row["型号"], row["品牌"], row["封装"], row["分类"], row["描述"]) == (
        "完全一致",
        "C81",
        "ES8311",
        "Everest-semi(顺芯)",
        "QFN-20",
        "音频接口芯片",
        "音频编解码器",
    )
    assert (row["处理"], row["每件个数"], row["库位"]) == ("", "1", "")


@pytest.mark.parametrize(
    ("title", "found", "match"),
    [
        ("原装 BMP280 LGA-8", [candidate("C82", "CPS123")], "查不到"),
        ("原装 VS1053B LQFP-48", [candidate("C83", "VS1053B-L")], "只对上前缀"),
        ("原装 W25Q128JVSIQ SOP8", [candidate("C84", "W25Q128JVSIQ"), candidate("C85", "W25Q128JVSIQ")], "多个候选"),
        ("GY-521 模块 MPU-6050 六轴", [candidate("C86", "MPU-6050")], "多个候选"),
        ("咪头 驻极体", [], "没有型号"),
        ("原装 ES8311 QFN-20", None, "查询失败"),
    ],
)
def test_everything_else_is_only_listed(run, title, found, match):
    row = one(run(order("1", "交易成功", [item(title)], "1.00"), search=lambda word: found)[1])
    assert (row["匹配"], row["编号"], row["型号"]) == (match, "", "")


def test_the_brand_in_the_title_picks_one_of_several_makers(run):
    found = [candidate("C87", "LMV321IDBVR", "TI(德州仪器)"), candidate("C88", "LMV321IDBVR", "UMW(友台半导体)")]
    row = one(
        run(order("1", "交易成功", [item("原装正品 UMW LMV321IDBVR SOT-23-5")], "1.00"), search=lambda word: found)[1]
    )
    assert (row["匹配"], row["编号"]) == ("完全一致", "C88")


def test_closed_and_top_up_orders_add_no_rows(run):
    _, rows = run(
        order("1", "交易关闭", [item("甲")], "1.00"), order("2", "充值成功", [item("乙", item_id="2")], "1.00")
    )
    assert rows == {}


def edit(path, number=0, **values):
    rows = read_map(path)
    rows[number] |= values
    write_map(path, rows)


def test_rerun_keeps_what_the_author_filled_in(run):
    first = order("1", "交易成功", [item("原装 ES8311")], "1.00")
    run(first, search=lambda word: [candidate("C81", "ES8311")])
    edit(run.path, 处理="入账", 编号="C99", 每件个数="5", 库位="A-R03", 品牌="")
    result, rows = run(first, order("2", "交易成功", [item("新商品", item_id="2")], "1.00", at="2026-05-01 00:00:00"))
    row = rows[("900000000001", "")]
    assert (row["处理"], row["编号"], row["每件个数"], row["库位"], row["品牌"]) == ("入账", "C99", "5", "A-R03", "")
    assert (result.added, result.total, result.pending) == (1, 2, 1)
    assert set(rows) == {("900000000001", ""), ("2", "")}


def test_a_retried_search_only_fills_blank_columns(run):
    bought = order("1", "交易成功", [item("原装 ES8311 QFN-20")], "1.00")
    assert one(run(bought, search=lambda word: None)[1])["匹配"] == "查询失败"
    [row] = read_map(run.path)
    write_map(run.path, [row | {"型号": "作者填的型号", "描述": "作者填的描述", "库位": "A-R03"}])
    row = one(run(bought, search=lambda word: [candidate("C81", "ES8311")])[1])
    assert (row["匹配"], row["编号"], row["型号"], row["描述"], row["库位"]) == (
        "完全一致",
        "C81",
        "作者填的型号",
        "作者填的描述",
        "A-R03",
    )
    assert row["品牌"] == candidate("C81", "ES8311").brand != ""


def test_a_skipped_product_is_not_searched_again(run):
    bought = order("1", "交易成功", [item("原装 ES8311 QFN-20")], "1.00")
    run(bought, search=lambda word: None)
    write_map(run.path, [row | {"处理": "跳过"} for row in read_map(run.path)])
    searched = []
    row = one(run(bought, search=lambda word: searched.append(word) or [candidate("C81", "ES8311")])[1])
    assert (searched, row["编号"], row["型号"], row["匹配"]) == ([], "", "", "查询失败")


def test_tb_does_not_depend_on_the_order_of_lines_bought_together(run):
    lines = [item("锅仔片", "红色", item_id="77", sub=sub) for sub in ("9999", "1111")]
    for bought in (lines, lines[::-1]):
        run(order("1", "交易成功", bought, "2.00"))
        write_map(run.path, [row | {"编号": "TB"} for row in read_map(run.path)])
        assert one(run(order("1", "交易成功", bought, "2.00"))[1])["编号"] == "TB-77-SUB-1111"


def test_purchases_are_counted_over_all_orders(run):
    _, rows = run(
        order("1", "交易成功", [item("甲", quantity=2)], "1.00", at="2025-01-02 00:00:00"),
        order("2", "交易成功", [item("甲")], "1.00", at="2026-03-04 00:00:00"),
    )
    assert one(rows)["购买"] == "2 单 3 件，2025-01-02 至 2026-03-04"


def test_a_board_only_matches_a_board(run):
    """标题写着主控型号的开发板：立创有同名的板子时才预填，不会配成芯片。"""
    chip, board = candidate("C2040", "RP2040-Zero"), candidate("C535", "RP2040-Zero", "Waveshare(微雪电子)", "开发板")
    row = one(
        run(order("1", "交易成功", [item("微雪RP2040-Zero PICO开发板")], "1.00"), search=lambda word: [chip, board])[1]
    )
    assert (row["匹配"], row["编号"]) == ("完全一致", "C535")


def numbers(path):
    return {row["型号款式"]: row["编号"] for row in read_map(path)}


def test_tb_depends_only_on_the_product_and_the_style(run):
    """编号与行的顺序、同一商品还有哪些款式无关，重做一份对应表得到相同的编号；没有 skuId 时用首次购买的子订单号，前缀不同。"""
    orders = [
        order(
            "1",
            "交易成功",
            [
                item("螺丝", "M2*3", item_id="77", sku="501"),
                item("螺丝", "M2*4", item_id="77", sub="9101"),
                item("螺丝", item_id="77"),
            ],
            "3.00",
            at="2025-01-01 00:00:00",
        ),
        order("2", "交易成功", [item("螺丝", "M2*4", item_id="77", sub="9102")], "1.00", at="2026-01-01 00:00:00"),
    ]
    run(*orders)
    write_map(run.path, [row | {"编号": "tb"} for row in reversed(read_map(run.path))])
    _, rows = run(*orders)
    assert {style: row["编号"] for (_, style), row in rows.items()} == {
        "M2*3": "TB-77-SKU-501",
        "M2*4": "TB-77-SUB-9101",
        "": "TB-77",
    }
    assert all(IPN.match(row["编号"]) for row in rows.values())


def test_the_link_follows_the_latest_purchase_with_a_sku(run):
    first = order("1", "交易成功", [item("螺丝", "M2*3", item_id="77", sku="501")], "1.00", at="2025-01-01 00:00:00")
    run(first)
    row = one(run(first, order("2", "交易成功", [item("螺丝", "M2*3", item_id="77")], "1.00"))[1])
    assert (row["skuId"], "skuId=501" in row["商品链接"]) == ("501", True)


def test_refunded_products_are_not_listed(run):
    _, rows = run(order("1", "交易成功", [item("甲", item_id="1", refund="退款成功"), item("乙", item_id="2")], "1.00"))
    assert list(rows) == [("2", "")]


def test_ids_come_from_the_link(run):
    """表格软件会把 12 位的纯数字改成科学计数法，两列 ID 改坏了也不影响，下次运行时重写。"""
    bought = order("1", "交易成功", [item("甲")], "1.00")
    run(bought)
    run.path.write_text(run.path.read_text(encoding="utf-8-sig").replace(",900000000001,", ",9E+11,"), encoding="utf-8")
    assert read_map(run.path)[0]["商品 ID"] == "900000000001"
    result, _ = run(bought)
    assert result.added == 0
    assert ",900000000001," in run.path.read_text(encoding="utf-8-sig")


def test_whitespace_in_the_style_does_not_add_a_second_row(run):
    bought = order("1", "交易成功", [item("甲", "SY6288DAAC\t（封装 SOT-23）")], "1.00")
    run(bought)
    result, rows = run(bought)
    assert (result.added, list(rows)) == (0, [("900000000001", "SY6288DAAC （封装 SOT-23）")])


def test_a_file_saved_as_gbk_is_read(run):
    run(order("1", "交易成功", [item("甲", "红色")], "1.00"))
    run.path.write_bytes(run.path.read_text(encoding="utf-8-sig").encode("gb18030"))
    assert read_map(run.path)[0]["型号款式"] == "红色"


@pytest.mark.parametrize(
    ("old", "new", "message"), [("处理,编号", "编号,处理", "表头"), ("?id=900000000001", "", "第 2 行的商品链接")]
)
def test_a_damaged_table_is_rejected(run, old, new, message):
    run(order("1", "交易成功", [item("甲")], "1.00"))
    run.path.write_text(run.path.read_text(encoding="utf-8-sig").replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_map(run.path)


def test_a_line_break_in_a_cell_is_read_as_a_space(run):
    run(order("1", "交易成功", [item("商品1")], "1.00"))
    run.path.write_text(
        run.path.read_text(encoding="utf-8-sig").replace("商品1", '"商品\r\n1\n\n号"'), encoding="utf-8", newline=""
    )
    [row] = read_map(run.path)
    assert row["商品名称"] == "商品 1 号"
