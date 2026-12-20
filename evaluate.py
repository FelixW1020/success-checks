"""Play the eval tasks through River, base model or a checkpoint, and score them. Adapted from the fellowship's
Connect 4+ reference (MIT). Harness: thinking off, one reply per try, --think tokens per reply, --tries tries per task.
Writes runs/<name>.json.gz with every try's full transcript, score and token counts, and adds the estimated cost to the
ledger when it finishes.
  RIVER_API_KEY=... python3 evaluate.py --name probe --per-family 5 --tries 8 --max-usd 2    a first look, about 240 tries
  RIVER_API_KEY=... python3 evaluate.py --name base                                          the 204 eval tasks
  RIVER_API_KEY=... python3 evaluate.py --name final --checkpoint river://...

It prints two numbers per family and overall: the average score, and the share of tasks whose tries did not all score
the same. GRPO learns only from the second kind of task."""
import argparse
import asyncio
import gzip
import json
import os
import time
from contextlib import closing

from checks import env

env.load()  # before the ledger reads its settings

from checks import ledger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--checkpoint", default=None, help="river:// path of an inference checkpoint (default: base model)")
    ap.add_argument("--tasks", default=os.path.join(HERE, "data", "eval.json"))
    ap.add_argument("--families", default="", help="comma list of families to keep (default all)")
    ap.add_argument("--per-family", type=int, default=0, help="keep only the first this many tasks per family (probe)")
    ap.add_argument("--tries", type=int, default=4)
    ap.add_argument("--think", type=int, default=4096, help="token limit per reply")
    ap.add_argument("--thinking", type=int, default=0)
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--max-usd", type=float, default=5.0)
    ap.add_argument("--overwrite", action="store_true", help="replace runs/<name>.json.gz if it exists")
    a = ap.parse_args()
    key = env.river_key()
    out_path = os.path.join(HERE, "runs", f"{a.name}.json.gz")
    if os.path.exists(out_path) and not a.overwrite:  # a saved run is the evidence for a reported number
        raise SystemExit(f"runs/{a.name}.json.gz already holds a saved run. Use another --name, or --overwrite to replace it.")

    import river_client as river
    from river_client import rl
    from river_client.renderers import get_renderer, get_text_content

    from checks.river_env import MODEL, CheckEnv

    tasks = json.load(open(a.tasks))
    if a.families:
        keep = set(a.families.split(","))
        tasks = [t for t in tasks if t["family"] in keep]
    if a.per_family:
        count, pick = {}, []
        for t in tasks:
            count[t["family"]] = count.get(t["family"], 0) + 1
            if count[t["family"]] <= a.per_family:
                pick.append(t)
        tasks = pick
    rows = [dict(t, index=i) for i, t in enumerate(tasks)]
    ledger.check(planned=min(a.max_usd, ledger.usd(prompt=len(rows) * a.tries * 2000, completion=len(rows) * a.tries * a.think)))
    renderer = get_renderer(MODEL, thinking=bool(a.thinking))
    tok = renderer.tokenizer
    budget = rl.Budget(max_turns=2, max_turn_tokens=a.think, max_generated_tokens=a.think + 256, max_context_tokens=32_768,
                       segment_tokens=min(16384, a.think))
    out, spent, counters = [], 0.0, {}
    t0 = time.time()

    async def go(session):
        nonlocal spent, counters
        sampler = SessionSampler(session, MODEL, a.checkpoint, tok)
        engine = rl.RolloutEngine(sampler, env=CheckEnv, renderer=renderer, budget=budget,
                                  schedule=rl.Schedule(concurrency=64), temperature=a.temperature, seed=7)
        async for group in engine.rollout(rows, group_size=a.tries, completion=rl.GroupCompletion(mode="wait")):
            for tr in group:
                i = int(tr.metrics.get("row_index", -1)) if tr.metrics else -1
                gen_tok = tr.generated_tokens
                ctx_total = sum(len(s) for s in tr.spans)
                t = tasks[i] if i >= 0 else None
                out.append({"index": i, "id": t["id"] if t else None, "family": t["family"] if t else None, "level": t.get("level") if t else None,
                            "reward": tr.reward, "truncated": tr.truncated, "generated": gen_tok, "context": ctx_total,
                            "metrics": tr.metrics, "usd": round(ledger.usd(prompt=ctx_total - gen_tok, completion=gen_tok), 5),
                            "transcript": [{"role": m["role"], "content": get_text_content(m) if m["role"] == "assistant" else m["content"],
                                            **({"thinking": thinking_text(m)} if m["role"] == "assistant" and thinking_text(m) else {})}
                                           for m in tr.messages]})
            m = engine.sampling_metrics()
            counters = {k: m.get(k, 0) for k in ("prompt_tokens", "cached_prompt_tokens", "generated_tokens")}
            spent = ledger.usd(prompt=counters["prompt_tokens"] - counters["cached_prompt_tokens"],
                               cached=counters["cached_prompt_tokens"], completion=counters["generated_tokens"])
            print(json.dumps({"done": len(out), "of": len(rows) * a.tries, "usd": round(spent, 3), "secs": round(time.time() - t0)}), flush=True)
            if spent > a.max_usd:
                print("max-usd reached; stopping", flush=True)
                break

    with closing(river.Client(api_key=key)) as client, \
            client.session(experiment=f"success-checks-{a.name}", role="eval") as session:
        try:
            asyncio.run(go(session))
        finally:
            ledger.add(f"evaluate {a.name}", spent, tries=len(out), checkpoint=a.checkpoint, tokens=counters)
            planned = len(rows) * a.tries
            if out:  # a run that played nothing leaves no file, and does not replace one
                os.makedirs(os.path.join(HERE, "runs"), exist_ok=True)
                with gzip.open(out_path, "wt") as f:
                    json.dump({"name": a.name, "checkpoint": a.checkpoint, "think": a.think, "thinking": a.thinking,
                               "temperature": a.temperature, "tries": a.tries, "usd": round(spent, 3), "tokens": counters,
                               "planned": planned, "complete": len(out) == planned, "tries_played": out}, f)
            if len(out) < planned:
                print(f"INCOMPLETE: {len(out)} of {planned} tries were played. Scores from this file cover part of the list.", flush=True)
    print(json.dumps(summarize(out), indent=1))
    print("usd", round(spent, 3), "ledger", round(ledger.total(), 2))


def summarize(tries):
    """Per family, per level and overall: average score, share of perfect tries, share of tasks whose tries disagree."""
    by = {}
    for r in tries:
        by.setdefault(r["family"], {}).setdefault(r["index"], []).append(r["reward"] or 0.0)
        by.setdefault("level: %s" % r.get("level"), {}).setdefault(r["index"], []).append(r["reward"] or 0.0)
    rep = {}
    for fam, groups in sorted(by.items()):
        scores = [s for g in groups.values() for s in g]
        rep[fam] = {"tasks": len(groups), "average_score": round(sum(scores) / len(scores), 3),
                    "perfect_tries": round(sum(s == 1.0 for s in scores) / len(scores), 3),
                    "tasks_with_mixed_tries": round(sum(len(set(g)) > 1 for g in groups.values()) / len(groups), 3)}
    if rep:
        fams = [v for k, v in rep.items() if not k.startswith("level: ")]
        rep["all families (mean of the family rows)"] = {k: round(sum(v[k] for v in fams) / len(fams), 3)
                                                        for k in ("average_score", "perfect_tries", "tasks_with_mixed_tries")}
    return rep


def thinking_text(message):
    """The model's built-in thinking in a reply, when it was on: kept beside the reply so a trace shows every step."""
    content = message["content"]
    return "" if isinstance(content, str) else "".join(p.get("thinking", "") for p in content if p.get("type") == "thinking")


class SessionSampler:
    """Like rl.CheckpointSampler, but `checkpoint` may be None (the untrained base model) or a river:// path."""

    def __init__(self, session, base_model, checkpoint, tokenizer):
        self.session, self.base_model, self.checkpoint, self.tokenizer = session, base_model, checkpoint, tokenizer
        self.step = 0

    def get_server_capabilities(self):
        read = getattr(self.session, "get_server_capabilities", None)
        return read(model_name=self.base_model) if read is not None else None

    def _kw(self):
        return dict(base_model=self.base_model, checkpoint=self.checkpoint, tokenizer=self.tokenizer)

    def sample(self, **kw):
        return self.session.sample(**self._kw(), **kw)

    def submit_sample(self, **kw):
        return self.session.submit_sample(**self._kw(), **kw)

    @property
    def submit_sampling_batch(self):
        from functools import partial
        return partial(self.session.submit_sampling_batch, **self._kw())


if __name__ == "__main__":
    main()
