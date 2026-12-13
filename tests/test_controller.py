from autopilot.controller import SafeController


def test_scan_code_flags_mark_arrows_as_extended():
    assert SafeController._flags("left", False) == 0x0009
    assert SafeController._flags("right", True) == 0x000B
    assert SafeController._flags("down", False) == 0x0009


def test_letter_rotation_keys_are_not_extended():
    assert SafeController._flags("z", False) == 0x0008
    assert SafeController._flags("x", True) == 0x000A
