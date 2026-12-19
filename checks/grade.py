"""Grade a `success(scene)` function against labelled scenes. Standard library only, so the same file runs inside a
Harbor task's tests/ folder and inside the River environment.

  python3 grade.py success.py scenes.json     prints the score, from 0 to 1

Score = (share of done scenes the function accepts) + (share of not-done scenes it rejects) - 1, floored at 0. A correct
function scores 1. A function that always answers True, always answers False or guesses scores about 0. A scene where
the function raises, or never returns, counts as wrong."""
import ast
import json
import re
import subprocess
import sys

BANNED = {"open", "exec", "eval", "compile", "input", "globals", "locals", "vars", "getattr", "setattr", "delattr",
          "breakpoint", "exit", "quit", "help", "memoryview", "type", "object", "super", "classmethod", "staticmethod"}
FENCE = re.compile(r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\r?\n(.*?)```", re.S)

# Runs in its own Python process: the code under test sees only `math` and a short list of builtins.
RUNNER = r'''
import builtins, json, math, sys
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
except Exception:
    pass
job = json.load(sys.stdin)
def _imp(name, *a, **k):
    if name != "math":
        raise ImportError("only math may be imported")
    return math
names = ["abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "frozenset", "int",
         "isinstance", "iter", "len", "list", "map", "max", "min", "next", "pow", "range", "reversed", "round", "set",
         "slice", "sorted", "str", "sum", "tuple", "zip", "Exception", "ArithmeticError", "AttributeError",
         "IndexError", "KeyError", "StopIteration", "TypeError", "ValueError", "ZeroDivisionError"]
safe = {n: getattr(builtins, n) for n in names}
safe["__import__"] = _imp
safe["print"] = lambda *a, **k: None
glb = {"__builtins__": safe, "math": math, "__name__": "check"}
try:
    exec(job["code"], glb)
    fn = glb.get("success")
except BaseException:
    fn = None
out = []
for raw in job["scenes"]:
    if not callable(fn):
        out.append(None)
        continue
    try:
        out.append(bool(fn(json.loads(raw))))
    except BaseException:
        out.append(None)
sys.stdout.write(json.dumps(out))
'''


def extract_code(reply):
    """The code a reply asks us to run: its last fenced block that defines `success` (else its last fenced block). A
    reply with no fence counts as code if it defines `success`. Returns None when there is nothing to run."""
    blocks = [body for _, body in FENCE.findall(reply or "")]
    for body in reversed(blocks):
        if "def success" in body:
            return body
    if blocks:
        return blocks[-1]
    return reply if reply and "def success" in reply else None


def unsafe(code):
    """Why this code will not be run, or None when it may be. The limits match the instruction: only `math`."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return "syntax error"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name != "math" for a in node.names):
            return "imports something other than math"
        if isinstance(node, ast.ImportFrom) and node.module != "math":
            return "imports something other than math"
        name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
        if name and (name.startswith("__") or name in BANNED):
            return "uses " + name
    return None


def run(code, scenes, timeout=30):
    """success(scene) for every scene: True, False, or None where it raised or never returned."""
    job = json.dumps({"code": code, "scenes": [json.dumps(s) for s in scenes]})
    try:
        p = subprocess.run([sys.executable, "-I", "-c", RUNNER], input=job, capture_output=True, text=True, timeout=timeout)
        out = json.loads(p.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        return [None] * len(scenes)
    return out if isinstance(out, list) and len(out) == len(scenes) else [None] * len(scenes)


def grade(code, scenes, labels, timeout=30):
    """Grade code (a string, or None when the reply held none). Returns the score and what it is made of."""
    n_pos, n_neg = sum(1 for l in labels if l), sum(1 for l in labels if not l)
    why = "no code" if code is None else unsafe(code)
    if why:
        return {"score": 0.0, "accepts_done": 0.0, "rejects_not_done": 0.0, "right": 0, "errors": 0, "of": len(labels), "why": why}
    got = run(code, scenes, timeout)
    tp = sum(1 for g, l in zip(got, labels) if l and g is True)
    tn = sum(1 for g, l in zip(got, labels) if not l and g is False)
    tpr, tnr = tp / max(1, n_pos), tn / max(1, n_neg)
    errors = sum(1 for g in got if g is None)
    return {"score": round(max(0.0, tpr + tnr - 1.0), 4), "accepts_done": round(tpr, 4), "rejects_not_done": round(tnr, 4),
            "right": tp + tn, "errors": errors, "of": len(labels), "why": "ran" if errors < len(labels) else "never ran"}


def grade_reply(reply, scenes, labels, timeout=30):
    return grade(extract_code(reply), scenes, labels, timeout)


if __name__ == "__main__":
    text = open(sys.argv[1]).read()
    rows = json.load(open(sys.argv[2]))
    if unsafe(text) == "syntax error" and FENCE.search(text):
        text = extract_code(text)
    print(grade(text, [r["scene"] for r in rows], [r["label"] for r in rows])["score"])
