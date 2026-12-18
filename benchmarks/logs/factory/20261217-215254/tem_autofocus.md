# tem_autofocus: development log

Run `20261217-215254`, model `gemma4:31b` (Ollama, local, http://127.0.0.1:11434).

- Status: **holdout_passed**
- Iterations (candidates): 1
- LLM calls: 7; tokens read 56,133, written 5,221
- Twin time: 122 s; model time: 120.3 s
- Final success rate: 5/5 holdout
- Frozen file: `8defd20030b5f20404b81e2fee58fd099e994ba6848d8da12d9fce4ccb3f44f2`

| # | Candidate | LLM calls | Tokens read | Tokens written | Tool calls | Model s | Twin s | Development | Why it failed |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `factory_tem_autofocus_v1` | 7 | 56,133 | 5,221 | 6 | 120.3 | 60 | 5/5 | passed every seed |

## Holdout, scored once on the frozen file

| Seed | Passed | Seconds | Measured | Error |
|---|---|---|---|---|
| 101 | yes | 10 | defocus_nm -2.991 (needs <= 50) |  |
| 102 | yes | 9.7 | defocus_nm -1.061 (needs <= 50) |  |
| 103 | yes | 9.9 | defocus_nm -3.166 (needs <= 50) |  |
| 104 | yes | 9.9 | defocus_nm -6.153 (needs <= 50) |  |
| 105 | yes | 9.8 | defocus_nm 1.792 (needs <= 50) |  |

## What the model reported for each attempt

- **factory_tem_autofocus_v1**: I have created the `factory_tem_autofocus_v1` workflow. It brings the objective lens to focus by measuring image shifts caused by beam tilt at two focus settings ($\pm 8\ \mu\text{m}$ from the current position) and iteratively correcting the defocus up to three times.  The run returned a final measured defocus of **$1.61 \times 10^{-9}\ \text{m}$** (approximately $1.6\ \text{nm}$).  This meets the success criterion of being within $50\ \text{nm}$ ($5 \times 10^{-8}\ \text{m}$) of zero.
