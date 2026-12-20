"""Train in segments of GRPO steps and score each segment's weights on the eval.

Each segment is one `train.py` run: it starts from the previous segment's weights (the first from the base model), takes
the next rows of the training list, and saves its weights at the end. `evaluate.py` then scores those weights. The run
stops early when a segment scores more than --drop points below the best segment so far.

  python3 segments.py --name final --segments 3        # 3 segments of 10 steps, an eval after each
  python3 segments.py --name final --segments 5        # run again with a larger count to carry on: finished segments are skipped

Writes runs/<name>-s<k>/ (training) and runs/<name>-s<k>-eval.json.gz (eval) per segment, and prints one line per segment."""
import argparse
import gzip
import json
import os
import subprocess
import sys

import score
from checks import env

env.load()  # before the ledger reads its settings

from checks import ledger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def lines(path):
    return [json.loads(x) for x in open(path) if x.strip()] if os.path.exists(path) else []


def short_of(path):
    """(played, planned) when a saved eval stopped before the end of its list, else None."""
    d = json.load(gzip.open(path, "rt"))
    played, planned = len(d["tries_played"]), d.get("planned")  # files saved before 20 Dec 2026 carry no count
    return (played, planned) if planned and played < planned else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--segments", type=int, default=3)
    ap.add_argument("--steps", type=int, default=10, help="steps per segment")
    ap.add_argument("--reward", default="exact")
    ap.add_argument("--think", type=int, default=8192, help="reply limit in tokens, for training and for the evals")
    ap.add_argument("--lr", type=float, default=4e-5)
    ap.add_argument("--stop-at", type=float, default=None,
                    help="ledger total (USD) at which training stops; default and ceiling: SC_STOP_AT")
    ap.add_argument("--drop", type=float, default=2.0, help="stop when a segment scores this many points below the best so far")
    ap.add_argument("--eval-max-usd", type=float, default=8.0, help="spending cap for each eval; an eval that reaches it stops short of the full list")
    ap.add_argument("--thinking", type=int, default=0, help="1: train and score with the model's built-in thinking on")
    a = ap.parse_args()
    env.river_key()  # say what is missing here, before the first segment starts
    stop_at = ledger.STOP_AT if a.stop_at is None else min(a.stop_at, ledger.STOP_AT)

    row, ckpt, best = 0, None, None
    for k in range(1, a.segments + 1):
        seg = "%s-s%d" % (a.name, k)
        run_dir = os.path.join(HERE, "runs", seg)
        saved = lines(os.path.join(run_dir, "checkpoints.jsonl"))
        if not (saved and saved[-1]["step"] == a.steps):
            cmd = [sys.executable, os.path.join(HERE, "train.py"), "--name", seg, "--steps", str(a.steps), "--save-every", str(a.steps),
                   "--first-row", str(row), "--reward", a.reward, "--think", str(a.think), "--lr", str(a.lr), "--stop-at", str(stop_at),
                   "--thinking", str(a.thinking)]
            subprocess.run(cmd + (["--init-from", ckpt] if ckpt else []), check=True, stdout=subprocess.DEVNULL)
            saved = lines(os.path.join(run_dir, "checkpoints.jsonl"))
        steps = lines(os.path.join(run_dir, "steps.jsonl"))
        if not saved or saved[-1]["step"] != a.steps:
            print(json.dumps({"segment": k, "stopped": "the segment did not finish its steps (ledger stop line, or rows ran out)"}), flush=True)
            return
        ckpt = saved[-1]["path"]
        row += max(s["max_row"] for s in steps) + 1
        out = os.path.join(HERE, "runs", seg + "-eval.json.gz")
        if not os.path.exists(out):
            subprocess.run([sys.executable, os.path.join(HERE, "evaluate.py"), "--name", seg + "-eval", "--checkpoint", ckpt,
                            "--think", str(a.think), "--thinking", str(a.thinking), "--max-usd", str(a.eval_max_usd)],
                           check=True, stdout=subprocess.DEVNULL)
        short = short_of(out)
        if short:  # a score from part of the list must not decide whether training goes on
            print(json.dumps({"segment": k, "stopped": "the eval played %d of %d tries (it reached --eval-max-usd or was interrupted). "
                              "Delete runs/%s-eval.json.gz to run it again, then start this command again." % (short + (seg,))}), flush=True)
            return
        run = score.load(out)
        now = round(100 * score.headline(run), 1)
        print(json.dumps({"segment": k, "steps_so_far": k * a.steps, "score": now, "perfect": round(100 * score.headline(run, k=1), 1),
                          "eval_tasks": sum(len(tasks) for tasks in run.values()),
                          "train_usd": round(sum(s["usd"] for s in steps), 2), "next_row": row, "checkpoint": ckpt}), flush=True)
        if best is not None and now < best - a.drop:
            print(json.dumps({"segment": k, "stopped": "scored %.1f, more than %.1f below the best so far (%.1f)" % (now, a.drop, best)}), flush=True)
            return
        best = now if best is None else max(best, now)


if __name__ == "__main__":
    main()
