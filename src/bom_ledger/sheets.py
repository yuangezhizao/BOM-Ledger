from pathlib import Path

import openpyxl
import xlrd


def read_rows(path: Path) -> list[list]:
    """返回第一个工作表的全部单元格值；.xls 用 xlrd 读取（立创的导出是 OLE2 格式），.xlsx 用 openpyxl。"""
    path = Path(path)
    try:
        return _read_first_sheet(path)
    except OSError as exc:
        # 带 errno 的是文件不存在、无权限等真实 I/O 错误；openpyxl 认不出工作簿时抛不带 errno 的 OSError。
        if exc.errno is not None:
            raise
        raise ValueError(f"{path}：不是有效的 .xls 或 .xlsx 文件（{exc}）") from None
    except Exception as exc:  # noqa: BLE001
        # xlrd 与 openpyxl 读损坏文件时抛出的异常类型很多（IndexError、struct.error、zlib.error、KeyError 等），无法逐个列举。
        raise ValueError(f"{path}：不是有效的 .xls 或 .xlsx 文件（{type(exc).__name__}: {exc}）") from None


def _read_first_sheet(path: Path) -> list[list]:
    if path.suffix.lower() == ".xls":
        sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
        return [sheet.row_values(i) for i in range(sheet.nrows)]
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return [list(row) for row in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()


def blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())
