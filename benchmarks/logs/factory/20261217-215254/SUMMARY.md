# Factory development log: summary

Run `20261217-215254`, started 2026-12-17T21:52:54-0500, model `gemma4:31b` (Ollama, local, http://127.0.0.1:11434).
Development seeds 1-5, holdout seeds 101-105, at most 8 candidates per task.

| Task | Status | Iterations | LLM calls | Tokens read | Tokens written | Twin time (s) | Model time (s) | Final success rate |
|---|---|---|---|---|---|---|---|---|
| center_c2_aperture | holdout_failed | 2 | 29 | 534,315 | 23,049 | 222.5 | 500.8 | 4/5 holdout |
| eucentric_height | holdout_passed | 1 | 7 | 62,770 | 6,282 | 153.2 | 131.2 | 5/5 holdout |
| find_particles | holdout_passed | 1 | 6 | 42,244 | 2,785 | 183 | 73.8 | 5/5 holdout |
| raster_count | holdout_passed | 1 | 7 | 54,643 | 4,847 | 180.9 | 110.1 | 5/5 holdout |
| tem_autofocus | holdout_passed | 1 | 7 | 56,133 | 5,221 | 122 | 120.3 | 5/5 holdout |

Each task's page (`<task>.md`) lists every attempt and why it failed. The JSON files hold the full records.
