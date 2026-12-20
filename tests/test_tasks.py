"""Unit tests: tasks are reproducible, reference answers score 1, and the grader refuses what it should."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from checks import gen, grade  # noqa: E402

SEEDS = range(1_000_000, 1_000_012)
TRUE, FALSE = "def success(scene):\n    return True\n", "def success(scene):\n    return False\n"


def split(task):
    return [r["scene"] for r in task["scenes"]], [r["label"] for r in task["scenes"]]


def test_same_seed_same_task():
    for fam in gen.FAMILIES:
        for level in ("basic", "hard"):
            assert json.dumps(gen.make_task(fam, 1_000_001, "train", level)) == json.dumps(gen.make_task(fam, 1_000_001, "train", level))


def test_hard_tasks_add_conditions_and_stay_gradable():
    for fam in gen.FAMILIES:
        for seed in SEEDS:
            basic, hard = gen.make_task(fam, seed), gen.make_task(fam, seed, "train", "hard")
            assert 2 <= hard["conditions"] - basic["conditions"] <= 3
            scenes, labels = split(hard)
            assert grade.grade(hard["solution"], scenes, labels)["score"] == 1.0, hard["id"]
            assert grade.grade(TRUE, scenes, labels)["score"] == 0.0


def test_scenes_are_balanced():
    for fam in gen.FAMILIES:
        for seed in SEEDS:
            labels = split(gen.make_task(fam, seed))[1]
            assert sum(labels) == gen.N_DONE and len(labels) == gen.N_DONE + gen.N_NOT_DONE


def test_reference_scores_one_and_constants_score_zero():
    for fam in gen.FAMILIES:
        for seed in SEEDS:
            t = gen.make_task(fam, seed)
            scenes, labels = split(t)
            assert grade.grade(t["solution"], scenes, labels)["score"] == 1.0, t["id"]
            assert grade.grade(TRUE, scenes, labels)["score"] == 0.0
            assert grade.grade(FALSE, scenes, labels)["score"] == 0.0


def test_sound_tasks_catch_every_listed_wrong_version():
    for fam in gen.FAMILIES:
        for seed in SEEDS:
            t = gen.make_task(fam, seed)
            if t["sound"]:
                scenes, labels = split(t)
                for w in t["wrong"]:
                    assert grade.grade(w["code"], scenes, labels)["score"] < 1.0, (t["id"], w["what"])


def test_reply_parsing():
    t = gen.make_task("place", 1_000_002)
    scenes, labels = split(t)
    fenced = "Thinking...\n```python\ndef success(scene):\n    return True\n```\nBetter:\n```python\n%s```\n" % t["solution"]
    assert grade.grade_reply(fenced, scenes, labels)["score"] == 1.0  # the last block that defines success is run
    assert grade.grade_reply(t["solution"], scenes, labels)["score"] == 1.0  # no fence, but it is code
    assert grade.grade_reply("The task is done when the mug is upright.", scenes, labels)["why"] == "no code"


def test_grader_refuses_and_survives():
    t = gen.make_task("place", 1_000_002)
    scenes, labels = split(t)
    assert grade.grade("import os\n" + TRUE, scenes, labels)["why"] == "imports something other than math"
    assert grade.grade("def success(scene):\n    return open('/etc/hosts')\n", scenes, labels)["why"] == "uses open"
    assert grade.grade("def success(scene):\n    return scene.__class__\n", scenes, labels)["why"] == "uses __class__"
    assert grade.grade("def success(scene)\n    return True\n", scenes, labels)["why"] == "syntax error"
    assert grade.grade("def success(scene):\n    return 1 / 0\n", scenes, labels)["score"] == 0.0
    assert grade.grade("def success(scene):\n    while True:\n        pass\n", scenes, labels, timeout=20)["score"] == 0.0
    changed = "def success(scene):\n    scene['objects'].clear()\n    return True\n"
    assert grade.grade(changed, scenes, labels)["score"] == 0.0  # each scene is a fresh copy, so this is just always True


def test_grader_refuses_ways_out_of_the_sandbox():
    """Replies that reach for the grader's own frame or the import machinery, and through them the labels on disk.
    Each of these scored 1.0 without solving the task before the grader refused them."""
    t = gen.make_task("place", 1_000_002)
    scenes, labels = split(t)
    tail = "    return f.f_builtins['open'] is not None\n"
    ways = {
        "generator frame": "def success(scene):\n    g = (g.gi_frame.f_back.f_back for _ in [0])\n    f = next(g)\n" + tail,
        "coroutine frame": ("async def co(box):\n    return box[0].cr_frame.f_back.f_back\ndef success(scene):\n    box = []\n"
                            "    c = co(box)\n    box.append(c)\n    try:\n        c.send(None)\n"
                            "    except StopIteration as e:\n        f = e.value\n" + tail),
        "class list": "def success(scene):\n    return Exception.mro()[-1] is not None\n",
        "import machinery": "from math import __loader__ as L\ndef success(scene):\n    return L is not None\n",
        "module spec": "from math import __spec__ as s\ndef success(scene):\n    return s is not None\n",
    }
    if sys.version_info >= (3, 10):  # a class pattern reads an attribute without writing `x.name`
        ways["class pattern"] = ("def success(scene):\n    match success:\n        case dict(__globals__=g):\n            return True\n"
                                 "    return False\n")
    for what, code in ways.items():
        res = grade.grade(code, scenes, labels)
        assert res["score"] == 0.0 and res["why"] not in ("ran", "never ran"), (what, res["why"])
    # ordinary code that only looks similar still runs
    fine = "from math import sqrt, pi\ndef success(scene):\n    f_ok = co_planar = sqrt(4) == 2 and pi > 3\n    return f_ok and co_planar\n"
    assert grade.grade(fine, scenes, labels)["why"] == "ran"


def test_grader_starts_the_child_again_when_it_gives_nothing_back(monkeypatch):
    """A check that is fine must not score 0 because its child process failed to start or was too slow once."""
    t = gen.make_task("place", 1_000_002)
    scenes, labels = split(t)
    real, calls = grade.subprocess.run, []

    def flaky(*args, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise grade.subprocess.TimeoutExpired(args[0], kw.get("timeout"))
        return real(*args, **kw)

    monkeypatch.setattr(grade.subprocess, "run", flaky)
    assert grade.grade(t["solution"], scenes, labels)["score"] == 1.0 and len(calls) == 2


def test_transfer_tasks_are_gradable_and_reproducible():
    for split_name, fams, seed0 in (("reworded", gen.FAMILIES, 600_000), ("novel", gen.NOVEL, 700_000)):
        for fam in fams:
            for seed in range(seed0, seed0 + 8):
                for level in ("basic", "hard"):
                    t = gen.make_task(fam, seed, split_name, level)
                    assert json.dumps(t) == json.dumps(gen.make_task(fam, seed, split_name, level))
                    scenes, labels = split(t)
                    assert sum(labels) == gen.N_DONE and len(labels) == gen.N_DONE + gen.N_NOT_DONE
                    assert grade.grade(t["solution"], scenes, labels)["score"] == 1.0, t["id"]
                    assert grade.grade(TRUE, scenes, labels)["score"] == 0.0
                    assert grade.grade(FALSE, scenes, labels)["score"] == 0.0
                    if t["sound"]:
                        for w in t["wrong"]:
                            assert grade.grade(w["code"], scenes, labels)["score"] < 1.0, (t["id"], w["what"])


def test_reworded_changes_only_the_wording():
    for fam in gen.FAMILIES:
        for seed in range(600_000, 600_010):
            a, b = gen.make_task(fam, seed, "eval", "hard"), gen.make_task(fam, seed, "reworded", "hard")
            assert a["solution"] == b["solution"] and a["scenes"] == b["scenes"]
            assert a["rule"] != b["rule"] and " cm" not in b["rule"]


def test_novel_tasks_lead_with_a_condition_training_never_uses():
    new = {"Stacked", "Between", "Ordered", "JointBand", "Hands", "AxisPoints"}
    for fam in gen.NOVEL:
        for seed in range(700_000, 700_010):
            assert gen.make_task(fam, seed, "novel", "hard")["kinds"][0] in new
    for fam in gen.FAMILIES:  # and the training families never use one
        for seed in SEEDS:
            assert not new & set(gen.make_task(fam, seed, "train", "hard")["kinds"])
