"""Point d'entrée principal de KAJIZMO-RSA (noyau à extensions)."""

from __future__ import annotations

import sys
from time import perf_counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def main() -> int:
    started_at = perf_counter()
    from kajizmo_core.presentation.main_window import run_gui

    return run_gui(started_at=started_at)


if __name__ == "__main__":
    raise SystemExit(main())
