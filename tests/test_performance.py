import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kajizmo_core.infrastructure.logging_config import setup_logging, shutdown_logging
from kajizmo_core.infrastructure.performance import measure_operation, timed_operation
from kajizmo_core.infrastructure.performance_report import summarize


def test_nested_operations_and_failure_are_reported(tmp_path):
    info = setup_logging(tmp_path, console_level=logging.CRITICAL + 1)
    try:
        with measure_operation("TEST", "OUTER"):
            with pytest.raises(ValueError):
                with measure_operation("TEST", "INNER"):
                    raise ValueError("failure")

        @timed_operation("TEST", "FUNCTION")
        def double(value):
            return value * 2

        assert double(3) == 6
    finally:
        shutdown_logging()
    rows = {row[1]: row for row in summarize([info.session_log])}
    assert rows["INNER"][2:4] == (1, 1)
    assert rows["OUTER"][2:4] == (1, 0)
    assert rows["FUNCTION"][2:4] == (1, 0)
    content = info.session_log.read_text(encoding="utf-8")
    assert "parent_id=-" in content
    assert "status=error type=ValueError" in content
