"""Système centralisé de journalisation pour combinaison_charges.

Utilise exclusivement le module standard ``logging``.
Organisation des journaux :
- ``logs/application.log`` : journal global rotatif (INFO+)
- ``logs/errors.log`` : erreurs uniquement, rotatif (ERROR+)
- ``logs/sessions/session_<id>.log`` : trace détaillée de la session (DEBUG+)
- ``logs/reports/`` : répertoire réservé aux rapports structurés d'opérations
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

DEFAULT_MAX_BYTES = 2 * 1024 * 1024  # 2 Mo par fichier
DEFAULT_BACKUP_COUNT = 5
LOGGER_ROOT_NAME = "combinaison_charges"


@dataclass(frozen=True)
class LoggingSessionInfo:
    """Métadonnées d'une session de journalisation initialisée."""

    session_id: str
    started_at: str
    logs_dir: Path
    application_log: Path
    errors_log: Path
    session_log: Path
    reports_dir: Path


class _ContextFilter(logging.Filter):
    """Injecte les champs contextuels attendus sur chaque enregistrement."""

    def __init__(self, session_id: str) -> None:
        super().__init__()
        self._session_id = session_id

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "session_id"):
            record.session_id = self._session_id
        if not hasattr(record, "mission"):
            record.mission = "-"
        if not hasattr(record, "step"):
            record.step = "-"
        if not hasattr(record, "duration_ms"):
            record.duration_ms = "-"
        return True


def _build_formatter() -> logging.Formatter:
    return logging.Formatter(
        fmt=(
            "%(asctime)s | %(levelname)-8s | session=%(session_id)s | "
            "mission=%(mission)s | step=%(step)s | %(module)s.%(funcName)s | "
            "duration_ms=%(duration_ms)s | %(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def generate_session_id() -> str:
    """Génère un identifiant de session horodaté unique."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    short = uuid.uuid4().hex[:8]
    return f"{ts}_{short}"


def setup_logging(
    logs_dir: Path | str | None = None,
    *,
    session_id: str | None = None,
    console_level: int = logging.WARNING,
    max_bytes: int = DEFAULT_MAX_BYTES,
    backup_count: int = DEFAULT_BACKUP_COUNT,
) -> LoggingSessionInfo:
    """Initialise la journalisation centralisée (UTF-8, rotation, session dédiée).

    Si une erreur d'E/S empêche l'ouverture d'un fichier de log, un fallback
    minimal sur la console reste actif afin de ne pas bloquer l'application.
    """
    resolved_dir = Path(logs_dir) if logs_dir is not None else Path.cwd() / "logs"
    sessions_dir = resolved_dir / "sessions"
    reports_dir = resolved_dir / "reports"
    sid = session_id or generate_session_id()
    started_at = datetime.now(timezone.utc).isoformat()

    app_log = resolved_dir / "application.log"
    err_log = resolved_dir / "errors.log"
    session_log = sessions_dir / f"session_{sid}.log"

    root_logger = logging.getLogger(LOGGER_ROOT_NAME)
    root_logger.setLevel(logging.DEBUG)
    root_logger.propagate = False

    # Ferme proprement les handlers existants lors d'une réinitialisation
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:  # noqa: BLE001
            pass

    ctx_filter = _ContextFilter(sid)
    formatter = _build_formatter()

    try:
        resolved_dir.mkdir(parents=True, exist_ok=True)
        sessions_dir.mkdir(parents=True, exist_ok=True)
        reports_dir.mkdir(parents=True, exist_ok=True)

        app_handler = RotatingFileHandler(
            app_log,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        app_handler.setLevel(logging.INFO)
        app_handler.setFormatter(formatter)
        app_handler.addFilter(ctx_filter)
        root_logger.addHandler(app_handler)

        err_handler = RotatingFileHandler(
            err_log,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        err_handler.setLevel(logging.ERROR)
        err_handler.setFormatter(formatter)
        err_handler.addFilter(ctx_filter)
        root_logger.addHandler(err_handler)

        session_handler = logging.FileHandler(session_log, encoding="utf-8")
        session_handler.setLevel(logging.DEBUG)
        session_handler.setFormatter(formatter)
        session_handler.addFilter(ctx_filter)
        root_logger.addHandler(session_handler)
    except OSError as io_err:
        fallback = logging.StreamHandler()
        fallback.setLevel(logging.WARNING)
        fallback.setFormatter(formatter)
        fallback.addFilter(ctx_filter)
        root_logger.addHandler(fallback)
        root_logger.warning(
            "Journalisation fichier indisponible (%s) — fallback console actif.",
            io_err,
            extra={"mission": "INIT", "step": "LOGGING"},
        )

    if console_level is not None and console_level <= logging.CRITICAL:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(console_level)
        console_handler.setFormatter(formatter)
        console_handler.addFilter(ctx_filter)
        root_logger.addHandler(console_handler)

    return LoggingSessionInfo(
        session_id=sid,
        started_at=started_at,
        logs_dir=resolved_dir,
        application_log=app_log,
        errors_log=err_log,
        session_log=session_log,
        reports_dir=reports_dir,
    )


def get_logger(name: str) -> logging.Logger:
    """Retourne un logger rattaché à la hiérarchie ``combinaison_charges``."""
    if name == LOGGER_ROOT_NAME or name.startswith(f"{LOGGER_ROOT_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{LOGGER_ROOT_NAME}.{name}")


def log_event(
    logger: logging.Logger,
    level: int,
    message: str,
    *,
    mission: str = "-",
    step: str = "-",
    duration_ms: float | None = None,
    exc_info: Any = None,
) -> None:
    """Émet un message de log enrichi sans lever d'exception en cas d'erreur de log."""
    extra = {
        "mission": mission,
        "step": step,
        "duration_ms": f"{duration_ms:.2f}" if duration_ms is not None else "-",
    }
    try:
        logger.log(level, message, extra=extra, exc_info=exc_info)
    except Exception:  # noqa: BLE001
        pass


def shutdown_logging() -> None:
    """Vide et ferme proprement tous les handlers de la hiérarchie applicative."""
    root_logger = logging.getLogger(LOGGER_ROOT_NAME)
    for handler in list(root_logger.handlers):
        try:
            handler.flush()
            handler.close()
        except Exception:  # noqa: BLE001
            pass
        root_logger.removeHandler(handler)
