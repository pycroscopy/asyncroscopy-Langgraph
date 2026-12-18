## When to use
To count the particles in a rectangle of about 2 by 2 um, each once, with sizes from 3 to 30 nm. For larger areas use `raster_count_tiled`, which takes as many tiles as the area needs and places them by what they share.

Gemma 4 31B wired this workflow in the factory (`benchmarks/factory.py --from-scratch --only-roles-and-steps`) from the step-by-step brief in `benchmarks/requests_tasks.json`, with every other workflow hidden from it. Its first candidate passed development seeds 1-5 and holdout seeds 101-105 on the EDMORE twin; nobody edited the graph. The log is in `benchmarks/logs/factory/20261217-215254`.

## How it works
Four STEM scans, two by two, cover the rectangle. Each has 1024 pixels and is a little wider than half the rectangle, so neighbours overlap by about 190 nm and a pixel is about 1.2 nm. Before each scan the workflow moves the stage to the tile's centre and reads where the stage went. `size_particles` finds the particles in each scan. `to_stage` gives them stage positions from the readback of their scan, joins the four lists and counts a particle that two scans show once (positions closer than 4 nm). `keep` counts those whose centres lie inside the rectangle.

## Settings
- `x_m`, `y_m`: centre of the rectangle in stage coordinates.
- `width_m`, `height_m`: its size.

## Pitfalls
- It places the tiles by the stage readback and does not match their overlaps. That is right when the stage moves exactly, as in the challenge. With stage errors of more than a few nanometres, particles in the overlaps count twice or are lost; use `raster_count_tiled` there.
- The sizes (3 to 30 nm), the dwell time (2 us) and the 1024 pixels are the challenge's. A larger rectangle gives larger pixels, and small particles are lost.
- It assumes that the image axes are the stage axes.
- It puts back the field of view and the blanker, but leaves the stage at the last tile.

## Verification
`count` is the number of particles inside. On the twin it was within 3% of the truth on seeds 100 to 104 and 200 to 209.
