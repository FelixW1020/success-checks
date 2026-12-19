"""Check every Harbor task folder without Docker, using only the files in the folder.

For each task: run solution/solve.sh with /workspace pointed at a temporary folder, then score what it wrote with the
task's own tests/grade.py and tests/scenes.json. The reference answer must score 1.0. A function that always answers
True, one that always answers False, and every wrong version listed in tests/task.json must score below 1.0 (the two
constant ones must score 0).

  python3 verify_local.py curriculum/eval curriculum/training"""
import json
import os
import subprocess
import sys
import tempfile


def score(task_dir, code_path):
    out = subprocess.run([sys.executable, os.path.join(task_dir, "tests", "grade.py"), code_path,
                          os.path.join(task_dir, "tests", "scenes.json")], capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def check(task_dir):
    """Problems found in one task folder (an empty list means it passed)."""
    bad = []
    for need in ("task.toml", "instruction.md", "environment/Dockerfile", "tests/test.sh", "solution/solve.sh"):
        if not os.path.exists(os.path.join(task_dir, need)):
            bad.append("missing " + need)
    with tempfile.TemporaryDirectory() as tmp:
        solve = open(os.path.join(task_dir, "solution", "solve.sh")).read().replace("/workspace", tmp)
        subprocess.run(["sh", "-c", solve], check=True)
        answer = os.path.join(tmp, "success.py")
        if score(task_dir, answer) != 1.0:
            bad.append("reference answer does not score 1")
        other = os.path.join(tmp, "other.py")
        for what, code in (("always True", "def success(scene):\n    return True\n"), ("always False", "def success(scene):\n    return False\n")):
            open(other, "w").write(code)
            if score(task_dir, other) != 0.0:
                bad.append(what + " does not score 0")
        for w in json.load(open(os.path.join(task_dir, "tests", "task.json")))["wrong"]:
            open(other, "w").write(w["code"])
            if score(task_dir, other) >= 1.0:
                bad.append("not caught: " + w["what"])
    return bad


def main(roots):
    dirs = sorted(os.path.join(r, fam, t) for r in roots for fam in sorted(os.listdir(r)) if os.path.isdir(os.path.join(r, fam))
                  for t in sorted(os.listdir(os.path.join(r, fam))))
    failed = 0
    for d in dirs:
        bad = check(d)
        failed += bool(bad)
        if bad:
            print("FAIL", d, "; ".join(bad))
    print(len(dirs) - failed, "of", len(dirs), "tasks pass: the reference answer scores 1, constant answers score 0 and every listed wrong version scores below 1")
    return failed


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:] or ["curriculum/eval", "curriculum/training"]) else 0)
