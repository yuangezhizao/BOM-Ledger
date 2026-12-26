"""咕咕机 GT1 打印用的库位标签（docs/superpowers/specs/2026-12-22-stocktake-locations-design.md §3.5）。

GT1 的打印宽度为 384 点（约 48 mm，每 mm 8 点），多张标签从上往下排成一张长图，之间画虚线供剪开：
- 默认每张 384×200 点（48×25 mm），贴在抽屉面上；
- 小标签每张 384×112 点（48×14 mm），贴在展开约 15 mm 高、宽约 25 cm 的把手上；二维码每格 4 点，只印库位名，在二维码右侧居中、尽量大。
图片要与纸同宽：打印 App 按纸宽缩放图片，裁窄后会被放大。
文字只用 ASCII，不依赖系统字体：标签在 bom-ledger 运行的任何环境中生成，包括没有中文字体的运行镜像。
"""

import json
from dataclasses import dataclass

import qrcode
from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True)
class Layout:
    height: int
    qr_size: int  # 二维码区域的边长，每个小方格取整数个点
    qr_left: int
    qr_top: int
    text_left: int
    name_size: int
    note_size: int
    name_only: bool = False  # 只印库位名，在二维码右侧的区域内水平、垂直居中


WIDTH = 384
LARGE = Layout(height=200, qr_size=168, qr_left=8, qr_top=16, text_left=190, name_size=56, note_size=32)
SMALL = Layout(height=112, qr_size=100, qr_left=8, qr_top=6, text_left=120, name_size=96, note_size=0, name_only=True)
HEIGHT, QR_LEFT, QR_TOP = LARGE.height, LARGE.qr_left, LARGE.qr_top


@dataclass(frozen=True)
class Label:
    pk: int
    name: str  # 库位名，如 A-L01
    note: str  # 只含 ASCII 的说明，如 4cm


def location_barcode(pk: int) -> str:
    """InvenTree 自带的库位码，App 与网页扫到后打开该库位。"""
    return json.dumps({"stocklocation": pk})


def ascii_note(description: str | None) -> str:
    """库位描述中最后一段是 ASCII 时印出，如「左列第 1 抽 · 4 cm」印 4cm；其余不印。"""
    last = (description or "").split("·")[-1].strip()
    return last.replace(" ", "") if last.isascii() else ""


def qr_matrix(data: str) -> list[list[bool]]:
    # 纠错等级 M（约 15%）：主键在 5 位以内时都是 25×25 格，小标签每格 4 点；Q、H 在主键两位起要 29×29 格，每格只剩 3 点，反而难扫。
    code = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(data)
    code.make(fit=True)
    return code.get_matrix()


def _qr_image(data: str, size: int) -> Image.Image:
    matrix = qr_matrix(data)
    module = size // len(matrix)
    image = Image.new("1", (len(matrix) * module, len(matrix) * module), 1)
    draw = ImageDraw.Draw(image)
    for r, row in enumerate(matrix):
        for c, dark in enumerate(row):
            if dark:
                draw.rectangle([c * module, r * module, (c + 1) * module - 1, (r + 1) * module - 1], fill=0)
    return image


def _fit(draw: ImageDraw.ImageDraw, text: str, size: int, width: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.load_default(size=size)
    while draw.textlength(text, font=font) > width and size > 12:
        size -= 2
        font = ImageFont.load_default(size=size)
    return font


def _fit_box(draw: ImageDraw.ImageDraw, text: str, size: int, width: int, height: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.load_default(size=size)
    while size > 12:
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        if right - left <= width and bottom - top <= height:
            break
        size -= 2
        font = ImageFont.load_default(size=size)
    return font


def render(labels: list[Label], small: bool = False) -> Image.Image:
    if not labels:
        raise ValueError("没有要打印的库位")
    layout = SMALL if small else LARGE
    image = Image.new("1", (WIDTH, layout.height * len(labels)), 1)
    draw = ImageDraw.Draw(image)
    for i, label in enumerate(labels):
        top = i * layout.height
        if i:
            for x in range(0, WIDTH, 12):
                draw.line([x, top, x + 5, top], fill=0)
        image.paste(_qr_image(location_barcode(label.pk), layout.qr_size), (layout.qr_left, top + layout.qr_top))
        if layout.name_only:
            x0, x1 = layout.text_left, WIDTH - 8
            font = _fit_box(draw, label.name, layout.name_size, x1 - x0, layout.height * 3 // 4)
            left, up, right, bottom = draw.textbbox((0, 0), label.name, font=font)
            draw.text(
                ((x0 + x1 - (right - left)) / 2 - left, top + layout.height / 2 - (up + bottom) / 2),
                label.name,
                font=font,
                fill=0,
            )
            continue
        text_width = WIDTH - layout.text_left - 4
        name_font = _fit(draw, label.name, layout.name_size, text_width)
        draw.text((layout.text_left, top + layout.height * 0.2), label.name, font=name_font, fill=0)
        if label.note:
            draw.text(
                (layout.text_left, top + layout.height * 0.6),
                label.note,
                font=_fit(draw, label.note, layout.note_size, text_width),
                fill=0,
            )
    return image
