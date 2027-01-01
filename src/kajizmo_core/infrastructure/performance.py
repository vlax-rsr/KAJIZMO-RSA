"""Mesures de durée des opérations applicatives, avec corrélation des étapes."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from time import perf_counter
from typing import Callable, Iterator, ParamSpec, TypeVar
from uuid import uuid4

from kajizmo_core.infrastructure.logging_config import get_logger, log_event

_current_operation: ContextVar[str] = ContextVar("current_operation", default="-")
_logger = get_logger("performance")
P = ParamSpec("P")
R = TypeVar("R")


def timed_operation(mission: str, step: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Mesure une fonction synchrone sans journaliser ses arguments."""
    def decorate(function: Callable[P, R]) -> Callable[P, R]:
        @wraps(function)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            with measure_operation(mission, step):
                return function(*args, **kwargs)
        return wrapped
    return decorate


@contextmanager
def measure_operation(mission: str, step: str, *, slow_ms: float = 1000) -> Iterator[None]:
    """Journalise une étape, y compris en cas d'échec, avec son parent éventuel."""
    operation_id = uuid4().hex[:12]
    parent_id = _current_operation.get()
    token = _current_operation.set(operation_id)
    context = f"operation_id={operation_id} parent_id={parent_id}"
    start = perf_counter()
    try:
        log_event(_logger, logging.DEBUG, f"Début {context}", mission=mission, step=step)
        yield
    except BaseException as err:
        elapsed = (perf_counter() - start) * 1000
        log_event(_logger, logging.WARNING, f"Échec status=error type={type(err).__name__} {context}",
                  mission=mission, step=step, duration_ms=elapsed)
        raise
    else:
        elapsed = (perf_counter() - start) * 1000
        slow = "true" if elapsed >= slow_ms else "false"
        log_event(_logger, logging.INFO, f"Fin status=ok slow={slow} {context}",
                  mission=mission, step=step, duration_ms=elapsed)
    finally:
        _current_operation.reset(token)
