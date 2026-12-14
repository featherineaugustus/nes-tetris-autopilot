# The stacker model: features, search and training

This describes the default `strategy: stacker`. Every input is read from pixels; the model
never touches emulator memory. Numbers in this file are simulator results, not live play
(see [performance notes](performance.md)).

## Goal

Reach a 999,999-point maxout from a level 18 start, survive past level 29 (1 row per frame),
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

A third-piece expectation search (`DEEP_WEIGHT` in `planner.py`) averages over the unseen piece.
It is implemented but off: about 15x slower with no measurable gain.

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
6. **Hold-out check.** Play the defaults and the winner on 64 seeds never used for training. The
   tool reports whether the tuned weights beat the defaults; adopt them only if they do.

Fitness per candidate: `maxout rate + 0.5 x Tetris rate + 0.1 x score progress`. Maxout means
at least 230 lines and 999,999 points in the same game. The Tetris-rate term is needed:
scoring survival alone makes the optimizer burn every line (100% survival, about 1% Tetris rate).

`tools/train.py` is the older trainer for the separate `level29` strategy and its
`level29.weights.json` profile; it does not tune `stacker`.

## The training simulator (`tools/benchmark.py`)

- **Rules.** `autopilot/nes_rules.py`: the NES gravity table (1 frame per row from level 29),
  level progression for a level 18 start, line scoring, rotations and spawn rules.
- **Pieces.** The NES reroll rule: roll 0-7, and reroll once (0-6) on a 7 or a repeat of the last
  piece. This makes a repeat about 1/28 likely and each other piece 9/56. It approximates the
  real LFSR; it is not the exact generator. `--source uniform` gives uniform pieces.
- **Stress.** The planner is not given a perfect world: each piece may be observed 0, 1, 3 or 5
  rows late (65/20/10/5%), and 6% of pieces suffer a missed tap, after which it must replan from
  the new pose.
- **Tap budget.** Routes longer than the frames available are truncated at the 30 Hz tap budget, then
  the piece drops from where it ends up.
- **Not modelled.** NES DAS and frame ordering, rotation timing quirks, vision errors, emulator
  focus loss, and line-clear animations.

## Limits and results

Reproduce with `python tools/benchmark.py --seeds 64 --pieces 3000 --strategy stacker
--start-level 18 --goal-lines 230 --goal-score 999999 --stress`. Current held-out results: 77% maxouts and a 57.1% Tetris rate on seeds 0-63; 67% and 55.7% on
the tuner's own 64-game hold-out. Details and the seed sets are in [performance notes](performance.md).
Weights tuned on one seed set score noticeably higher on it than on new seeds, so quote only
held-out numbers. A 70% Tetris rate with consistent maxouts has not been reached, and nothing here
has been validated in FCEUX.

## Papers and projects this builds on

- Dellacherie's hand-tuned Tetris features, as used by Fahey.
- Thiery and Scherrer, "Building Controllers for Tetris" (BCTS) and "Improvements on Learning
  Tetris with Cross-Entropy": the cross-entropy method, hole depth and rows with holes.
- StackRabbit (GreenTea): search with lookahead, a reserved well and I-dependencies.
