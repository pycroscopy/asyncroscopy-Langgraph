# eucentric_height: development log

Run `20261217-215254`, model `gemma4:31b` (Ollama, local, http://127.0.0.1:11434).

- Status: **holdout_passed**
- Iterations (candidates): 1
- LLM calls: 7; tokens read 62,770, written 6,282
- Twin time: 153.2 s; model time: 131.2 s
- Final success rate: 5/5 holdout
- Frozen file: `6bc776822de995e422b80bc9a5a5fbbc6fd7165d537bb19d40d839b756a5f134`

| # | Candidate | LLM calls | Tokens read | Tokens written | Tool calls | Model s | Twin s | Development | Why it failed |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `factory_eucentric_height_v1` | 7 | 62,770 | 6,282 | 6 | 131.2 | 76.6 | 5/5 | passed every seed |

## Holdout, scored once on the frozen file

| Seed | Passed | Seconds | Measured | Error |
|---|---|---|---|---|
| 101 | yes | 13 | end_um -0.003942 (needs <= 0.5) |  |
| 102 | yes | 12.9 | end_um 0.003244 (needs <= 0.5) |  |
| 103 | yes | 13.3 | end_um -0.004509 (needs <= 0.5) |  |
| 104 | yes | 13.1 | end_um 0.01363 (needs <= 0.5) |  |
| 105 | yes | 14 | end_um -0.006903 (needs <= 0.5) |  |

## What the model reported for each attempt

- **factory_eucentric_height_v1**: I have created the workflow `factory_eucentric_height_v1`. It sets the stage height Z to the eucentric height by measuring the defocus using beam tilt shifts at two focus settings and iteratively correcting the stage position.  The run returned a final defocus of **4.983e-9 m** (approximately 0.005 $\mu$m). This meets the success criterion of a height error below **0.5 $\mu$m** (5e-7 m).  **Summary:** - **Workflow:** `factory_eucentric_height_v1` - **Result:** `final_defocus` = 4.983e-9 m - **Criterion:** < 5e-7 m - **Status:** Success
