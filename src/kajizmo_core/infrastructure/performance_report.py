"""Synthèse des durées journalisées. Exécution avec python -m ...performance_report."""

from __future__ import annotations

import argparse
import math
import re
from collections import defaultdict
from pathlib import Path

_LINE = re.compile(
    r"\| mission=(?P<mission>[^|]+?) \| step=(?P<step>[^|]+?) \|.*?"
    r"duration_ms=(?P<duration>\d+(?:\.\d+)?) \| (?P<message>.*)"
)


def summarize(paths: list[Path]) -> list[tuple[str, str, int, int, float, float, float]]:
    """Retourne les étapes triées par durée cumulée, temps inclusifs."""
    groups = defaultdict(list)
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                match = _LINE.search(line)
                if match:
                    groups[(match["mission"], match["step"])].append(
                        (float(match["duration"]), "status=error" in match["message"])
                    )
    rows = []
    for (mission, step), samples in groups.items():
        durations = sorted(value for value, _ in samples)
        p95 = durations[math.ceil(len(durations) * 0.95) - 1]
        rows.append((mission, step, len(samples), sum(error for _, error in samples),
                     sum(durations), p95, durations[-1]))
    return sorted(rows, key=lambda row: row[4], reverse=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="*", type=Path, help="Journaux de session à analyser")
    args = parser.parse_args()
    paths = args.logs
    if not paths:
        sessions = list(Path("logs/sessions").glob("session_*.log"))
        if not sessions:
            parser.error("Aucun journal de session trouvé")
        paths = [max(sessions, key=lambda path: path.stat().st_mtime)]
    for path in paths:
        if not path.is_file():
            parser.error(f"Fichier introuvable : {path}")
    print("Mission / étape | appels | erreurs | total ms | p95 ms | max ms")
    for mission, step, count, errors, total, p95, maximum in summarize(paths):
        print(f"{mission} / {step} | {count} | {errors} | {total:.1f} | {p95:.1f} | {maximum:.1f}")


if __name__ == "__main__":
    main()
