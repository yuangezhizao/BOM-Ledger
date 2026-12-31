from pathlib import Path

import openpyxl
import pytest

ORDER_HEADER = [
    "订单编号",
    "订单状态",
    "下单时间",
    "收货人",
    "客户料号",
    "商品编号",
    "品牌",
    "商品类型",
    "商品名称",
    "商品型号",
    "封装格式",
    "订购数量",
    "商品单位",
    "单价（人民币含税）",
    "小计金额（人民币含税）",
    "发货日期",
    "快递公司",
    "快递单号",
    "签收日期",
    "发票号",
    "开票时间",
    "客户代表",
    "归属原订单",
    "bom标识",
    "订单合同编号",
]


def order_row(
    order_no, status, c_code, brand, category, name, model, package, qty, price, received="2026/10/10 11:13", **extra
):
    """extra 按列名补其余列，如 extra={"快递单号": "JDVC0001"} 写成 order_row(..., 快递单号="JDVC0001")。

    已签收的默认带发票号；要没有发票号的，写 发票号=None。
    """
    row = [None] * len(ORDER_HEADER)
    values = {
        "订单编号": order_no,
        "订单状态": status,
        "下单时间": "2026/09/04 23:39",
        "商品编号": c_code,
        "品牌": brand,
        "商品类型": category,
        "商品名称": name,
        "商品型号": model,
        "封装格式": package,
        "订购数量": qty,
        "单价（人民币含税）": price,
        "签收日期": received if status == "已发货" else None,
        "发票号": "2695" if status == "已发货" and received else None,
    }
    for key, value in {**values, **extra}.items():
        row[ORDER_HEADER.index(key)] = value
    return row


def fee_row(amount, header=ORDER_HEADER, column="小计金额（人民币含税）", name="价外费用（配送费）"):
    row = [None] * len(header)
    row[header.index("商品名称")] = name
    row[header.index(column)] = amount
    return row


@pytest.fixture
def order_file(tmp_path: Path) -> Path:
    """模仿立创导出的布局：合计行、表头行、明细行、一行费用和一张已取消的订单。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([None, "￥9.99"])
    ws.append(ORDER_HEADER)
    ws.append(
        order_row(
            "SO-T1",
            "已发货",
            "C88000000001",
            "FOJAN(富捷)",
            "贴片电阻",
            "1kΩ ±1% 100mW 厚膜电阻 编带",
            "FRC0603F1001TS",
            "0603",
            200,
            0.00818,
        )
    )
    ws.append(
        order_row(
            "SO-T1",
            "已发货",
            "C88000000002",
            "HRE(芯声)",
            "贴片电容(MLCC)",
            "100nF ±10% 50V 编带",
            "CGA0603X7R104K500JT",
            "0603",
            100,
            0.0612,
        )
    )
    fee = [None] * len(ORDER_HEADER)
    fee[ORDER_HEADER.index("商品名称")] = "价外费用（配送费）"
    fee[ORDER_HEADER.index("小计金额（人民币含税）")] = 3
    ws.append(fee)
    ws.append(
        order_row(
            "SO-T2",
            "立创商城处理中",
            "C88000000003",
            "SHOU HAN(首韩)",
            "轻触开关",
            "轻触开关 编带",
            "TS35CA 100gf 031",
            "SMD",
            15,
            0.799,
        )
    )
    ws.append(order_row("SO-T3", "已取消", "C88000000004", "X", "Y", "Z", "M", "SMD", 5, 1.0))
    path = tmp_path / "orders.xlsx"
    wb.save(path)
    return path


@pytest.fixture
def make_order_file(tmp_path: Path):
    """写一份最简导出并返回路径：合计行、表头，以及每个 order_row 参数元组一行；extra 按列名补各行的其余列。"""

    def make(name, *rows, **extra):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append([None, "￥0.00"])
        ws.append(ORDER_HEADER)
        for row in rows:
            ws.append(order_row(*row, **extra))
        path = tmp_path / name
        wb.save(path)
        return path

    return make


BOM_HEADER = [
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
    "Secondary Category",
    "Datasheet",
    "Description",
    "LCSC Part Name",
    "Supplier Footprint",
]


def bom_row(quantity, comment="", designator="", **extra):
    """嘉立创 EDA 导出的 BOM 中的一行；extra 按列名补其余列，如 **{"Supplier Part": "C1"}、选用="C2"。"""
    return {"Quantity": quantity, "Comment": comment, "Designator": designator, **extra}


@pytest.fixture
def make_bom(tmp_path: Path):
    """写一份 BOM 并返回路径，末尾带一个空行，与真实导出相同；有「选用」「备注」时放在 Comment 之后，即整理表。"""

    def make(rows, name="P1-V1.xlsx", header=None):
        if header is None:
            added = [column for column in ("选用", "备注") if any(column in row for row in rows)]
            header = [*BOM_HEADER[:3], *added, *BOM_HEADER[3:]]
        wb = openpyxl.Workbook()
        wb.active.append(header)
        for i, row in enumerate(rows, 1):
            wb.active.append([{"No.": i, **row}.get(column, "") for column in header])
        wb.active.append([""])
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(path)
        return path

    return make


@pytest.fixture
def make_sheet(make_bom):
    """整理表：有「选用」「备注」两列，没有填的为空。"""

    def make(rows, name="P1-V1.xlsx"):
        return make_bom(rows, name, [*BOM_HEADER[:3], "选用", "备注", *BOM_HEADER[3:]])

    return make
