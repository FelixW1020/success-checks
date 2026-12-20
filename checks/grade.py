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
import textwrap

BANNED = {"open", "exec", "eval", "compile", "input", "globals", "locals", "vars", "getattr", "setattr", "delattr",
          "breakpoint", "exit", "quit", "help", "memoryview", "type", "object", "super", "classmethod", "staticmethod", "mro"}
# Attributes of generators, coroutines, frames, tracebacks and code objects. A running generator's frame leads back to
# the grader's own frame, and from there to the real builtins and the labels on disk, so none of these may be touched.
INTROSPECTION = ("gi_", "cr_", "ag_", "f_", "tb_", "co_")
MARK = re.compile(r"`{3,}")                                                # a code fence: three or more backticks
TAG = re.compile(r"[ \t]*([A-Za-z0-9_+-]*)[ \t]*(?:\r?\n|\Z)")              # the rest of an opening mark's line
INFO = re.compile(r"[ \t]*(python3?|py3?)\b[^\n`]*(?:\r?\n|\Z)", re.I)       # the same, with more after the language
STRAY = re.compile(r"^[ \t]*</?think>[ \t]*\r?$\n?", re.M)                   # the model's own thinking marks

# Runs in its own Python process: the code under test sees only `math` and a short list of builtins.
RUNNER = r'''
import builtins, json, math, sys
try:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))  # 2 GiB; some systems (macOS) do not enforce this one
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


def _parts(reply):
    """A reply's fenced blocks, in order, the stretches of text outside them, and whether the last block was left open.
    A mark opens a block when the rest of its line is empty or a language tag, or when the mark starts a line (code
    written straight after the mark, as in "```import math", is kept as the block's first line). Inside a block the
    next mark closes it, and a mark that carries a language tag also opens a new block there: a reply can lose a
    closing mark, or begin after its opening one, and its last block must still be found. A block still open at the
    end runs to the end."""
    blocks, outside, cut, inside = [], [], 0, False
    for m in MARK.finditer(reply):
        starts_line = not reply[reply.rfind("\n", 0, m.start()) + 1:m.start()].strip()
        tag = TAG.match(reply, m.end()) or (INFO.match(reply, m.end()) if starts_line else None)
        if inside:
            blocks.append(reply[cut:m.start()])
            inside, cut = False, m.end()
            if not (tag and tag.group(1)):
                continue  # an ordinary closing mark
        elif tag is None and not starts_line:
            continue  # backticks in running text: not a fence
        else:
            outside.append(reply[cut:m.start()])
        inside, cut = True, tag.end() if tag else m.end()
    (blocks if inside else outside).append(reply[cut:])
    return blocks, outside, inside


def extract_code(reply):
    """The code a reply asks us to run. In order: its last closed fenced block that defines `success`; a block left
    open at the end, if that defines it; the text outside the blocks, if that defines it (a reply with no fence, or one
    whose opening mark is missing); its last block. Returns None when there is nothing to run."""
    blocks, outside, open_end = _parts(reply or "")
    clean = lambda text: textwrap.dedent(STRAY.sub("", text))  # a block inside a list is indented
    tail = clean(blocks.pop()) if open_end else ""
    blocks = [clean(b) for b in blocks if b.strip()]
    for body in reversed(blocks):
        if "def success" in body:
            return body
    rest = STRAY.sub("", "\n".join(outside))
    for body in (tail, rest):
        if "def success" in body:
            return body
    return blocks[-1] if blocks else (tail if tail.strip() else None)


def _names(node):
    """Every name a node reads or binds, and every attribute it looks up."""
    one = [getattr(node, f, None) for f in ("id", "attr", "name", "asname", "arg", "rest")]
    many = [x for f in ("names", "kwd_attrs") for x in getattr(node, f, None) or []]
    return [x for x in one + many if isinstance(x, str)]


def unsafe(code):
    """Why this code will not be run, or None when it may be. The limits match the instruction: only `math`.
    No name of any kind may start with two underscores, whether it is read, bound (a function, a parameter, an
    `except ... as` name, an import) or looked up as an attribute. The names in BANNED, and the attributes that lead
    from a running generator back to the grader's own frame, may not be looked up as attributes. A plain variable may
    be called `object` or `type`: the builtins of those names are not there to be reached (see RUNNER)."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return "syntax error"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name != "math" for a in node.names):
            return "imports something other than math"
        if isinstance(node, ast.ImportFrom) and (node.module != "math" or node.level):
            return "imports something other than math"
        if isinstance(node, ast.ImportFrom) and any(a.name.startswith("_") for a in node.names):
            return "imports a private name from math"  # `from math import __loader__` hands over the import machinery
        for name in _names(node):
            if name.startswith("__"):
                return "uses " + name
        # an attribute is looked up by `x.name`, and also by a class pattern in a match statement: `case C(name=y)`
        attrs = [node.attr] if isinstance(node, ast.Attribute) else list(getattr(node, "kwd_attrs", None) or [])
        for name in attrs:
            if name in BANNED or name.startswith(INTROSPECTION):
                return "uses " + name
    return None


def run(code, scenes, timeout=30):
    """success(scene) for every scene: True, False, or None where it raised or never returned. A child process that
    gives nothing back at all is started once more: on a busy machine that can happen to code that is fine."""
    job = json.dumps({"code": code, "scenes": [json.dumps(s) for s in scenes]})
    for _ in range(2):
        try:
            p = subprocess.run([sys.executable, "-I", "-c", RUNNER], input=job, capture_output=True, text=True, timeout=timeout)
            out = json.loads(p.stdout)
        except (subprocess.TimeoutExpired, ValueError):
            continue
        if isinstance(out, list) and len(out) == len(scenes):
            return out
    return [None] * len(scenes)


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
    if unsafe(text) == "syntax error":
        text = extract_code(text)
    print(grade(text, [r["scene"] for r in rows], [r["label"] for r in rows])["score"])
