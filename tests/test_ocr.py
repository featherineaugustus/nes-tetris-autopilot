import numpy as np

from autopilot.ocr import DigitOCR


def test_builtin_digit_recognizer_reads_all_digits_without_templates():
    glyphs = DigitOCR.GLYPHS
    scale, gap = 8, 3
    width = 10 * (3 * scale) + 9 * gap
    image = np.zeros((5 * scale, width), dtype=np.uint8)
    x = 0
    for digit in "0123456789":
        bits = np.array([[int(v) for v in row] for row in glyphs[digit]], dtype=np.uint8)
        image[:, x:x + 3 * scale] = np.repeat(np.repeat(bits, scale, axis=0), scale, axis=1) * 255
        x += 3 * scale + gap
    assert DigitOCR("").read(image) == ("0123456789", 1.0)
    assert DigitOCR("").read(image, digit_count=10) == ("0123456789", 1.0)


def test_hud_reader_chooses_the_complete_digit_row_over_label_fragments():
    ocr = DigitOCR("")
    image = np.zeros((58, 108), dtype=np.uint8)
    image[0:3, 4:104] = 255
    for index, digit in enumerate("257"):
        glyph = np.array([[int(bit) for bit in row] for row in ocr.GLYPHS[digit]], dtype=np.uint8)
        image[14:44, 4 + index * 36:34 + index * 36] = np.repeat(np.repeat(glyph, 6, axis=0), 10, axis=1) * 255
    assert ocr.read_hud(image, 3, 27) == ("257", 1.0)


def test_stroke_checks_distinguish_the_reported_digit_pairs():
    ocr = DigitOCR("")
    for actual, confused in (("2", "7"), ("7", "2"), ("0", "5"), ("5", "0")):
        glyph = np.array([[int(bit) for bit in row] for row in ocr.GLYPHS[actual]], dtype=np.uint8)
        image = np.repeat(np.repeat(glyph, 5, axis=0), 5, axis=1) * 255
        assert ocr._stroke_digit(image, confused) == actual
