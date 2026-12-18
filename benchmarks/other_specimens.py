"""Score the skills on specimens they were not developed on.

The organisers' scorer runs unchanged, but the twin loads another specimen and the ground truth is read from it.

    python benchmarks/other_specimens.py MLM3_Challenges skills --specimens MgO_small_cubes FeOx_core_shell --port 7524
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def score(
    skills: Any, folder: str, specimen: str, tasks: list[str], seeds: range, port: int
) -> dict[str, Any]:
    """The scorer's result for the tasks, with specimen in place of the one that each task names."""
    base, particles = skills._base, skills._particles
    skills._base = lambda m, sample, *rest, **named: base(m, specimen, *rest, **named)
    skills._particles = lambda sample, *box: particles(specimen, *box)
    try:
        return skills.evaluate(folder, seeds, tasks, port)["tasks"]
    finally:
        skills._base, skills._particles = base, particles


def table(results: dict[str, dict[str, Any]]) -> str:
    lines = ["| Specimen | Task | Passed | Mean time (s) | Measured |", "|---|---|---|---|---|"]
    for specimen, tasks in results.items():
        for task, found in tasks.items():
            runs = found["runs"]
            shown = "; ".join(
                json.dumps(
                    {
                        k: round(v, 3) if isinstance(v, float) else v
                        for k, v in run.items()
                        if k not in ("seed", "ok", "seconds", "error")
                    }
                )
                for run in runs
            )
            lines.append(
                f"| {specimen} | {task} | {sum(run['ok'] for run in runs)} of {len(runs)} | {found['mean_seconds']:.1f} | {shown} |"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("challenges", help="folder of the MLM3_Challenges repository")
    parser.add_argument("skills", help="folder of the skill files")
    parser.add_argument("--specimens", nargs="+", required=True, help="names from the twin's twin.mexamples")
    parser.add_argument("--tasks", nargs="+", default=None)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--first-seed", type=int, default=100)
    parser.add_argument("--port", type=int, default=7524)
    parser.add_argument("--out", default="outputs/other_specimens.json")
    options = parser.parse_args()
    sys.path.insert(0, str(Path(options.challenges).resolve()))
    from mlm3 import skills

    seeds = range(options.first_seed, options.first_seed + options.seeds)
    results = {
        specimen: score(skills, options.skills, specimen, options.tasks or skills.TASKS, seeds, options.port)
        for specimen in options.specimens
    }
    Path(options.out).parent.mkdir(parents=True, exist_ok=True)
    Path(options.out).write_text(json.dumps(results, indent=1, default=float), encoding="utf-8")
    print(table(results))


if __name__ == "__main__":
    main()
