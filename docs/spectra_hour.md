# One hour on the Spectra 300, after pycroscopy/asyncroscopy#197

The goal is to prove two things: the shipped workflows run on the real Spectra, and the same workflow files run on
another microscope with only a different config. Every command runs from the root of this repository in PowerShell.

## What #197 changes for us

- `SCAN.set_imsize`: scans at any size, not only 512 px. `get_parameters` reports `scan.imsize`, so the size is read back.
- `CAMERA.set_imsize` and `CAMERA.set_exposure_time`, with `camera.imsize` and `camera.exposure_time` in `get_parameters`:
  the `acquire.image` role is offered, and with it the TEM workflows.
- `_meta.asyncroscopy` on every tool (command, device, class, `used_by`): the workflow server finds the microscope and
  its own scan and camera from the metadata. One MCP server can hold several microscopes; choose one with `device:`.
- Units in the tool descriptions: stage angles in degrees, beam tilt in radians.

The device half of #197 must be installed on the Spectra's own computer. Without it only the MCP half changes, and
step 1 shows `acquire.image` still missing.

## The day before (no microscope time)

1. Restart the EDMORE twin. On 2026-12-16 it accepted connections on 127.0.0.1:7524, but every read timed out after
   60 s.
2. Run on the twin every workflow that is on this sheet, so that its column has runs:

   ```powershell
   uv run python -m workflow_server --config configs/autoscript.yaml run calibrate_stage --input move_m=1.2e-6 --input fov_m=5e-6 --input size=1024
   ```

3. Restart the Spectra MCP server on this computer from the merged asyncroscopy main (port 8000, Tango
   10.46.217.241:9094), so that its tools carry the new metadata.

## On the microscope (about 60 min)

| min | what | command | pass when |
|---|---|---|---|
| 0-5 | which roles the Spectra offers now | `uv run python -m workflow_server devices configs/autoscript.yaml configs/spectra300.yaml` | `acquire.image` is in the Spectra's roles; `outputs/devices/devices.md` lists the TEM workflows as `yes` |
| 5-12 | stage calibration at 1024 px (STEM) | `... --config configs/spectra300.yaml run calibrate_stage --input move_m=1.2e-6 --input fov_m=5e-6 --input size=1024` | passes; scale near 0.87 (the 2026-12-16 value with 1.2 µm moves) |
| 12-20 | EDS at one point (STEM) | `... run spectrum_at_point --input x_m=<stage x> --input y_m=<stage y> --input exposure_s=2` | passes; spectrum has 4096 channels |
| 20-25 | operator switches to TEM, holey film in view | | |
| 25-30 | first camera image | `... run light_field` | passes, or stops with "does not say its pixel_size_m; its metadata holds ...": write that list down |
| 30-45 | TEM focus | `... run measure_defocus`, then `... run tem_autofocus` | each passes; needs `pixel_m`, so only if 25-30 passed |
| 45-50 | the table again | the `devices` command from 0-5 | Spectra column shows the runs above, same hash as the twin column |
| 50-60 | spare | repeat what failed, or `map_region` in STEM | |

Use `...` as `uv run python -m workflow_server`. Ctrl+C stops a run before the next microscope call.

Stage rules from 2026-12-16: moves over 1 µm, and tilts of ±2° or more approached from one side, because the stage
loses about 100 nm a move and 200 nm when the tilt reverses.

## The open risk: camera pixel size

asyncroscopy saves a ThermoFisher image's XML metadata by leaf tag only, so `PixelSize/X` becomes a key `X` that can
collide with other `X` tags. Unless the camera image has `pixel_size_m`, `acquire.image` refuses it, and every TEM
workflow stops at the first image. Step 25-30 shows which keys the image has. The fix belongs in asyncroscopy's
`data_writer` (keep the path, such as `BinaryResult.PixelSize.X`, or write `pixel_size_m`).

## What to show the judges

1. `outputs/devices/devices.md`: one row per workflow and one column per microscope. Each cell says whether that
   microscope has the roles, and how its last run of that workflow ended. The hash column shows that it is the same file.
2. `configs/autoscript.yaml` beside `configs/spectra300.yaml`: they differ only in which servers they list, which one
   is the microscope, and where runs are kept. No workflow or step names a microscope.
3. A third microscope is a config with one server line. An asyncroscopy MCP server that hosts several microscopes
   needs one more key, `device: <class or Tango name>`.
