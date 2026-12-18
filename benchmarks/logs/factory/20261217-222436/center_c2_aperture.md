# center_c2_aperture: development log

Run `20261217-222436`, model `gemma4:31b` (Ollama, local, http://127.0.0.1:11434).

- Status: **holdout_failed**
- Iterations (candidates): 1
- LLM calls: 16; tokens read 317,139, written 12,408
- Twin time: 252.1 s; model time: 299.4 s
- Final success rate: 4/5 holdout
- Frozen file: `61f8d84dad58018d2f1834bd51ce71a860b2b8f1db398e5f8c51fae603248e1f`

| # | Candidate | LLM calls | Tokens read | Tokens written | Tool calls | Model s | Twin s | Development | Why it failed |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `factory_center_c2_aperture_v1` | 16 | 317,139 | 12,408 | 25 | 299.4 | 125.3 | 5/5 | passed every seed |

## Holdout, scored once on the frozen file

| Seed | Passed | Seconds | Measured | Error |
|---|---|---|---|---|
| 101 | yes | 24.8 | end 0.003699 (needs <= 0.01) |  |
| 102 | yes | 22.2 | end 0.000261 (needs <= 0.01) |  |
| 103 | yes | 24.8 | end 6.587e-05 (needs <= 0.01) |  |
| 104 | yes | 25.4 | end 0.001456 (needs <= 0.01) |  |
| 105 | no | 25.5 | end 0.01181 (needs <= 0.01) |  |

## What the model reported for each attempt

- **factory_center_c2_aperture_v1**: I have created the workflow `factory_center_c2_aperture_v1` to centre the C2 condenser aperture.  The workflow performs the following steps: 1.  **Crossover Detection**: Sweeps the C2 lens intensity to find the crossover point (where the beam disc area is smallest). 2.  **Intensity Selection**: Sets two measuring intensities, one below and one above the crossover. 3.  **Walk Measurement**: Measures the beam "walk" (the shift in the disc centre) at different aperture positions. 4.  **Iterative Solving**: Moves the aperture to three initial positions (start, start + 3µm X, start + 3µm Y) and the
