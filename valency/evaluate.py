"""Compare shipped skills and Valency graphs on a running local EDMORE TEM twin.
Run python -m valency.evaluate --challenges ../MLM3_Challenges --edmore-twin
with the EDMORE AutoScript client installed. Use --graphs for fresh drafts.
The original comparison used MLM3_Challenges e87da64 and EDMORE 4d8f5d6.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from statistics import mean

from workflow_server.export.challenge import Task

from .reproduce import GRAPHS, OUTPUT, ROOT, export_graphs

METRICS = {
    "tem_autofocus": "defocus_nm",
    "eucentric_height": "end_um",
    "center_c2_aperture": "end",
    "find_particles": "f1",
    "raster_count": "relative_error",
}


def score(folder, args):
    subprocess.run(
        [sys.executable, "-m", "mlm3.skills", str(folder.resolve()),
         "--port", str(args.port), "--first-seed", str(args.first_seed),
         "--seeds", str(args.seeds)],
        cwd=args.challenges, check=True,
    )
    return json.loads((folder / "result.json").read_text(encoding="utf-8"))


def compare(results, seeds):
    print("Mean absolute metrics exclude execution errors. Pass rates include every trial.")
    for task, metric in METRICS.items():
        for label, result in results.items():
            runs = result["tasks"][task]["runs"]
            if [r["seed"] for r in runs] != list(seeds):
                raise ValueError(f"Unexpected seeds for {label} {task}")
            values = [abs(r[metric]) for r in runs if not r["error"] and r.get(metric) is not None]
            average = f"{mean(values):.6g}" if values else "n/a"
            print(f"{task:20} {label:9} {sum(r['ok'] for r in runs)}/{len(runs)} passed  "
                  f"{metric}={average} (n={len(values)})")
    for label, result in results.items():
        print(f"{label} official score {result['score']:.2%}")


def main(args):
    if not (args.challenges / "mlm3/skills.py").is_file():
        raise SystemExit("Point --challenges to the MLM3_Challenges checkout.")
    if args.seeds < 1:
        raise SystemExit("--seeds must be positive")
    normal = args.out / "standard"
    bond = args.out / "valency"
    args.out.mkdir(parents=True, exist_ok=False)
    export_graphs(args.graphs, bond)
    normal.mkdir()
    for task in Task:
        shutil.copyfile(ROOT / "skills" / f"{task.value}.py", normal / f"{task.value}.py")
    results = {label: score(path, args) for label, path in [("standard", normal), ("valency", bond)]}
    compare(results, range(args.first_seed, args.first_seed + args.seeds))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edmore-twin", action="store_true", required=True,
                        help="Confirm the local port serves an EDMORE simulator and approve both runs")
    parser.add_argument("--challenges", type=Path, default=ROOT.parent / "MLM3_Challenges")
    parser.add_argument("--graphs", type=Path, default=GRAPHS)
    parser.add_argument("--out", type=Path, default=OUTPUT / "comparison-run", help="New directory")
    parser.add_argument("--first-seed", type=int, default=100)
    parser.add_argument("--seeds", type=int, default=5)
    parser.add_argument("--port", type=int, default=7524)
    main(parser.parse_args())
