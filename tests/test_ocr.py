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
