# Track 1: a broad answer settles the narrower question

Core v115, registry v113 and release v113 apply rows A1–A14 of the
[P0 pair table](p0.md#pair-table), with A15 parked in the
[plan](../broad-answers-prove.md#decisions).
The predecessor is core v114, registry v112 and release v112.

## Package

[track1_build.py](track1_build.py) uses the current safe generator's rule
builders and validates the package, registry and release with
`tools.package_successor`. The [build manifest](track1-build.json)
records member changes, redirects and SHA-256 hashes for all 42 files.
The published package has the following members.

- **17 proof helpers.** Each reads and pins a current source assertion.
  It yields 1 for the current proving value, 0 otherwise. An absent or
  retracted assertion yields 0 with no input pin. The shared line 12a
  helper is new. The v113 EIC helper stays at its published version.
- **14 effective answers.** A current explicit answer wins and is pinned
  alone. Otherwise the rule reads proofs in order through the first
  proving helper and yields `yes`. If none proves, the existing narrower
  question stays where v114 asks it.
- **Eight consumer successors.** The SSA worksheet v5, SLI worksheet v7,
  direct FTC rule v6, and v2 of Schedule 1 line 26, the ODC return and
  spouse gates, the CTC spouse gate and Schedule 8812 line 22 read the
  effective answers. Their category literals keep the original fact types.
  The published rule notes record the redirects.

Registry v113 extends v112 with 39 citizens and the v115 package. Release
v113 attests the new registry. The latest selector picks v115, older cores
stay selectable by pin, and v115 inherits v114's loader declarations. The
required-versus-read allowlist carries the existing direct FTC closure
check from v5 to v6.

The historical P0 scratch package had 15 effective answers and eight
consumer successors, including line 2d. Track 1 first added the missing
line 22 successor. After final review, the current scratch generator and
published package both use line 22 v2 and line 2d v1. The scratch generator
uses v114's loader declarations and omits the published consumer notes.
Its core and release coordinates match the published successor and its
replay uses a separate fingerprint.

## Review repairs

- **B1.** SSA territorial absence covers Schedule 8812 lines 2a and 2c.
  The line 2d subtotal also needs return-wide evidence for Form 2555
  lines 45 and 50 in line 2b. The downstream credit gates act after that
  subtotal and modified AGI can publish. Final review parked A15 and
  restored v114's line 2d in v115. Track 1 rebuilt the three unmerged
  package files and removed the line 2d successor and its effective rule.
  Both territorial proof helpers still serve A12–A14. Four synthetic
  cases on the CTC and ODC templates verify that lines 2d and 3 stay
  unpublished and line 19 stays blocked on both cores with Form 2555
  present or unresolved. These cases exercise Form 2555 answer standing.
- **S1.** The adopted-reader census uses the required-versus-read
  expression walker and checks dependency, pin and missing declarations.
  A seeded expression-only categorical collect verifies the detection
  path. The census finds eight incumbent consumers on v114 and only
  proof and effective rules reading the raw narrower facts on v115.
- **S2.** The live tests compare the complete saved scope entries for
  the targeted question against v114 when neither answer is present,
  when a source gives a non-proving value, when it is corrected away,
  and when it is retracted. A separate SLI case leaves the Form 4563 and
  Puerto Rico members unanswered after Form 2555 is proved. The live
  lifecycle parametrization checks 186 histories. The controls replay
  checks those 186 plus two joint line-12a histories.
- **S3.** The P0 page identifies its historical pins and the current
  scratch and published replay targets. A9 cites Publication 915 page 6.
  The plan and roadmap describe the current proving value, including a
  correction to that value. The plan, roadmap and retrospective record
  the A15 disposition and the rebuilt adoption.
- **N1.** The v113 and v114 cases construct a successor adoption and
  resolve the resulting history through the live coordinator. The
  sale-only migration is empty and the saved pages agree. These cases
  cover resolution of an adopted history.

The first Track 1 review also found that Schedule 8812 line 22 reads
Schedule 1 line 15 inside its expression. On a Part II-B return the
current line 22 uses the settled effective answer, so the refundable
credit lines resolve. The live module checks this against cases with
neither answer and a non-proving Schedule 2 Part II answer.

## Replay

The full-surface replay compares saved pages, attachments, explanation
graphs and report rows after the existing sale migration. The published
comparison uses v114 and rebuilt v115 in three parallel shards plus three
sale shards. Each part binds every case key to its act-list digest.

| Cases | Lists | Saved on both cores | Same migration error on both |
| --- | ---: | ---: | ---: |
| Recorded | 775 | 764 | 11 |
| Synthetic | 345 | 344 | 1 |
| **Total** | **1,120** | **1,108** | **12** |

[Track 1 replay pins](track1-replay-pins.json) identify the published cores,
census, saved-page changes and full-surface differences. The historical
[P0 pins](replay-pins.json) identify the original scratch package. The
error set is the same as P0's. No recorded list moved on the saved page.
The current corpus drops the nine A15 histories and includes the five
Part II-B histories added after P0. Of the 199 milestone synthetic
histories in that corpus, 58 change on the saved page. Two withdrawn A15
histories previously moved. The six remaining histories that use SSA
territorial absence to prove a Form 4563 or SLI territorial answer each
leave eleven fields blocked where A15 had published them. Only the
proving Part II-B history moves among the five added cases. All 788
fields that resolve agree with the fully answered v114 templates.

The [controls](replay-controls.json) use published v115 as the safe
candidate and scratch builds for the answer-blind and presence-only
variants. They include 188 provenance histories and 14 cases for each of
the two negative designs. The presence-only design drops the narrower
question for a non-proving value, and the answer-blind design overrides
the explicit answer. The published candidate preserves both contracts.
The comparator rejects all 13 applicable standard mutations.

## Local checks

- The v115 live module and schema registry passed 40 tests in one run.
- The v115 package module passed all 11 tests. The fast lane passed 2,386
  tests with eight skipped.
- Mypy passed on both v115 test modules. All 42 build manifest digests
  match the rebuilt files. The current scratch and published candidates
  agree on the proving Part II-B replay case.

## Reproduce

Run from the repository root with Bash and the project's Python
dependencies, on the curated tree (published v114 and v115). Give the run
its own system temporary directory.

```sh
set -e
E=docs/phases/engine-breadth/milestones/broad-answers-prove-evidence
T1_DIR="$(python3 -c 'import tempfile; print(tempfile.mkdtemp(prefix="broad-answers-t1."))')"
mkdir "$T1_DIR/runtime"
export TMPDIR="$T1_DIR/runtime" PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1
timeout 120 pytest tests/test_broad_answers_prove_v115_package.py
timeout 900 python3 "$E/probe.py" prepare "$T1_DIR/inputs"
timeout 600 python3 "$E/probe.py" prepare-sales "$T1_DIR/inputs"
pids=()
for shard in 0 1 2; do
  timeout 6000 python3 "$E/probe.py" shard v115 \
    "$T1_DIR/inputs/input-$shard.json" "$T1_DIR/part-$shard.json" --workers 2 &
  pids+=("$!")
  timeout 3000 python3 "$E/probe.py" shard v115 \
    "$T1_DIR/inputs/sale-input-$shard.json" "$T1_DIR/sale-part-$shard.json" --workers 1 &
  pids+=("$!")
done
for pid in "${pids[@]}"; do wait "$pid"; done
timeout 300 python3 "$E/probe.py" compare "$T1_DIR/inputs" "$T1_DIR"/part-*.json \
  "$T1_DIR"/sale-part-*.json --published v115 --capture "$T1_DIR/track1-pins.json"
diff "$E/track1-replay-pins.json" "$T1_DIR/track1-pins.json"
timeout 1800 pytest tests/test_broad_answers_prove_v115_live.py
```

Controls on the same tree (each takes a few minutes):

```sh
for design in answer-blind presence; do
  timeout 600 python3 "$E/probe.py" build "$T1_DIR/$design" --design "$design"
done
timeout 6000 python3 "$E/probe.py" controls v115 "$T1_DIR/answer-blind" \
  "$T1_DIR/presence" "$T1_DIR/controls.json" --workers 3
diff "$E/replay-controls.json" "$T1_DIR/controls.json"
timeout 600 python3 "$E/probe.py" agreement
```
