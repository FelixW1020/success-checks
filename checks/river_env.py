"""River environment: one task, one reply. The model is shown the scene layout and the rule, replies with a
`success(scene)` function, and the reward is that function's score on the task's test scenes (checks/grade.py).
The score itself is always recorded as the metric `score`; a row may ask for a shaped reward for training (`shape`)."""
import asyncio

from river_client import rl
from river_client.renderers import get_text_content

from . import gen, grade

MODEL = "Qwen/Qwen3.6-35B-A3B-FP8"


class CheckEnv(rl.Env):
    recovery = "drop"

    def __init__(self):
        self.task = None

    async def reset(self, row):
        self.task = gen.make_task(row["family"], row["seed"], row.get("split", "train"), row.get("level", "basic"))
        return [{"role": "system", "content": gen.SYSTEM}, {"role": "user", "content": self.task["prompt"]}]

    async def on_turn(self, traj):
        return None  # the first reply ends the task

    def _note(self, traj, row):
        traj.metrics["family_" + row["family"]] = 1.0
        traj.metrics["conditions"] = float(self.task["conditions"])
        traj.metrics["hard"] = float(self.task["level"] == "hard")
        if "index" in row:
            traj.metrics["row_index"] = float(row["index"])

    async def on_truncated(self, traj, row, cause):
        self._note(traj, row)
        traj.metrics["why_truncated"] = 1.0
        return 0.0

    async def reward(self, traj, row):
        self._note(traj, row)
        reply = get_text_content(traj.messages[-1])
        scenes = [r["scene"] for r in self.task["scenes"]]
        labels = [r["label"] for r in self.task["scenes"]]
        cut = traj.last_stop_reason == "length"
        res = grade.grade(None, scenes, labels) if cut else await asyncio.to_thread(grade.grade_reply, reply, scenes, labels)
        traj.metrics["score"] = res["score"]
        traj.metrics["cut_off"] = float(cut)
        traj.metrics["perfect"] = float(res["score"] == 1.0)
        traj.metrics["ran"] = float(res["why"] == "ran")
        traj.metrics["accepts_done"] = res["accepts_done"]
        traj.metrics["rejects_not_done"] = res["rejects_not_done"]
        if row.get("shape") == "exact":  # a training option: half the reward is held back for a check that gets every scene right
            return 0.5 * res["score"] + 0.5 * float(res["score"] == 1.0)
        return res["score"]
