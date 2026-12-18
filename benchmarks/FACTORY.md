# Skill factory for MLM3 challenge 3.13

This is our entry for [MLM3 challenge 3.13](https://github.com/christophys/MLM3_Challenges/tree/main/skill_factory). A language model writes each skill as a workflow, a small graph of instrument roles such as `stage.move` and `acquire.scan` and of tested steps such as `image_shift` and `size_particles`. The factory then exports the workflow as one plain Python file. The files in [`skills/`](../skills/) need only AutoScript, numpy, scipy and scikit-image, and they use no LLM, no network and no `twin.*` call.

## What we hand in

- The skills are in [`skills/`](../skills/), one file per task.
- The factory loop is [`factory.py`](factory.py). Its prompts are the task requests in [`requests_tasks.json`](requests_tasks.json), the rules in [`model_writes_workflows.py`](../workflow_server/authoring/model_writes_workflows.py) and the guide [`write_a_workflow.md`](../workflow_server/authoring/guides/write_a_workflow.md).
- The model is Gemma 4 31B. Four skills come from `gemma4:31b` on our own GPU (Ollama 0.32.11, Q4_K_M, digest `6316f0629137`). `center_c2_aperture` comes from `gemma-4-31b-it` through the Google AI Studio API.
- The log of every development run is in [`logs/factory/`](logs/factory/). Each run has a summary table and one page per task that lists every attempt and why it failed.

## How the factory works

The model receives the request for a task and searches the roles and steps. Every workflow that already exists is hidden from it. It saves a draft, and a checker refuses a graph that cannot run and says what is wrong. The model then runs its draft on the twin, which the organisers' `prepare` has put in the start of a development seed.

The organisers' scorer runs the exported file on seeds 1 to 5. The result of each seed goes back to the model with its best draft so far, and it can write at most 8 drafts. When all five seeds pass, the file is frozen and scored once on seeds 101 to 105. Nobody edits a draft.

```bash
uv run python benchmarks/factory.py ../MLM3_Challenges --tasks raster_count --db outputs/factory.db --from-scratch --only-roles-and-steps
```

## Results

| Task | Drafts | LLM calls | Tokens in / out | Twin time | Holdout | Seeds 100-104 | Seeds 200-209 | Mean time |
|---|---|---|---|---|---|---|---|---|
| tem_autofocus | 1 | 7 | 56k / 5k | 122 s | 5 of 5 | 5 of 5 | 10 of 10 | 10.1 s |
| eucentric_height | 1 | 7 | 63k / 6k | 153 s | 5 of 5 | 5 of 5 | 10 of 10 | 13.9 s |
| center_c2_aperture | 5 | 31 | 294k / 33k | 289 s | 5 of 5 | 5 of 5 | 10 of 10 | 21.8 s |
| find_particles | 1 | 6 | 42k / 3k | 183 s | 5 of 5 | 5 of 5 | 10 of 10 | 17.8 s |
| raster_count | 1 | 7 | 55k / 5k | 181 s | 5 of 5 | 5 of 5 | 10 of 10 | 17.3 s |

The score is 0.949 on seeds 100 to 104 and 0.950 on seeds 200 to 209, with the scorer of MLM3_Challenges `e87da64` on EDMORE `4d8f5d6`. The factory saw none of these seeds.

In an environment with only AutoScript, numpy, scipy and scikit-image, and with every connection but the twin's refused, the files passed 25 of 25 runs on seeds 100 to 104 (score 0.951).

On other specimens ([`other_specimens.py`](other_specimens.py)) the three alignment skills passed 18 of 18 runs. The two particle skills passed 5 of 6 on `FeOx_core_shell` and 1 of 6 on `MgO_small_cubes`, so they do not yet work on faint cubes.

## What was hard

The model needs the measurement method. Each request gives it as numbered steps, and the model does the wiring and the debugging. Given only the goal, Gemma passed `tem_autofocus` and none of the other four, and gpt-4.1-mini passed none of 124 trials from an empty library.

`center_c2_aperture` is the hardest task. Two campaigns with the local model each froze a file that passed the five development seeds and then missed one holdout seed, with a misalignment of 0.012 against the limit of 0.01. The holdout stopped both, and we kept the earlier file, which passes 12 of 12 on seeds 101 to 112.

Most failed drafts were refused by the checker, or lost to a tool call that was not valid JSON. The hosted model also timed out often enough to cost four whole drafts, while a draft on our own GPU takes one to two minutes.

## What the numbers show

With the method in the request, a mid-sized open model writes a working skill in one draft for four of the five tasks, with about 7 LLM calls and 2 to 3 minutes of twin time. Five development seeds are too few to trust a skill, and the holdout seeds caught what they missed. The skills hold on unseen seeds, and the particle skills hold only on specimens with contrast like the ones they were developed on. The earlier trials are in [`RESULTS.md`](RESULTS.md).
