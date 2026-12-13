# Vision calibration

The board ROI is stored relative to the FCEUX client image in `config.yaml`. Select only the 10 columns by 20 visible rows; exclude borders, score text, and the preview. Recalibrate after changing FCEUX scaling or window layout. Keep the native game palette visible and avoid overlays.

The detector classifies bright cell interiors, then compares recent frames to estimate the moving tetromino. The next preview ROI is optional and may be set as `next_piece: {left: 0, top: 0, width: 0, height: 0}` using client-image coordinates. Digit OCR uses user-provided glyphs named `0.png` through `9.png` in `assets/digit_templates/`. Create them from a local screenshot with `python tools/build_digit_templates.py capture.png`; select one clean example of each digit and label it in the console. Do not treat OCR as authoritative unless checked against a labeled capture set.

Use dry-run before injecting keys. Compare occupied cells, current piece, preview and target placement with the emulator at several levels. If the estimate is wrong or ambiguous, stop and recalibrate. The current prototype does not provide a labeled-set accuracy claim or robust menu/game-over classifier.
