"""Write the task lists (data/) and the Harbor task folders (curriculum/).

  python3 build.py                     the default sizes: 34 eval tasks per family, 400 training rows per family,
                                       each half basic and half hard, taking turns
  python3 build.py --harbor-train 40   also write this many training tasks per family as Harbor folders (default 10)
  python3 build.py --only-extra        write only the transfer and test lists (below) and leave everything else as it is

The transfer eval is two more task lists that no training row resembles. `reworded`: the six families again, on new
seeds (600,000 to 699,999), with every condition said in a second wording and lengths given in millimetres or metres
where the usual wording gives centimetres. `novel`: six families that each lead with a kind of condition the training
families never use (seeds 700,000 to 799,999). 16 tasks per family in each, half basic and half hard.

The test split is the same three lists again on seeds nothing else uses (800,000 to 999,999): `test` like the main
eval, `test_reworded` and `test_novel` like the transfer lists. The eval and transfer lists were used to make choices
during the project (which checkpoint, which reward); the test split is scored once, at the end, for the reported numbers.

A seed is kept only if its task is sound: the reference answer scores 1 on its own test scenes, and those scenes catch
every wrong version the generator lists (a missing condition, a missed unit conversion and so on). Eval seeds are drawn
from 500,000 to 599,999 and training seeds count up from 1,000,000, so the two can never collide. An eval task is also
dropped if its rule and scene description repeat an earlier eval task's or any training task's."""
import argparse
import hashlib
import json
import os
import shutil

from checks import gen

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL_SEEDS, TRAIN_SEED0, LIST_SEED = (500_000, 599_999), 1_000_000, 30
# Further lists: name -> (split passed to the generator, which families, seed range, list seed, tasks per family or None for the default)
EXTRA = {"transfer_reworded": ("reworded", "FAMILIES", (600_000, 699_999), 31, None),
         "transfer_novel": ("novel", "NOVEL", (700_000, 799_999), 32, None),
         "test": ("test", "FAMILIES", (800_000, 899_999), 33, 34),
         "test_reworded": ("reworded", "FAMILIES", (900_000, 949_999), 34, None),
         "test_novel": ("novel", "NOVEL", (950_000, 999_999), 35, None)}
LEVELS = ("basic", "hard")

DOCKERFILE = "FROM python:3.13-slim\nWORKDIR /workspace\n"
TEST_SH = """#!/bin/sh
mkdir -p /logs/verifier
python3 /tests/grade.py /workspace/success.py /tests/scenes.json > /logs/verifier/reward.txt 2>/dev/null || echo 0 > /logs/verifier/reward.txt
"""
TOML = """version = "1.0"

[task]
name = "success-checks/%s"
version = "1"

[metadata]
difficulty = "medium"
category = "robotics"
tags = ["success-check", "%s", "%s", "%s"]

[agent]
timeout_sec = 900.0

[verifier]
timeout_sec = 120.0
"""
INSTRUCTION = """Write the success check for a robot manipulation task.

Save a Python file at `/workspace/success.py` that defines `success(scene)`. It must return True when the rule below holds for the scene it is given and False when it does not. The file may import only `math`, and must not read files or print. It is scored by calling `success` on scenes you cannot see, some where the task is done and some where it is not.

%s
"""


def sign(task):
    return hashlib.sha256(task["prompt"].encode()).hexdigest()


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def harbor(task, root):
    d = os.path.join(root, task["family"], task["id"])
    body = task["prompt"].rsplit("\n\nWrite `success(scene)`.", 1)[0]
    write(os.path.join(d, "task.toml"), TOML % (task["id"], task["split"], task["family"], task["level"]))
    write(os.path.join(d, "instruction.md"), INSTRUCTION % body)
    write(os.path.join(d, "environment", "Dockerfile"), DOCKERFILE)
    write(os.path.join(d, "tests", "test.sh"), TEST_SH, 0o755)
    shutil.copyfile(os.path.join(HERE, "checks", "grade.py"), os.path.join(d, "tests", "grade.py"))
    write(os.path.join(d, "tests", "scenes.json"), json.dumps(task["scenes"]))
    write(os.path.join(d, "tests", "task.json"), json.dumps({k: task[k] for k in ("id", "family", "level", "seed", "split", "kinds", "wrong")}))
    write(os.path.join(d, "solution", "solve.sh"), "#!/bin/sh\ncat > /workspace/success.py <<'EOF'\n%sEOF\n" % task["solution"], 0o755)


ROW = lambda t: {"id": t["id"], "family": t["family"], "level": t["level"], "seed": t["seed"], "split": t["split"], "conditions": t["conditions"], "kinds": t["kinds"]}


def write_list(name, tasks):
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    with open(os.path.join(HERE, "data", name + ".json"), "w") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(ROW(t)) for t in tasks) + "\n]\n")


def extra(per_family, seen):
    """The transfer lists and the test split, with their Harbor folders. `seen`: prompts already used elsewhere."""
    counts, seen = {}, set(seen)
    for name, (split, fams, seeds, list_seed, n) in EXTRA.items():
        rng, tasks, dropped = gen.R(list_seed), [], 0
        for f in getattr(gen, fams):
            kept = []
            while len(kept) < (n or per_family):
                t = gen.make_task(f, rng.i(*seeds), split, LEVELS[len(kept) % 2])
                if t["sound"] and sign(t) not in seen:
                    seen.add(sign(t))
                    kept.append(t)
                else:
                    dropped += 1
            tasks += kept
        write_list(name, tasks)
        root = os.path.join(HERE, "curriculum", name.replace("_", "-"))
        shutil.rmtree(root, ignore_errors=True)
        for t in tasks:
            harbor(t, root)
        counts[name] = {"tasks": len(tasks), "seeds_dropped": dropped}
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-per-family", type=int, default=34)
    ap.add_argument("--train-per-family", type=int, default=400)
    ap.add_argument("--harbor-train", type=int, default=10, help="training tasks per family to write as Harbor folders")
    ap.add_argument("--transfer-per-family", type=int, default=16)
    ap.add_argument("--only-extra", action="store_true", help="write only the transfer and test lists")
    a = ap.parse_args()
    if a.only_extra:  # the prompts of the lists already on disk, so that no test task repeats one
        used = {sign(gen.make_task(r["family"], r["seed"], r["split"], r["level"]))
                for name in ("train", "eval") for r in json.load(open(os.path.join(HERE, "data", name + ".json")))}
        print(json.dumps({"extra": extra(a.transfer_per_family, used)}))
        return
    families = list(gen.FAMILIES)

    train, seen, dropped = [], set(), {"unsound": 0, "repeat": 0}
    per = {f: [] for f in families}
    seed = TRAIN_SEED0
    while any(len(v) < a.train_per_family for v in per.values()):
        for f in families:
            if len(per[f]) < a.train_per_family:
                t = gen.make_task(f, seed, "train", LEVELS[len(per[f]) % 2])
                if t["sound"] and sign(t) not in seen:
                    seen.add(sign(t))
                    per[f].append(t)
        seed += 1
    for i in range(a.train_per_family):  # the list interleaves families, so any prefix is an even mix
        train += [per[f][i] for f in families]

    rng = gen.R(LIST_SEED)
    evals = []
    for f in families:
        kept = []
        while len(kept) < a.eval_per_family:
            t = gen.make_task(f, rng.i(*EVAL_SEEDS), "eval", LEVELS[len(kept) % 2])
            if not t["sound"]:
                dropped["unsound"] += 1
            elif sign(t) in seen:
                dropped["repeat"] += 1
            else:
                seen.add(sign(t))
                kept.append(t)
        evals += kept

    for name, tasks in (("eval", evals), ("train", train)):
        write_list(name, tasks)

    shutil.rmtree(os.path.join(HERE, "curriculum"), ignore_errors=True)
    for t in evals:
        harbor(t, os.path.join(HERE, "curriculum", "eval"))
    for f in families:
        for t in per[f][: a.harbor_train]:
            harbor(t, os.path.join(HERE, "curriculum", "training"))
    moved = extra(a.transfer_per_family, seen)  # after the rmtree above, which clears every Harbor folder
    n_harbor = len(evals) + len(families) * min(a.harbor_train, a.train_per_family) + sum(v["tasks"] for v in moved.values())
    print(json.dumps({"eval": len(evals), "train": len(train), "extra": moved, "harbor_folders": n_harbor, "eval_seeds_dropped": dropped,
                      "last_train_seed": seed - 1}))


if __name__ == "__main__":
    main()
