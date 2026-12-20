"""Score one eval run, or compare two, with 95% intervals.
  python3 score.py runs/base.json.gz                      one run
  python3 score.py runs/base.json.gz runs/final.json.gz   the gain of the second over the first, on the tasks both played

A task's score is the mean score of its tries. A family's score is the mean of its tasks. The headline is the mean of
the family scores, so every family counts equally. Intervals come from a bootstrap over tasks, resampled within each
family, 10,000 resamples; for a gain both runs are resampled on the same tasks (a paired bootstrap). `perfect` is the
share of tries that scored exactly 1."""
import gzip
import json
import random
import sys

RESAMPLES = 10_000


def load(path):
    """family -> task id -> (mean score, share of perfect tries)."""
    out = {}
    for r in json.load(gzip.open(path, "rt"))["tries_played"]:
        out.setdefault(r["family"], {}).setdefault(r["id"], []).append(r["reward"] or 0.0)
    return {f: {t: (sum(v) / len(v), sum(s == 1.0 for s in v) / len(v)) for t, v in tasks.items()} for f, tasks in out.items()}


def headline(run, picks=None, k=0):
    fams = sorted(run)
    return sum(sum(run[f][t][k] for t in (picks[f] if picks else run[f])) / len(picks[f] if picks else run[f]) for f in fams) / len(fams)


def interval(values):
    values = sorted(values)
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


def report(a, b=None, seed=7):
    rng = random.Random(seed)
    shared = {f: sorted(set(a[f]) & set(b[f])) if b else sorted(a[f]) for f in a if not b or f in b}
    a = {f: {t: a[f][t] for t in ts} for f, ts in shared.items()}
    b = {f: {t: b[f][t] for t in ts} for f, ts in shared.items()} if b else None
    boots = {"a": [], "b": [], "gain": []}
    for _ in range(RESAMPLES):
        picks = {f: [ts[int(rng.random() * len(ts))] for _ in ts] for f, ts in shared.items()}
        x = headline(a, picks)
        boots["a"].append(x)
        if b:
            y = headline(b, picks)
            boots["b"].append(y)
            boots["gain"].append(y - x)
    pct = lambda v: round(100 * v, 1)
    line = lambda run, key: {"score": pct(headline(run)), "ci95": [pct(v) for v in interval(boots[key])], "perfect": pct(headline(run, k=1)),
                             "tasks": sum(len(v) for v in run.values()),
                             "by_family": {f: pct(sum(s for s, _ in run[f].values()) / len(run[f])) for f in sorted(run)}}
    out = {"first": line(a, "a")}
    if b:
        out["second"] = line(b, "b")
        out["gain_points"] = {"gain": pct(headline(b) - headline(a)), "ci95": [pct(v) for v in interval(boots["gain"])]}
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: python3 score.py runs/first.json.gz [runs/second.json.gz]")
    runs = [load(p) for p in sys.argv[1:3]]
    print(json.dumps(report(*runs), indent=1))
