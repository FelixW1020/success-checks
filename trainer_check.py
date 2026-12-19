"""Is River's trainer accepting work for our model? One 6-token example, no sampling, no GRPO code.

  python3 trainer_check.py              # try once
  python3 trainer_check.py --wait 900   # keep trying every 30 s for up to 15 minutes

Prints what River reports about worker capacity and what it answers to the example. Exit code 0 means the trainer took
the example, so train.py can run. An accepted example costs well under a hundredth of a cent."""
import argparse
import os
import sys
import time
from contextlib import closing

from checks import env

env.load()

from checks.river_env import MODEL  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=float, default=0, help="seconds to keep trying")
    ap.add_argument("--every", type=float, default=30)
    ap.add_argument("--create-wait", type=float, default=240, help="seconds to wait for River to create the model")
    a = ap.parse_args()

    import river_client as river
    from river_client.renderers import get_renderer

    tok = get_renderer(MODEL, thinking=False).tokenizer
    datum = {"input_ids": [1000, 2000, 3000, 4000, 5000, 6000], "attention_mask": [1] * 6,
             "weights": [0.0, 0.0, 0.5, 0.5, 0.0, 0.0]}
    start, last = time.time(), None
    stamp = lambda: time.strftime("%H:%M:%S")
    with closing(river.Client(api_key=os.environ["RIVER_API_KEY"])) as client:
        while True:
            capacity = []
            try:  # a fresh session each time: River may refuse to create the model at all
                with client.session(experiment="success-checks-trainer-check", role="train", capacity_hints=True) as session:
                    model = session.create_model(base_model=MODEL, tokenizer=tok, lora=river.LoraConfig(rank=32, seed=30),
                                                 timeout=a.create_wait)
                    capacity = [(s.workload, s.state) for s in session.capacity_status]
                    r = model.forward_backward([datum], loss_fn="cross_entropy", timeout=120)
                    print(f"{stamp()} ACCEPTED. capacity={capacity} loss={r.metrics.get('loss_mean')}", flush=True)
                    return 0
            except river.RiverError as e:
                said = f"{type(e).__name__}: {str(e)[:400]}"
                same = said == last or (isinstance(e, river.RiverTimeoutError) and (last or "").startswith("RiverTimeoutError"))
                print(f"{stamp()} refused{', same answer' if same else ''}. capacity={capacity}" + ("" if same else f" {said}"), flush=True)
                last = said
            if time.time() - start + a.every > a.wait:
                return 1
            time.sleep(a.every)


if __name__ == "__main__":
    sys.exit(main())
