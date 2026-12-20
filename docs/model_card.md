---
license: mit
library_name: peft
base_model: Qwen/Qwen3.6-35B-A3B-FP8
tags:
  - lora
  - reinforcement-learning
  - grpo
  - robotics
  - code-generation
---

# Success checks for robot tasks: a LoRA adapter for Qwen3.6-35B-A3B

This adapter makes Qwen3.6-35B-A3B better at one job: writing the success check for a simulated robot manipulation task. The model is shown how the scene's state is laid out, the objects in the scene, and a rule in plain English. It replies with one Python function, `success(scene)`, that returns True when the task is done.

It was trained with reinforcement learning (GRPO), 10 steps, with the model's built-in thinking turned on.

## Results

Scored on a test split of tasks the model never trained on, 4 tries per task at temperature 1. A try's score is (share of done scenes accepted) + (share of not-done scenes rejected) − 1, floored at 0, over 24 hidden labelled scenes. Intervals are 95%, by paired bootstrap over tasks.

| Test list | Reply budget | Base model | With this adapter | Gain in points |
|---|---|---|---|---|
| Main (204 tasks) | 8,192 tokens | 63.2% | 92.0% | +28.8 (25.1 to 32.4) |
| Reworded (96) | 8,192 tokens | 68.3% | 89.7% | +21.4 (16.7 to 26.3) |
| Novel kinds of condition (96) | 8,192 tokens | 70.2% | 91.8% | +21.6 (16.7 to 26.6) |
| Main (204 tasks) | 16,384 tokens | 89.0% | 95.1% | +6.1 (3.6 to 8.7) |
| Reworded (96) | 16,384 tokens | 88.5% | 92.1% | +3.7 (0.2 to 7.3) |
| Novel kinds of condition (96) | 16,384 tokens | 89.4% | 94.4% | +5.0 (1.4 to 8.4) |

At 8,192 tokens the base model is shown at its better setting for that budget, thinking off. At 16,384 tokens both models have thinking on.

How to read this: most of the gain at 8,192 tokens is the model learning to finish inside the budget. The untrained model does well when it has twice the tokens to think. The gain at 16,384 tokens is the part that is better checks. With the adapter the model uses about 3,700 tokens a reply against about 7,000 without it.

## Code and tasks

- Code, task generator, grader and training scripts: https://github.com/FelixW1020/success-checks
- The 852 tasks in Harbor format, as one zip: https://github.com/FelixW1020/success-checks/releases/download/v1.1/tasks.zip

## How to use it

- Turn the model's thinking on. The adapter was trained that way.
- Allow at least 8,192 tokens for the reply, thinking included. 16,384 removes cut-off replies.
- Use the prompt format the adapter was trained on. The [project repository](https://github.com/FelixW1020/success-checks) builds it (`checks/gen.py`) and holds a full example prompt (`docs/deep_dive/prompt.txt`).

The files here are a standard PEFT LoRA adapter (`adapter_config.json` and `adapter_model.safetensors`), exported from the training service with its own converter. All scores above were measured on the training service. A check of the file headers shows that each of the 30,970 adapted layers names a weight in the base model with a matching shape, at rank 32. I have not yet loaded this export with Transformers and PEFT myself, so treat local loading as untested. The converter's documentation warns that attaching these adapters to the FP8 base model with some Transformers and PEFT versions casts the adapter to FP8 and changes its values, and that loading the base model dequantized first avoided this in their test.

## Training

| | |
|---|---|
| Base model | Qwen/Qwen3.6-35B-A3B-FP8 |
| Method | GRPO, group-centred advantages, CISPO loss normalised per token |
| Adapter | LoRA, rank 32, alpha 64, no dropout, seed 30, on 30,970 linear modules: 2.55 billion parameters stored as BF16 (5.1 GB) |
| Optimizer | Adam, learning rate 4e-5, gradient clip 1.0 |
| Steps | 10, each 16 task groups of 8 tries at temperature 1 |
| Reward | 0.5 × score + 0.5 if the score is exactly 1 |
| Reply limit in training | 8,192 tokens, thinking on |
| Tasks | Generated from seeds: six families (place, contain, orient, joint, count, compound) at two levels |
| Cost | About $14 of training |

Groups whose 8 tries all scored the same were dropped and replaced, so every step trained on tasks the model sometimes solved and sometimes did not.

## Limits

- Every task uses one layout of the scene state: the same keys, quaternions, metres and radians. The adapter has not been tested on another simulator's state format.
- Every rule is precise, templated English. Rules written loosely by a person are untested.
- The adapter comes from a single training run. A second 10-step segment of the same recipe broke the model's reply format, so more steps of this recipe are not better.
- At the 16,384-token budget the gain on reworded tasks only just clears zero (0.2 to 7.3).

## Files

| File | Size | SHA-256 |
|---|---|---|
| `adapter_model.safetensors` | 5,115 MB | `3bb3fa5018a49ce1dd12f75e0a3e7f73e60c759a38b668e79636121267cb0f75` |
| `adapter_config.json` | 1.9 MB | `2421e1bd7608ed1abbfa48e3bff8850aeb9b3ebdd802e096febafab7806194f2` |

## License

MIT.
