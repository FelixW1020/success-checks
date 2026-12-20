"""GRPO training on River: the model writes success checks and is rewarded with each check's score on hidden scenes.
Adapted from the fellowship's Connect 4+ reference (MIT); the settings are the reference's unless a flag says otherwise.

Every step trains on --groups groups of --group-size tries. A group is one task played that many times. A group is
trained on only if its tries do not all score the same; otherwise the next row of the list takes its place. The list is
data/train.json, which interleaves the six families, so any stretch of it is an even mix.

  python3 train.py --name run1 --plan                 # print what would be trained on; no River calls
  RIVER_API_KEY=... python3 train.py --name run1 --steps 10
  RIVER_API_KEY=... python3 train.py --name run1b --steps 10 --first-row 400 --init-from river://...   # carry on

A checkpoint is saved every --save-every steps to runs/<name>/checkpoints.jsonl; score it with evaluate.py."""
import argparse
import asyncio
import json
import os
import sys
from contextlib import closing

from checks import env

env.load()  # before the ledger reads its settings

from checks import ledger  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


class ScoreSpread:
    """Keep a group only if its tries differ in score: identical scores carry nothing to learn from."""

    def __call__(self, group):
        return len({round((tr.metrics or {}).get("score", 0.0), 4) for tr in group.trajectories}) > 1

    def contract(self):
        return "score-spread-v1"


LOST = ("The steps are trained and on the ledger, but this run has no inference checkpoint for step %d. River keeps the "
        "trainer's own copy of each step's adapter for about 24 hours, and its training checkpoints for longer: look "
        "under Checkpoints in River Console.")


async def save_weights(model, name, tries=3, pause=20.0):
    """Save an inference checkpoint, trying again when River fails. It matters most after the last step: running this
    script again cannot repeat that save, because the trainer has no steps left to yield."""
    for attempt in range(1, tries + 1):
        try:
            return model.save_weights(name, mode="inference")
        except Exception as e:  # River's client raises its own error types
            print(f"saving {name} failed (try {attempt} of {tries}): {e!r}", file=sys.stderr, flush=True)
            if attempt == tries:
                raise
            await asyncio.sleep(pause)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--rows", default=os.path.join(HERE, "data", "train.json"))
    ap.add_argument("--first-row", type=int, default=0, help="start this far into the list (a later command of one run)")
    ap.add_argument("--families", default="", help="comma list of families to train on (default all)")
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--groups", type=int, default=16, help="groups per step")
    ap.add_argument("--group-size", type=int, default=8, help="tries per group")
    ap.add_argument("--lr", type=float, default=4e-5)
    ap.add_argument("--rank", type=int, default=32, help="LoRA rank")
    ap.add_argument("--think", type=int, default=4096, help="reply limit in tokens; a cut-off reply scores 0")
    ap.add_argument("--save-every", type=int, default=5)
    ap.add_argument("--stop-at", type=float, default=ledger.STOP_AT,
                    help="ledger total (USD) at which training stops; never above SC_STOP_AT")
    ap.add_argument("--seed", type=int, default=30)
    ap.add_argument("--plan", action="store_true", help="print the planned rows and exit")
    ap.add_argument("--init-from", default=None, help="river:// inference checkpoint loaded into the LoRA before step 1")
    ap.add_argument("--reward", default="score", choices=["score", "exact"],
                    help="score: the check's score. exact: half the score, plus half only if the check gets every scene right")
    ap.add_argument("--thinking", type=int, default=0,
                    help="1: the model's built-in thinking is on; thinking tokens count toward the reply limit")
    a = ap.parse_args()

    run_dir = os.path.join(HERE, "runs", a.name)
    rows_file = os.path.join(run_dir, "rows.json")
    if os.path.exists(rows_file):  # resume: River's trainer requires the same rows
        tasks = json.load(open(rows_file))
    else:
        tasks = json.load(open(a.rows))[a.first_row:]
        if a.families:
            tasks = [t for t in tasks if t["family"] in set(a.families.split(","))]
    need = a.steps * a.groups
    mix = {}
    for t in tasks[:need]:
        mix[t["family"]] = mix.get(t["family"], 0) + 1
    print(f"{len(tasks)} rows on the list; {a.steps} steps of {a.groups} groups need {need} kept groups "
          f"(up to {4 * need} rows if many groups are dropped). First {need} rows by family: {mix}")
    if a.plan:
        return
    key = env.river_key()
    os.makedirs(run_dir, exist_ok=True)
    json.dump(tasks, open(rows_file, "w"))
    rows = [dict(t, index=i, **({} if a.reward == "score" else {"shape": a.reward})) for i, t in enumerate(tasks)]
    ledger.check()

    import river_client as river
    from river_client import rl
    from river_client.renderers import get_renderer

    from checks.river_env import MODEL, CheckEnv

    renderer = get_renderer(MODEL, thinking=bool(a.thinking))
    tok = renderer.tokenizer
    budget = rl.Budget(max_turns=2, max_turn_tokens=a.think, max_generated_tokens=a.think + 256, max_context_tokens=32_768,
                       segment_tokens=a.think)
    log = open(os.path.join(run_dir, "steps.jsonl"), "a")
    ck = open(os.path.join(run_dir, "checkpoints.jsonl"), "a")

    async def go(session):
        model = session.create_model(base_model=MODEL, tokenizer=tok, lora=river.LoraConfig(rank=a.rank, seed=a.seed))
        if a.init_from and not os.path.exists(os.path.join(run_dir, "state")):
            model.load_weights(a.init_from, load_optimizer=False)  # the optimizer's running averages start fresh
        engine = rl.RolloutEngine(model, env=CheckEnv, renderer=renderer, budget=budget,
                                  schedule=rl.Schedule(concurrency=160), temperature=1.0, seed=a.seed)
        trainer = rl.AsyncTrainer(
            engine=engine, optimizer=rl.Adam(lr=a.lr, grad_clip_norm=1.0), advantage=rl.GroupCentered(),
            completion=rl.GroupCompletion(mode="wait"), loss=rl.CISPO(normalize="token"),
            groups_per_step=a.groups, group_size=a.group_size,
            admission=rl.Admission(max_staleness=0, dynamic_sampling=rl.DynamicSampling(
                max_attempted_group_ratio=4.0, min_groups_per_step=a.groups // 2, keep=ScoreSpread())),
            checkpoint=rl.Checkpointing(run_dir=os.path.join(run_dir, "state"), weights_every=a.save_every),
            run_config={"task": "success-checks", "think": a.think, "first_row": a.first_row, "families": a.families, "lr": a.lr,
                        **({} if a.reward == "score" else {"reward": a.reward}), **({"thinking": 1} if a.thinking else {})})
        last_seen, counted = None, 0.0
        try:
            async for step in trainer.run(rows, steps=a.steps):
                last_seen = step.n
                counted += await record(step, model)
                if ledger.total() > min(a.stop_at, ledger.STOP_AT):
                    print("ledger stop line reached", flush=True)
                    break
        finally:  # attempts River sampled for a step that never finished still cost money: put them on the ledger
            m = engine.sampling_metrics()
            p, c, g = m.get("prompt_tokens", 0), m.get("cached_prompt_tokens", 0), m.get("generated_tokens", 0)
            extra = ledger.usd(prompt=p - c, cached=c, completion=g) - counted
            if extra > 0.005:
                ledger.add(f"train {a.name}: sampling outside finished steps", extra, tokens={"prompt": p, "cached": c, "generated": g})
        done = [json.loads(x) for x in open(os.path.join(run_dir, "checkpoints.jsonl")) if x.strip()]
        if last_seen is not None and (not done or done[-1]["step"] != last_seen):  # the rows ran out before --steps
            await keep(last_seen, model)
        logged = [json.loads(x) for x in open(os.path.join(run_dir, "steps.jsonl")) if x.strip()]
        if last_seen is None and logged and (not done or done[-1]["step"] < logged[-1]["step"]) \
                and (logged[-1]["step"] % a.save_every == 0 or logged[-1]["step"] == a.steps):
            raise SystemExit(LOST % logged[-1]["step"])  # an earlier run trained this step and then failed to save it

    async def keep(n, model):
        """Save step n's weights and note where they are."""
        try:
            ckpt = await save_weights(model, f"{a.name}-step{n}")
        except Exception:
            raise SystemExit(LOST % n)
        ck.write(json.dumps({"step": n, "path": ckpt.path}) + "\n")
        ck.flush()

    async def record(step, model):
        """Log one finished step and save its weights when due. Returns the step's sampling cost."""
        m = step.metrics
        p, c, g = m.get("sampling/prompt_tokens", 0), m.get("sampling/cached_prompt_tokens", 0), m.get("sampling/generated_tokens", 0)
        trained = sum(tr.context_tokens for tr in step.trajectories)
        cost = ledger.usd(prompt=p - c, cached=c, completion=g, train=trained)
        total = ledger.add(f"train {a.name} step {step.n}", cost, tokens={"prompt": p, "cached": c, "generated": g, "trained": trained})
        trs = [tr for tr in step.trajectories if tr.metrics and "row_index" in tr.metrics]
        per = {}
        for tr in trs:  # the log reports the check's own score, whatever reward the trainer was given
            per.setdefault(tasks[int(tr.metrics["row_index"])]["family"], []).append(tr.metrics.get("score", 0.0))
        share = lambda key: round(sum(tr.metrics.get(key, 0.0) for tr in trs) / max(1, len(trs)), 3)
        rec = {"step": step.n, "tries": len(trs), "score": share("score"),
               "perfect": share("perfect"), "cut_off": share("cut_off"), "ran": share("ran"),
               "tokens_per_reply": round(sum(tr.generated_tokens for tr in trs) / max(1, len(trs))),
               "max_row": max((int(tr.metrics["row_index"]) for tr in trs), default=-1),
               "family_score": {k: round(sum(v) / len(v), 3) for k, v in sorted(per.items())},
               "usd": round(cost, 3), "ledger": round(total, 2),
               "metrics": {k: v for k, v in m.items() if k.startswith(("reward", "train/", "loss", "sampling/groups"))}}
        print(json.dumps(rec), flush=True)
        log.write(json.dumps(rec) + "\n")
        log.flush()
        if step.n % a.save_every == 0 or step.n == a.steps:
            await keep(step.n, model)
        return ledger.usd(prompt=p - c, cached=c, completion=g)

    with closing(river.Client(api_key=key)) as client, \
            client.session(experiment=f"success-checks-{a.name}", role="train") as session:
        asyncio.run(go(session))


if __name__ == "__main__":
    main()
