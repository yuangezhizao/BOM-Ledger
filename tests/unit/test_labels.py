import json

import pytest

from bom_ledger.labels import (
    HEIGHT,
    QR_LEFT,
    QR_TOP,
    SMALL,
    WIDTH,
    Label,
    ascii_note,
    location_barcode,
    qr_matrix,
    render,
)


def test_qr_codes_stay_25_modules_up_to_5_digit_keys():
    """纠错等级 M：主键在 5 位以内时都是 25×25 格，小标签每格 4 点。"""
    assert {len(qr_matrix(location_barcode(pk))) for pk in (1, 6, 50, 999, 99999)} == {25}


def test_location_barcode_matches_inventree():
    assert location_barcode(12) == '{"stocklocation": 12}'
    assert json.loads(location_barcode(12)) == {"stocklocation": 12}


@pytest.mark.parametrize(
    "description, note",
    [
        ("左列第 1 抽 · 4 cm", "4cm"),
        ("右列第 9 抽 · 8 cm", "8cm"),
        ("P29 的余料", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_only_ascii_notes_are_printed(description, note):
    assert ascii_note(description) == note


def test_labels_are_stacked_at_gt1_width():
    image = render([Label(1, "A-L01", "4cm"), Label(2, "A-L02", "4cm"), Label(3, "A-R03-P29", "")])
    assert image.size == (WIDTH, HEIGHT * 3) == (384, 600)
    assert image.mode == "1"


def test_each_label_carries_its_own_qr_code():
    labels = [Label(7, "A-L01", "4cm"), Label(1234, "B-R09", "8cm")]
    image = render(labels)
    for i, label in enumerate(labels):
        matrix = qr_matrix(location_barcode(label.pk))
        module = 168 // len(matrix)
        top, left = i * HEIGHT + QR_TOP, QR_LEFT
        for r, row in enumerate(matrix):
            for c, dark in enumerate(row):
                pixel = image.getpixel((left + c * module + module // 2, top + r * module + module // 2))
                assert (pixel == 0) == dark, (label.name, r, c)


def test_no_labels_is_an_error():
    with pytest.raises(ValueError):
        render([])


def test_small_labels_fit_a_15mm_handle():
    """把手展开约 15 mm 高：小标签每张 48×14 mm，二维码每格 4 点（12.5 mm），只印库位名。"""
    labels = [Label(6, "A-L01", "4cm"), Label(150, "A-R03-P29", ""), Label(50, "B-R09", "8cm")]
    image = render(labels, small=True)
    assert image.size == (WIDTH, SMALL.height * 3) == (384, 336)
    for i, label in enumerate(labels):
        matrix = qr_matrix(location_barcode(label.pk))
        module = SMALL.qr_size // len(matrix)
        top = i * SMALL.height + SMALL.qr_top
        assert module == 4
        assert top + module * len(matrix) <= (i + 1) * SMALL.height
        for r, row in enumerate(matrix):
            for c, dark in enumerate(row):
                x = SMALL.qr_left + c * module + module // 2
                y = top + r * module + module // 2
                assert (image.getpixel((x, y)) == 0) == dark, (label.name, r, c)
    # 库位名在二维码右侧，靠近纸的右边也有字
    assert [x for x in range(300, WIDTH) for y in range(SMALL.height) if image.getpixel((x, y)) == 0]


def test_small_labels_print_the_name_only():
    with_note = render([Label(6, "A-L01", "4cm")], small=True)
    without_note = render([Label(6, "A-L01", "")], small=True)
    assert with_note.tobytes() == without_note.tobytes()
