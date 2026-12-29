"""Journal de l'application : implantation.log, à côté de ce fichier."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

FICHIER = Path(__file__).resolve().parent / "implantation.log"

log = logging.getLogger("implantation")


def demarrer(fichier: Path | None = None) -> None:
    if log.handlers:
        return
    cible = Path(fichier) if fichier is not None else FICHIER
    log.setLevel(logging.DEBUG)
    try:
        sortie = RotatingFileHandler(cible, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    except OSError:
        sortie = logging.StreamHandler()  # dossier non inscriptible
    sortie.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s"))
    log.addHandler(sortie)

    def erreur_non_prevue(type_, valeur, trace):
        log.critical("Erreur non prévue", exc_info=(type_, valeur, trace))
        sys.__excepthook__(type_, valeur, trace)

    sys.excepthook = erreur_non_prevue
    log.info("=== Démarrage (Python %s) ===", sys.version.split()[0])
