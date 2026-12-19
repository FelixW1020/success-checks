"""Spend ledger, adapted from the fellowship's Connect 4+ reference (MIT). River bills per token; this estimates each
call's cost from its token counts at River's `Qwen/Qwen3.6-35B-A3B` prices (per million tokens: prompt 0.33, cached
prompt 0.066, completion 0.82, training 1.00; the reference read them from https://river.ai/pricing on 2026-11-17).
Every River call appends a line to the ledger, and a run stops before the total passes STOP_AT. SC_LEDGER and SC_STOP_AT
override the file and the stop line."""
import json
import os
import time

PRICE = {"prompt": 0.33, "cached": 0.066, "completion": 0.82, "train": 1.00}
LEDGER = os.environ.get("SC_LEDGER") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runs", "ledger.jsonl")
STOP_AT = float(os.environ.get("SC_STOP_AT") or 20.0)


def usd(prompt=0, cached=0, completion=0, train=0):
    """prompt = uncached prompt tokens."""
    return (prompt * PRICE["prompt"] + cached * PRICE["cached"] + completion * PRICE["completion"] + train * PRICE["train"]) / 1e6


def total():
    if not os.path.exists(LEDGER):
        return 0.0
    return sum(json.loads(l)["usd"] for l in open(LEDGER) if l.strip())


def add(what, dollars, **detail):
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER, "a") as f:
        f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "what": what, "usd": round(dollars, 4), **detail}) + "\n")
    return total()


def check(planned=0.0):
    t = total()
    if t + planned > STOP_AT:
        raise SystemExit(f"Ledger: ${t:.2f} spent + ${planned:.2f} planned exceeds the ${STOP_AT} stop line (SC_STOP_AT).")
    return t
