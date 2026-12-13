# TODO

## High-Speed Gameplay

- [ ] Add a low-latency control path for levels 19-29. Batch short horizontal and rotation taps between screen observations, then verify the resulting pose from pixels before continuing.
- [ ] Make placement selection gravity-aware. Reject routes that cannot finish before landing and choose the best reachable fallback when time is short.
- [ ] Avoid soft-drop input when natural gravity is already one row per frame; measure whether down input adds value at levels 19-29.
- [ ] Validate key pulse duration and arrow/rotation mappings against FCEUX 2.2 on real gameplay at levels 18, 19, and 29.

## Vision and Planning

- [ ] Improve active-piece tracking during fast falls, line-clear animations, and flashing game-over frames using screen capture only.
- [ ] Verify the board, next-piece, score, line, and level ROIs across common FCEUX window sizes and display scaling settings.
- [ ] Tune the Tetris-first strategy with replayable screen captures. Measure Tetris clears, stack height, holes, input misses, and top-outs; keep the right-side I well only when the board state supports it.
- [ ] Add integration tests for missed taps, repeated piece types, fast gravity, and uncertain OCR without reading emulator memory.

## Release Checks

- [ ] Run sustained live trials at starting levels 0, 9, 18, 19, and 29; record scores and survival time.
- [ ] Update setup and troubleshooting docs with tested FCEUX controller mappings, calibration examples, and known high-level limitations.
