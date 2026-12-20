# Success checks: teaching a model to write "is the task done?" for robots

Every robot manipulation task needs a success check: a function that looks at the state of the scene and says whether the task is done. People write these by hand. This project post-trains an open model with GRPO to write them, and measures the gain on an eval built here.

**Result (19 December 2026).** The base model is Qwen/Qwen3.6-35B-A3B. After 10 GRPO steps with its built-in thinking on ($14 of training), on a test split of tasks it never trained on, scored once, 4 tries per task:

| Reply budget | Base model | After training | Gain in points (95% interval) |
|---|---|---|---|
| 8,192 tokens (base model at its better setting, thinking off) | 63.2% | **92.0%** | **+28.8** (25.1 to 32.4) |
| 16,384 tokens, thinking on for both | 89.0% | **95.1%** | **+6.1** (3.6 to 8.7) |

Most of the gain at the smaller budget is the model learning to finish inside it: the untrained model does well when it has twice the tokens to think. The gain at the larger budget is the part that is better checks, and the trained model gets there on about half the tokens. The gain carries to tasks worded differently and to kinds of condition never used in training: +21.4 and +21.6 points at the smaller budget, +3.7 and +5.0 at the larger one. Two things did not work: training with thinking off (three recipes, all level with the untrained model's best setting) and a second segment of thinking-on training, after which the model lost the format of its replies. The project report and the daily logbook, which cover every run including the ones that went wrong, will be added to this repository when they are final.

## One task
The model is shown how the scene's state is laid out, the objects in the scene, and a rule in plain English, for example:

> 1. `yellow_cup` is inside `basket`: its centre is within `basket`'s inner footprint, and between the inside floor and the rim.
> 2. `blue_bottle` is upside down: its own z axis is within 10 degrees of straight down.
> 3. `flap` is open at least 30 degrees.

It replies with one Python function, `success(scene)`. It has no tools and gets one reply.

**Scoring.** The function is run on 24 test scenes the model never sees: 12 where the task is done and 12 where it is not. Score = (share of done scenes accepted) + (share of not-done scenes rejected) − 1, floored at 0. A correct function scores 1. Always answering True, always answering False, or guessing scores about 0. A function that forgets one condition scores 0.92 at best, because every condition fails on its own in at least one of the 12 not-done scenes.

**Why the answers can be trusted.** Each condition of a rule owns one part of the scene and can place it so the condition holds or fails, never within 6 mm or 2 degrees of the boundary the rule draws. A scene is done exactly when every condition was placed to hold. The reference function labels each scene independently, and the scene is kept only when the two agree. Among the 12 not-done scenes, every condition fails on its own at least once.

**What the grader refuses.** A reply is run in its own Python process that has `math` and a short list of builtins. It is not run, and scores 0, if it imports anything else, uses any name that starts with two underscores, or looks up the attributes that lead from a running generator back to the grader's own frame. The grader first published here (release v1.0) missed that last group, and private names imported from `math`. A check on 20 December found six ways to write a reply that read the answer file through those gaps and scored 1.0 without solving the task; they are now unit tests. None of the 25,548 saved model replies tried any of them. This guards the setting used here, one reply and no tools. Under Harbor an agent with a shell in the task's container can change the container itself, as with any task that is verified where the agent worked.

## Six families, two levels
A `basic` task has its family's own one to four conditions. A `hard` task adds two or three conditions from other families. The eval and the training list are half of each.

| Family | What it tests |
|---|---|
| `place` | Positions on the table: zones, distances, left/right/near/far, lifted clear. Rule in cm, state in metres. |
| `contain` | Inside a container or resting on a support, where the fixture may be moved and turned. |
| `orient` | Upright, on its side, upside down, facing a direction, parallel to another object: read from quaternions. |
| `joint` | Drawers, lids and dials (metres or radians in the state, cm or degrees in the rule), and what the grippers hold. |
| `count` | All, none, at least, exactly or at most k of several like objects meet a condition. |
| `compound` | Three or four conditions across the families above, sometimes with an either/or. |

## The transfer eval
The main eval's tasks come from the same generator as the training tasks: new seeds, but the same kinds of condition in the same wording. Two more lists test what that cannot. No training row resembles either.

| List | What changes | Tasks |
|---|---|---|
| `reworded` | The six families on new seeds, every condition said in a second wording, lengths in millimetres or metres where the usual wording gives centimetres. Same scenes and same reference answers as the usual wording would have. | 96 |
| `novel` | Six families that each lead with a kind of condition the training families never use: one object stacked on another, an object between two others, three objects in a stated order, a joint partly open between two limits, what the grippers themselves are doing, and an object lying with its top pointing a stated way. | 96 |

## The test split
The eval and the transfer lists were used to make choices during the project: which checkpoint, which reward, which reply limit. Numbers read off those same tasks at the end would flatter the result a little. So the reported numbers come from a test split on seeds nothing else uses, scored once: `test` (204 tasks, like the main eval), `test_reworded` (96) and `test_novel` (96).

| Test list | Base model, thinking off | Final weights, thinking on | Gain in points (95% interval) |
|---|---|---|---|
| `test` | 63.2% | 92.0% | +28.8 (25.1 to 32.4) |
| `test_reworded` | 68.3% | 89.7% | +21.4 (16.7 to 26.3) |
| `test_novel` | 70.2% | 91.8% | +21.6 (16.7 to 26.6) |

All at the 8,192-token reply limit. An earlier set of weights, trained with thinking off for 20 steps, scored 88.3%, 84.0% and 93.0% on the same lists.

At the 16,384-token limit with thinking on for both:

| Test list | Base model | Final weights | Gain in points (95% interval) |
|---|---|---|---|
| `test` | 89.0% | 95.1% | +6.1 (3.6 to 8.7) |
| `test_reworded` | 88.5% | 92.1% | +3.7 (0.2 to 7.3) |
| `test_novel` | 89.4% | 94.4% | +5.0 (1.4 to 8.4) |

**Re-grade (20 December).** Every number on this page recomputes exactly from the saved run files with `score.py`. Grading all 24,012 saved tries again from their saved replies, with the grader as it is now, reproduces 23,925 of the recorded scores. The other 87 were all recorded as 0 and score more now, and in none of them was the model's answer the reason:
- 7: the grader's child process gave nothing back on the laptop at the time. The grader now tries a second time.
- 77: the reply's code was whole but its code fence was not (a closing mark with no opening one, a thinking mark left in the reply, an indented block, code written straight after the mark), and the first grader ran the wrong stretch of text. 72 of the 77 are in the second thinking-on segment, the one discarded for losing the format of its replies.
- 3: the reply named a variable `object`, which the first grader refused. All three are in that segment too.

The tables keep the scores as recorded. Corrected, the final weights would read 95.4% on `test` at 16,384 tokens (gain +6.4, interval 3.9 to 8.9) and 90.0% on `test_reworded` at 8,192 (gain +21.7); the earlier thinking-off weights 88.5% and 84.2% in place of 88.3% and 84.0%; and the discarded second segment 57.7% in place of 49.7% on the eval list. No base-model figure in the tables moves.

To score them: `python3 evaluate.py --name test-base --tasks data/test.json --think 8192`, the same with `--thinking 1 --checkpoint <river:// path>` for the trained weights, then `python3 score.py runs/test-base.json.gz runs/test-final.json.gz`. Add `--think 16384 --thinking 1` to both for the larger budget.

## What is in this repository
| Path | What it holds |
|---|---|
| `checks/gen.py` | Seed → task: scene, rule, reference function, test scenes, and wrong versions the scenes must catch. |
| `checks/grade.py` | The grader. Standard library only; the same file is copied into every Harbor task's `tests/`. |
| `checks/river_env.py`, `checks/ledger.py` | The River environment (one task, one reply) and the spend ledger. |
| `build.py` | Writes `data/eval.json` (204 tasks), `data/train.json` (2,400 rows), the two transfer lists (`data/transfer_reworded.json`, `data/transfer_novel.json`, 96 tasks each), the test split (`data/test*.json`, 396 tasks) and the Harbor folders under `curriculum/`. |
| `verify_local.py` | Checks every Harbor folder without Docker. |
| `evaluate.py` | Plays a task list through River and saves every try, with the model's thinking text when thinking is on. |
| `train.py` | GRPO training on River: 16 groups of 8 tries per step, groups whose tries all score the same are dropped. `--reward exact` holds half the reward back for a check that gets every scene right. `--thinking 1` trains with the model's built-in thinking on. |
| `segments.py` | Runs training in segments of 10 steps, each from the last segment's weights, with an eval after each. |
| `score.py` | Scores one eval run, or the gain between two, with 95% bootstrap intervals. |
| `trainer_check.py` | Sends one 6-token example to River's trainer, with no sampling and no GRPO code, and prints what River answers and what it reports about worker capacity. |
| `tests/` | Unit tests. |
| `docs/` | `system.svg` is the system diagram; `deep_dive/` holds one solved and one failed reply to a training task; `model_card.md` is the card on the model's page; `make_pdf.py` turns the report and logbook into PDFs. |

`curriculum/` is generated, not stored in git: `python3 build.py` rebuilds it byte for byte from the seeds, on any Python from 3.9.

## Run it
```
./reproduce.sh --free     # free: build, verify all 852 Harbor folders, run the unit tests
```
This takes about 10 minutes on a laptop and needs Python 3.9 or newer, plus pytest (or uv) for the unit tests.

The paid steps need Python 3.12 or newer for the River client (`python3 -m pip install -r requirements.txt`) and a `RIVER_API_KEY`: copy `.env.example` to `.env` and fill it in; the scripts read that file themselves. `SC_STOP_AT` caps total spend, default $20, and `evaluate.py` does not replace a saved run unless `--overwrite` is given:
```
python3 evaluate.py --name probe --per-family 5 --tries 8 --max-usd 2   # first look: 30 tasks, 240 tries
python3 evaluate.py --name base --think 8192                            # the full eval: 204 tasks, 4 tries each
SC_STOP_AT=40 python3 segments.py --name think --segments 1 --thinking 1 --stop-at 30   # the final recipe: 10 GRPO steps, then the eval (about $17)
```
With Docker running, any task also runs under Harbor: `harbor run -p curriculum/eval/place -a oracle`. All 852 folders scored 1.0 this way with Harbor 0.30.0 at release v1.0. After the grader fixes of 20 December, two samples of 42 (one per family from each of the seven lists) were run again and all 84 scored 1.0; the cheating reply that scored 1.0 on a v1.0 folder scored 0, and a reply with a broken code fence around a right answer scored 1.0.

## The tasks as a download
All 852 Harbor tasks are in one zip on the [v1.2 release](https://github.com/FelixW1020/success-checks/releases/tag/v1.2): https://github.com/FelixW1020/success-checks/releases/download/v1.2/tasks.zip . `./reproduce.sh --free` rebuilds the same folders from seeds. The v1.0 and v1.1 zips hold the same tasks with earlier graders; only `tests/grade.py` in each folder differs.

## The trained weights
The final LoRA adapter (rank 32, 5.1 GB, for `Qwen/Qwen3.6-35B-A3B-FP8`) is at https://huggingface.co/swim2433/success-checks-qwen3.6-35b-lora with a model card. All scores here were measured on the training service's copy. The export's file headers were checked against the base model: each of its 30,970 adapted layers names a base weight of matching shape. Loading it with Transformers and PEFT is untested.

## Not done yet
- Loading the exported adapter outside the training service and re-scoring it there.
- Transfer to a different layout of the scene state. Every task so far uses the same keys, quaternions, metres and radians.
- Rules written loosely, the way a person would. Every rule here is precise, templated English.
- A recipe that keeps improving past 10 steps with thinking on. A second segment broke the model's reply format.
- A repeat of the final run with another seed. The final weights come from one run.
- A hand-ordered curriculum; `train.py` trains on an even mix of families and levels.

## Known flaws
- One sentence of the second wording is ambiguous. "On top of" is reworded as "its centre is above the support's top face", and some replies read "above" as "higher than" and leave out the footprint test. On `test_reworded` at 16,384 tokens, replies accept 12% (base model) and 5% (final weights) of the scenes that fail only by footprint, against 1% and 0% in the usual wording. It costs both models a few tenths of a point on that list and was found after the list was scored, so the list is unchanged.
- All experiments were run with the first grader. Its faults are listed above with their effect on each number; a new training run would see slightly different rewards.

## Credits and license
MIT, see `LICENSE`. `evaluate.py` and `checks/ledger.py` are adapted from the fellowship's Connect 4+ GRPO reference, which is MIT licensed; its notice is kept in `LICENSE-reference`.
