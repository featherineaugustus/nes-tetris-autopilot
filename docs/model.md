# The stacker model: features, search and training

This describes the default `strategy: stacker`. Every input is read from pixels; the model
never touches emulator memory. Numbers in this file are simulator results, not live play
(see [performance notes](performance.md)).

## Goal

Reach a 999,999-point maxout from a level 19 start, survive past level 29 (1 row per frame),
and keep the Tetris rate as high as possible. Tetris rate is `4 x Tetrises / total lines`.
The maxout comes first: a lower Tetris rate is acceptable if it is what keeps the stack alive.

## How a move is chosen

For each piece the planner (`autopilot/planner.py`, `plan`) does a shallow search:

1. **Candidates.** Enumerate every reachable landing (rotation, column, row) from the piece's
   observed pose. Reachability uses a breadth-first search over NES moves: shifts, the original
   A/B rotations, paired shift+rotate inputs, and gravity steps for tucks under overhangs.
2. **Score each landing** by locking it on a copy of the board and applying the evaluator below.
3. **Timing penalty.** Routes are sent open-loop as hyper-taps at the NES ceiling of 30 Hz (a
   one-frame press then a one-frame release, `HYPERTAP_FRAMES = 2`). A route needs
   `inputs x 2 + 1` frames; the frames available are `rows to fall x frames per row` (1 at
   level 29). Routes using more than 80% of the fall time are penalised, and routes that cannot
   finish get a large penalty so the planner only picks them when nothing else fits. Tuck routes
   that wait for gravity carry an extra penalty.
4. **One-piece lookahead.** Keep the best 6 candidates. For each, add 0.9 x the best evaluator
   score of the known next piece on the resulting board. The best total wins.


## The evaluator (`evaluate_stacker`, `autopilot/dellacherie.py`)

A weighted sum of board features; higher is better. Column 9 is reserved as the Tetris well.

| Feature | Meaning | Sign |
| --- | --- | --- |
| `land` | Landing height of the piece (centre of its cells) | penalty |
| `eroded` | Lines cleared x piece cells that were in them (Dellacherie) | reward |
| `row_trans` | Filled/empty changes along each row, walls count as filled | penalty |
| `col_trans` | Filled/empty changes down each column, floor counts as filled | penalty |
| `hole` | Empty cells with a filled cell above | penalty |
| `wells` | Cumulative depth of single-wide wells (Dellacherie) | penalty |
| `hole_depth` | Filled cells stacked above each column's first hole (BCTS) | penalty |
| `hole_rows` | Rows containing at least one hole (BCTS) | penalty |
| `bump` | Height differences between neighbours in columns 0-8 (well excluded) | penalty |
| `idep` | Columns 0-8 at least 3 deep that only a vertical I can fill (StackRabbit-style) | penalty |
| `top` | Height of the tallest column in 0-8 | penalty |
| `well` | Height of column 9, scaled down as danger rises | penalty |
| `ready` | How full columns 0-8 are in the four rows a vertical I in column 9 would clear | reward |
| `tetris` | A four-line clear | bonus |
| `burn` | A 1-3 line clear, scaled by how safe the stack is | penalty |
| `clear_bonus` | A 1-3 line clear when the stack is dangerously high | bonus |

`danger` runs from 0 to 1 as the stack (columns 0-8) rises from `danger_start` to
`danger_start + danger_span` rows. It switches the behaviour: while the stack is low the model
holds the well and penalises burns; as the stack gets high it stops reserving the well and
rewards clearing lines to survive.

All weights live in the `STACKER` dictionary. The feature code works on row bitmasks and
column tuples at C speed; `tests/test_dellacherie.py` checks the features against hand counts.

## How the weights are trained

Method: the **cross-entropy method (CEM)**, `tools/tune.py`. It is a derivative-free search
that suits a noisy objective such as "did the game survive":

1. Start from the current `STACKER` weights as the mean of a Gaussian (standard deviation 20% of
   each weight, at least 0.3).
2. Sample a population of candidate weight sets (default 24). Clamp them: `danger_start` 2-14,
   `danger_span` at least 1, every other weight at least 0.
3. **Race the candidates.** Every candidate plays 8 seeded games. The top 30% play the rest of
   a 32-game set. Weak candidates cost 8 games instead of 32. All games of a stage go to the
   process pool in one flat batch.
4. **Rank** by fitness (below) and refit the Gaussian to the best half of the survivors.
5. Repeat for the requested rounds, keeping the best candidate seen.
6. **Hold-out check.** Play the defaults and the winner on 96 seeds never used for training. The
   tool reports whether the tuned weights beat the defaults; adopt them only if they do.

Fitness per candidate: `score progress + 0.5 x maxout rate + 0.05 x Tetris rate`, averaged over games
(progress is the score as a fraction of 999,999; it is the main signal because full maxouts are rare
under realistic disturbances). Scoring survival alone makes the optimizer burn every line (100%
survival, about 1% Tetris rate), which is why progress and rate are part of the fitness. Each weight
has a `STACKER` (`n.`) and a `STACKER_L29` (`l.`) copy, 36 numbers in total.

`tools/train.py` is the older trainer for the separate `level29` strategy and its
`level29.weights.json` profile; it does not tune `stacker`.

## The training simulator (`tools/benchmark.py`)

- **Rules.** `autopilot/nes_rules.py`: the NES gravity table (1 frame per row from level 29),
  level progression for a level 19 start, line scoring, rotations and spawn rules.
- **Pieces.** The real NES generator (`--source nes`, the default): a 16-bit LFSR stepped every frame,
  first roll `((state >> 8) + spawnCount) & 7`, and on a 7 or a repeat a second roll
  `((state >> 8) & 7) + spawnID` modulo 7, with 30-110 random frames between pieces. It is not a
  uniform draw and has no fixed order. `--source reroll` and `--source uniform` exist for comparison.
- **Stress.** The planner is not given a perfect world: each piece is observed 0, 1, 2, 3, 5 or 8 frames
  late (25/25/20/15/10/5%, which is more rows at faster gravity), 6% of pieces suffer a missed tap,
  after which it must replan from the new pose, and with `--glitch p` a piece lands at a random legal
  spot with probability `p` (live replays showed 2-4% while benchmarks were running on the same PC,
  about 1% on a quiet machine).
- **Tap budget.** Routes longer than the frames available are truncated at the 30 Hz tap budget, then
  the piece drops from where it ends up.
- **Not modelled.** NES DAS and frame ordering, rotation timing quirks, vision errors, emulator
  focus loss, and line-clear animations.

## Limits and results

Reproduce with `python tools/benchmark.py --seeds 96 --pieces 4000 --strategy stacker
--start-level 19 --goal-score 999999 --stress --glitch 0.01`. Held-out simulator results: 66% maxouts
(86% with no misplaced pieces) and a 27% Tetris rate. Live in FCEUX: four games from level 19 gave 760,580,
628,880 and 849,840 points (each topping out at level 29-30) and then a **999,999 maxout** at 379 lines;
the details, including why the three earlier games ended, are in [performance notes](performance.md).
A 70% Tetris rate with consistent maxouts has not been reached, and four games do not prove reliability.

Tuning is now in two phases (`python -m tools.tune --phase early|late`): **early** tunes the weights for levels
below 29 to maximize maxouts *before level 29* (games stop at level 29; the score is the main signal, so the tuner
rewards Tetrises only where they pay), and **late** keeps those and tunes the level-29+ weights for survival and
finishing the score. Two weights were added: `prep` (keeps the stack low on levels 26-28) and `tuck` (the cost of a
placement that needs a tuck). Early phase, held out on 96 games with 1% misplaced pieces: 17% maxouts before level
29 against 0% for the old weights (55% against 2% with no misplaced pieces), Tetris rate 53% against 39%. Late phase:
no improvement on held-out games (41% against 44% maxouts at any point), so `STACKER_L29` is unchanged.

Two weight sets are tuned together: `STACKER` below level 29 and `STACKER_L29` from level 29, where gravity
is one row per frame and a deep well that only an I can fill is fatal.

## Papers and projects this builds on

- Dellacherie's hand-tuned Tetris features, as used by Fahey.
- Thiery and Scherrer, "Building Controllers for Tetris" (BCTS) and "Improvements on Learning
  Tetris with Cross-Entropy": the cross-entropy method, hole depth and rows with holes.
- StackRabbit (GreenTea): search with lookahead, a reserved well and I-dependencies.
