"""横向行情比较的共同区间与价格口径。"""

from datetime import date
from decimal import Decimal

from app.research_compare import compare_prices


def test_common_dates_are_required_and_prices_are_not_total_return():
    days = [date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 6)]
    series = {
        "510500": [
            (days[0], Decimal(10)),
            (days[1], Decimal(11)),
            (days[2], Decimal(12)),
        ],
        "512100": [(days[0], Decimal(10)), (days[2], Decimal(12))],
    }
    result = compare_prices(series, days)
    assert result["510500"]["change_pct"] == 20
    assert result["510500"]["points"] == [100, 110, 120]
    assert result["512100"]["status"] == "missing_dates"
    assert result["512100"]["change_pct"] is None


def test_zero_prices_are_not_used_for_comparison():
    day = date(2025, 1, 2)
    result = compare_prices({"x": [(day, Decimal(0))]}, [day])
    assert result["x"]["status"] == "invalid_price"


def test_common_endpoints_and_stale_observation():
    from datetime import date

    from app.research_compare import compare_observations

    days = [date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)]
    result = compare_observations(
        {"a": [(days[0], 0), (days[-1], 10)], "b": [(days[1], 8)]}, days
    )
    assert result["a"]["latest"] == 10
    assert result["a"]["change"] == 10
    assert result["b"]["change"] is None
    assert result["b"]["status"] == "stale"
    assert result["a"]["points"][1][1] is None


def test_trend_drawdown_and_future_exclusion():
    from datetime import date

    from app.research_compare import trend_statistics

    days = [date(2026, 1, d) for d in (5, 6, 7)]
    result = trend_statistics(
        [(days[0], 10), (days[1], 12), (days[2], 9), (date(2026, 1, 8), 1000)], days
    )
    assert result["max_drawdown"] == -25
    assert abs(result["change_pct"] + 10) < 1e-8
    assert result["sample_count"] == 2


def test_adjusted_trend_allows_verified_suspension_and_rejects_unverified_gap():
    from datetime import date

    from app.research_compare import adjusted_trend_statistics

    days = [date(2026, 1, d) for d in (5, 6, 7, 8)]
    rows = [(days[0], Decimal("2.0")), (days[2], Decimal("2.2")), (days[3], Decimal("2.1"))]
    blocked = adjusted_trend_statistics(rows, days)
    assert blocked["status"] == "missing_dates"

    allowed = adjusted_trend_statistics(rows, days, verified_suspensions=[days[1]])
    assert allowed["status"] == "available"
    assert abs(allowed["change_pct"] - 5.0) < 1e-8
    assert len(allowed["points"]) == 4
    assert allowed["points"][1] == 100.0


def test_research_panorama_focuses_category_peers_and_keeps_causal_bounds(monkeypatch):
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from app import main, research_routes
    from app.backtest_data import trading_days
    from app.models import (
        BacktestSource,
        Candle,
        EtfCatalogProfile,
        EtfFlowDaily,
        Instrument,
        InstrumentIndexLink,
        InstrumentVerifiedSuspension,
        MarketFearGreedDaily,
        MarketRegimeFactorDaily,
        NationalTeamDaily,
        ResearchIndex,
        SentimentCategory,
        SentimentDaily,
    )

    days_str, _ = trading_days("2025-10-01", "2026-03-10")
    days = [date.fromisoformat(d) for d in days_str]
    instruments = [
        SimpleNamespace(code="159205", name="创业板ETF东财", research_category="创业板"),
        SimpleNamespace(code="159915", name="易方达创业板ETF", research_category="创业板"),
        SimpleNamespace(code="510300", name="沪深300ETF", research_category="大盘宽基"),
    ]
    profiles = [
        SimpleNamespace(
            instrument_code="159205",
            tracking_index_name="创业板指数",
            management_fee_pct=Decimal("0.15"),
            custody_fee_pct=Decimal("0.05"),
        ),
        SimpleNamespace(
            instrument_code="159915",
            tracking_index_name="创业板指数",
            management_fee_pct=Decimal("0.15"),
            custody_fee_pct=Decimal("0.05"),
        ),
    ]
    flows = [
        SimpleNamespace(
            instrument_code="159205",
            trade_date=days[-1],
            aum_100m=Decimal("28.7"),
            unit_shares_100m=Decimal("23.5"),
            net_share_flow_7d_100m=Decimal("0.42"),
            net_share_flow_30d_100m=Decimal("1.10"),
            discount_premium_pct=Decimal("-0.03"),
        ),
    ]
    candles = []
    for inst in instruments:
        base = Decimal("2.00") if inst.code != "510300" else Decimal("4.00")
        step = Decimal("0.01") if inst.code == "159205" else Decimal("-0.004")
        for idx, d in enumerate(days):
            price = base + Decimal(idx) * step
            candles.append(
                SimpleNamespace(
                    code=inst.code,
                    date=d,
                    open=price,
                    high=price + Decimal("0.02"),
                    low=price - Decimal("0.02"),
                    close=price,
                    adjusted_close=price,
                    volume=Decimal(100000),
                )
            )
    sources = [
        SimpleNamespace(
            instrument_code=inst.code,
            checked_through_date=days[-1],
            corporate_actions={"dividends": [], "splits": []},
        )
        for inst in instruments
    ]

    class PanoramaSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def scalar(self, stmt):
            return None

        def scalars(self, stmt):
            entity = stmt.column_descriptions[0]["entity"]
            if entity is Instrument:
                return instruments
            if entity is EtfCatalogProfile:
                return profiles
            if entity is BacktestSource:
                return sources
            if entity is EtfFlowDaily:
                return flows
            if entity is Candle:
                return candles
            if entity in (
                InstrumentIndexLink,
                ResearchIndex,
                NationalTeamDaily,
                InstrumentVerifiedSuspension,
                MarketFearGreedDaily,
                MarketRegimeFactorDaily,
                SentimentCategory,
                SentimentDaily,
            ):
                return []
            return []

    monkeypatch.setattr(research_routes, "Session", PanoramaSession)
    monkeypatch.setattr(
        research_routes,
        "_universe",
        lambda db: (instruments, {"510300"}, days[-1]),
    )
    client = TestClient(main.app)

    # 携带 focus_code 时默认选中该 ETF 及其同分类全部标的（而非跨分类持仓）
    resp = client.get(
        f"/research/panorama?start={days[10]}&end={days[-1]}&focus_code=159205"
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["selected_codes"] == ["159205", "159915"]
    assert payload["universe"]["focus_category"] == "创业板"
    assert payload["universe"]["held_count"] == 1
    by_code = {item["code"]: item for item in payload["items"]}
    assert by_code["159205"]["total_fee_pct"] == 0.2
    assert by_code["159205"]["net_share_flow_7d_100m"] == 0.42
    assert by_code["159205"]["return_pct"] > 0
    assert by_code["510300"]["held"] is True

    # 超过 6 个图表对象时严格拒绝
    too_many = client.get(
        f"/research/panorama?start={days[10]}&end={days[-1]}&codes=1,2,3,4,5,6,7"
    )
    assert too_many.status_code == 422
