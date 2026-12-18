# center_c2_aperture: development log

Run `20261217-215254`, model `gemma4:31b` (Ollama, local, http://127.0.0.1:11434).

- Status: **holdout_failed**
- Iterations (candidates): 2
- LLM calls: 29; tokens read 534,315, written 23,049
- Twin time: 222.5 s; model time: 500.8 s
- Final success rate: 4/5 holdout
- Frozen file: `8b49325b9d603864148fac64b1d1afbaa366188ce2b7fb9d0278dd8c96bdd00a`

| # | Candidate | LLM calls | Tokens read | Tokens written | Tool calls | Model s | Twin s | Development | Why it failed |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `factory_center_c2_aperture_v1` | 6 | 69,833 | 7,139 | 15 | 132 | – | – | no workflow was saved, so nothing was scored |
| 2 | `factory_center_c2_aperture_v2` | 23 | 464,482 | 15,910 | 31 | 368.8 | 110.8 | 5/5 | passed every seed |

## Holdout, scored once on the frozen file

| Seed | Passed | Seconds | Measured | Error |
|---|---|---|---|---|
| 101 | yes | 21.6 | end 0.003528 (needs <= 0.01) |  |
| 102 | yes | 21.6 | end 0.0002612 (needs <= 0.01) |  |
| 103 | yes | 21.7 | end 3.465e-05 (needs <= 0.01) |  |
| 104 | yes | 21.3 | end 0.001555 (needs <= 0.01) |  |
| 105 | no | 21.7 | end 0.01195 (needs <= 0.01) |  |

## What the model reported for each attempt

- **factory_center_c2_aperture_v1**: –
- **factory_center_c2_aperture_v2**: I have created the workflow `factory_center_c2_aperture_v2` to centre the C2 condenser aperture.  The workflow performs the following steps: 1.  **Crossover Detection**: It sweeps the C2 lens intensity to find the crossover point (where the illuminated disc area is smallest). 2.  **Measuring Intensities**: It calculates two measuring intensities, one below and one above the crossover. 3.  **Beam Walk Measurement**: It measures the beam walk (the difference in disc centres) at these two intensities. 4.  **Iterative Centring**: It moves the aperture to three initial positions (start, start + 3 $
