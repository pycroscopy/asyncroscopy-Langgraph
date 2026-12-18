# Factory development log: summary

Run `20261217-222436`, started 2026-12-17T22:24:36-0500, model `gemma4:31b` (Ollama, local, http://127.0.0.1:11434).
Development seeds 1-5, holdout seeds 101-105, at most 8 candidates per task.

| Task | Status | Iterations | LLM calls | Tokens read | Tokens written | Twin time (s) | Model time (s) | Final success rate |
|---|---|---|---|---|---|---|---|---|
| center_c2_aperture | holdout_failed | 1 | 16 | 317,139 | 12,408 | 252.1 | 299.4 | 4/5 holdout |

Each task's page (`<task>.md`) lists every attempt and why it failed. The JSON files hold the full records.
