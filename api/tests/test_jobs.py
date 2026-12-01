"""调度恢复纯逻辑测试。"""

from datetime import date, datetime
from types import SimpleNamespace

from app.jobs import should_retry_interrupted_scheduled_run


def test_retry_only_interrupted_scheduled_run_from_current_day():
    current_date = date(2026, 12, 1)
    assert should_retry_interrupted_scheduled_run(
        SimpleNamespace(
            trigger="scheduled", started_at=datetime(2026, 12, 1, 8, 30)
        ),
        current_date,
    )
    assert not should_retry_interrupted_scheduled_run(
        SimpleNamespace(
            trigger="scheduled", started_at=datetime(2026, 11, 30, 8, 30)
        ),
        current_date,
    )
    assert not should_retry_interrupted_scheduled_run(
        SimpleNamespace(trigger="manual", started_at=datetime(2026, 12, 1, 8, 30)),
        current_date,
    )
