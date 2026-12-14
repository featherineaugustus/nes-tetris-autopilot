import numpy as np

from autopilot.config import ROI
from autopilot.gameplay import GameplayGate, has_playfield
from autopilot.nes_rules import Board


def test_playfield_requires_four_matching_rails():
    frame = np.zeros((240, 160, 3), dtype=np.uint8)
    roi = ROI(30, 20, 100, 200)
    frame[18:22, 28:132] = (230, 240, 150)
    frame[219:223, 28:132] = (230, 240, 150)
    frame[20:221, 28:32] = (230, 240, 150)
    frame[20:221, 129:133] = (230, 240, 150)
    assert has_playfield(frame, roi)
    frame[60:180, 129:133] = 0
    assert not has_playfield(frame, roi)


def test_menus_and_stationary_pieces_cannot_arm_gameplay():
    gate = GameplayGate()
    board = Board.empty()
    pose = ("T", 0, 3, 0)
    assert not gate.accept(False, pose, board)
    assert not gate.accept(False, ("T", 0, 3, 1), board)
    assert not gate.accept(True, pose, board)
    assert not gate.accept(True, pose, board)
    assert gate.accept(True, ("T", 0, 3, 1), board)
    assert not gate.accept(False, ("T", 0, 3, 2), board)
    assert not gate.accept(True, ("T", 0, 3, 2), board)


def test_game_over_and_focus_loss_require_a_fresh_fall():
    gate = GameplayGate()
    board = Board.empty()
    assert not gate.accept(True, ("I", 0, 3, 0), board)
    assert gate.accept(True, ("I", 0, 3, 2), board)
    assert not gate.accept(True, None, board)
    assert gate.accept(True, ("O", 0, 4, 0), board)
    assert not gate.accept(True, ("O", 0, 4, 1), board, game_over=True)
    assert not gate.accept(True, ("O", 0, 4, 1), board)
    assert gate.accept(True, ("O", 0, 4, 2), board)
    assert not gate.accept(True, ("O", 0, 4, 2), board, focused=False)
