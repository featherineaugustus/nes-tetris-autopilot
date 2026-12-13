# Vision calibration

The board ROI is stored relative to the FCEUX client image in `config.yaml`. Select only the 10 columns by 20 visible rows; exclude borders, score text, and the preview. Recalibrate after changing FCEUX scaling or window layout. Keep the native game palette visible and avoid overlays.

The detector combines bright cell interiors, active-piece colors, and recent frame changes to track moving tetrominoes. The next preview ROI is optional and may be set as `next_piece: {left: 0, top: 0, width: 0, height: 0}` using client-image coordinates. Built-in 3x5 glyph recognition reads score, level, and lines when each HUD ROI contains only its digits. Select number glyphs without the `SCORE`, `LEVEL`, or `LINES` labels. For a custom palette, optional templates named `0.png` through `9.png` can be created from local screenshots with `python tools/build_digit_templates.py capture.png`; label one clean example of each digit in the console. Check OCR against a known screen before relying on it.

Use dry-run before injecting keys. Compare occupied cells, current piece, preview and target placement with the emulator at several levels. If the estimate is wrong or ambiguous, stop and recalibrate. The current prototype does not provide a labeled-set accuracy claim or robust menu/game-over classifier.
