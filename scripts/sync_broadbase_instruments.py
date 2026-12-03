"""按宽基分类和本地成交量收敛标的配置，并启动历史行情采集。"""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "api") not in sys.path:
    sys.path.insert(0, str(ROOT / "api"))

from app.collection import now  # noqa: E402
from app.db import Session  # noqa: E402
from app.etf_catalog import fetch_catalog  # noqa: E402
from app.instrument_selection import select_top_broad_based  # noqa: E402
from app.jobs import launch  # noqa: E402
from app.models import Base, Candle, Instrument  # noqa: E402
from app.account_state import latest_holdings  # noqa: E402


def _delete_instruments(db, codes: set[str]) -> None:
    """按元数据依赖顺序删除标的及其全部关联数据。"""
    if not codes:
        return
    tables = list(reversed(Base.metadata.sorted_tables))
    for table in tables:
        column = table.c.get("instrument_code")
        if column is not None:
            db.execute(table.delete().where(column.in_(codes)))
    db.execute(Instrument.__table__.delete().where(Instrument.code.in_(codes)))


def sync() -> dict:
    """执行配置收敛，返回筛选和清理结果。"""
    raise RuntimeError("同步已禁用：真实目录的宽基分类与候选覆盖尚未核验，禁止删除。")
    profiles = fetch_catalog()
    with Session() as db:
        instruments = db.scalars(select(Instrument)).all()
        codes = {item.code for item in instruments}
        category_by_code = {
            item.code: item.research_category for item in instruments
        }
        cutoff = now().date() - timedelta(days=60)
        volume_by_code: dict[str, list[tuple[object, object]]] = {}
        for code in codes:
            rows = db.execute(
                select(Candle.date, Candle.volume)
                .where(Candle.code == code, Candle.date >= cutoff)
                .order_by(Candle.date)
            ).all()
            volume_by_code[code] = rows
        _, holdings = latest_holdings(db)
        held_codes = {
            row.instrument_code for row in holdings if row.current_amount > 0
        }
        selected = select_top_broad_based(
            profiles, volume_by_code, category_by_code, held_codes
        )
        removed = codes - selected
        _delete_instruments(db, removed)
        db.commit()
    run_id = launch() if selected else None
    return {
        "selected_codes": sorted(selected),
        "held_codes": sorted(held_codes),
        "removed_codes": sorted(removed),
        "run_id": run_id,
    }


if __name__ == "__main__":
    print(sync())
