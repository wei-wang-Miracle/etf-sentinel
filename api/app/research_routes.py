"""投研对象和横向比较的本地数据查询。"""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.account_state import latest_holdings
from app.backtest_data import trading_days
from app.db import Session
from app.models import (
    BacktestSource,
    Candle,
    Instrument,
    InstrumentIndexLink,
)
from app.research_compare import compare_prices

router = APIRouter(prefix="/research", tags=["投研分析"])


def _universe(db):
    """读取最新账户快照中的正持仓；旧快照和零数量不构成当前研究集合。"""
    latest, rows = latest_holdings(db)
    held = {row.instrument_code for row in rows if row.current_amount > 0}
    instruments = list(db.scalars(select(Instrument).order_by(Instrument.code)))
    held.intersection_update(item.code for item in instruments)
    return instruments, held, latest


@router.get("/universe")
def research_universe():
    """ETF 是唯一研究主体，默认优先最新正持仓，同时保留全部配置入口。"""
    with Session() as db:
        instruments, held, latest = _universe(db)
        ordered = sorted(
            instruments, key=lambda item: (item.code not in held, item.code)
        )
        return {
            "items": [
                {
                    "type": "etf",
                    "code": item.code,
                    "name": item.name,
                    "held": item.code in held,
                }
                for item in ordered
            ],
            "held_codes": sorted(held),
            "holdings_as_of": latest,
            "default_code": ordered[0].code if ordered else None,
        }


@router.get("/compare/prices")
def compare_etf_prices(start: date, end: date):
    """按共同交易日比较配置内 ETF 原始价格。"""
    if start > end:
        raise HTTPException(422, "起始日期不能晚于截止日期")
    try:
        calendar, _ = trading_days(start, end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    days = [date.fromisoformat(day) for day in calendar]
    if not days:
        raise HTTPException(422, "所选区间没有交易日")
    with Session() as db:
        instruments = db.scalars(select(Instrument).order_by(Instrument.code)).all()
        rows = db.scalars(
            select(Candle)
            .where(Candle.date >= days[0], Candle.date <= days[-1])
            .order_by(Candle.date)
        ).all()
        sources = {
            source.instrument_code: source
            for source in db.scalars(select(BacktestSource))
        }
        series = {item.code: [] for item in instruments}
        for row in rows:
            if row.code in series:
                series[row.code].append((row.date, row.close))
        compared = compare_prices(series, days)
        items = []
        for item in instruments:
            result = compared[item.code]
            source = sources.get(item.code)
            if source and any(
                str(days[0]) <= split["effective_date"] <= str(days[-1])
                for split in source.corporate_actions.get("splits", [])
            ):
                result = {"status": "split", "change_pct": None, "points": []}
            items.append({"code": item.code, "name": item.name, **result})
    return {
        "start": days[0],
        "end": days[-1],
        "dates": days,
        "items": items,
        "description": "原始收盘价格变化，复权口径未确认，不含分红；未核验的拆分可能影响比较。",
    }


@router.get("/compare")
def comparison(
    dimension: str,
    start: date,
    end: date,
    metric: str = "pe",
    codes: str | None = None,
    scope: str = "held",
):
    """统一横截面与序列，同一排名使用共同评价日，缺失不补零。"""
    from app.index_valuation import METRICS
    from app.index_valuation_routes import metric_rows
    from app.models import (
        NationalTeamDaily,
        ResearchIndex,
        SentimentCategory,
        SentimentDaily,
    )
    from app.research_compare import compare_observations, trend_statistics

    if (
        start > end
        or dimension not in ("valuation", "sentiment", "holdings", "trend", "factors")
        or metric not in METRICS
        or scope not in ("held", "all")
    ):
        raise HTTPException(422, "比较维度、指标或日期无效")
    chosen = codes.split(",") if codes else None
    if chosen is not None and len(chosen) > 6:
        raise HTTPException(422, "图表最多选择六个对象")
    try:
        calendar, version = trading_days(start, end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if not calendar:
        raise HTTPException(422, "所选区间没有交易日")
    days = [date.fromisoformat(d) for d in calendar]
    if dimension == "factors":
        return {
            "dimension": dimension,
            "as_of": days[-1],
            "start": days[0],
            "end": days[-1],
            "items": [],
            "series": [],
            "universe": {"total": 20, "covered": 0},
            "heatmap": None,
            "warnings": ["因子能力尚未接入；不虚构评分和权重"],
            "meta": {
                "unit": "支持分",
                "source": "尚未接入",
                "calculation": "后续统一因子接口",
            },
        }
    with Session() as db:
        instruments, held, holdings_as_of = _universe(db)
        instruments = [
            item for item in instruments if scope == "all" or item.code in held
        ]
        names, values, labels, heatmap = {}, {}, {}, None
        index_links, index_names, shared = {}, {}, {}
        if dimension == "valuation":
            index_links = {
                link.instrument_code: link.index_code
                for link in db.scalars(select(InstrumentIndexLink))
            }
            index_names = {
                row.index_code: row.index_name
                for row in db.scalars(select(ResearchIndex))
            }
            for item in instruments:
                if index_links.get(item.code):
                    shared.setdefault(index_links[item.code], []).append(item.code)
            cache, matrix = {}, []
            for item in instruments:
                names[item.code] = item.name
                index_code = index_links.get(item.code)
                matrix_row = []
                for key in METRICS:
                    if (index_code, key) not in cache:
                        rows, ranks = (
                            metric_rows(db, index_code, key) if index_code else ([], [])
                        )
                        cache[index_code, key] = [
                            (r.trade_date, rank if r.value_status == "valid" else None)
                            for r, rank in zip(rows, ranks, strict=True)
                            if r.trade_date <= days[-1]
                        ]
                    points = cache[index_code, key]
                    if key == metric:
                        values[item.code] = points
                    matrix_row.append(dict(points).get(days[-1]))
                matrix.append(matrix_row)
            heatmap = {
                "rows": [f"{code} · {name}" for code, name in names.items()],
                "columns": [v[0] for v in METRICS.values()],
                "values": matrix,
            }
            unit, source = (
                "本地分位（%）",
                "ETF关联指数 · 韭圈估值；本地十日历年因果窗口",
            )
            note = "ETF估值来自关联指数；共享同一指数的ETF数值相同，不构成独立证据或ETF优劣排名。只比较截至当日的本地分位；来源当前分位不回填历史，源历史可能修订，不代表原时点已知；股息率及ROE不自动解释为高低估。"
        elif dimension == "sentiment":
            for category in db.scalars(
                select(SentimentCategory).order_by(SentimentCategory.category_key)
            ):
                code = category.category_key
                names[code] = category.category_name
                rows = list(
                    db.scalars(
                        select(SentimentDaily)
                        .where(
                            SentimentDaily.category_key == code,
                            SentimentDaily.trade_date >= days[0],
                            SentimentDaily.trade_date <= days[-1],
                        )
                        .order_by(SentimentDaily.trade_date)
                    )
                )
                values[code] = [(r.trade_date, r.fear_greed_score) for r in rows]
                labels[code] = (
                    category.snapshot_label
                    if rows
                    and category.snapshot_date == rows[-1].trade_date
                    and category.snapshot_score == rows[-1].fear_greed_score
                    else None
                )
            unit, source = "恐贪分数", "韭圈行业恐贪"
            note = "类别自身情绪，不映射为宽基ETF情绪；标签只使用同日同分数源标签，不推断阈值。"
        elif dimension == "holdings":
            for item in instruments:
                names[item.code] = item.name
                values[item.code] = [
                    (r.trade_date, r.estimated_holding_pct)
                    for r in db.scalars(
                        select(NationalTeamDaily)
                        .where(
                            NationalTeamDaily.instrument_code == item.code,
                            NationalTeamDaily.trade_date >= days[0],
                            NationalTeamDaily.trade_date <= days[-1],
                        )
                        .order_by(NationalTeamDaily.trade_date)
                    )
                ]
            unit, source = "估算持仓比例（%）", "韭圈国家队ETF；固定2026-01-01基准"
            note = "比例为估算，不是真实账户持仓，也不代表看好程度；变化须同起止源日期，端点缺失不比较变化。"
        else:
            for item in instruments:
                names[item.code] = item.name
                values[item.code] = [
                    (r.date, r.close)
                    for r in db.scalars(
                        select(Candle)
                        .where(Candle.code == item.code, Candle.date <= days[-1])
                        .order_by(Candle.date)
                    )
                ]
            unit, source = "价格指数（起点100）", "财通证券本地原始收盘"
            note = "复权口径未确认，不含分红，不是总收益；已知拆分对象不参与比较。"
        compared = (
            compare_observations(values, days)
            if dimension != "trend"
            else {
                code: trend_statistics(points, days) for code, points in values.items()
            }
        )
        items = []
        for code, name in names.items():
            value = compared[code]
            if dimension == "trend":
                source_row = db.get(BacktestSource, code)
                splits = (
                    source_row.corporate_actions.get("splits", []) if source_row else []
                )
                if any(
                    str(days[0]) <= event["effective_date"] <= str(days[-1])
                    for event in splits
                ):
                    value.update(status="split", change_pct=None, points=[])
                value["latest"] = value.get("change_pct")
                value["change"] = value.get("change_pct")
                if not source_row or source_row.checked_through_date < days[-1]:
                    value["warning"] = "拆分权益未完整核验，原始价格统计仅供参考"
            items.append(
                dict(
                    code=code,
                    name=name,
                    object_type="sentiment" if dimension == "sentiment" else "etf",
                    **value,
                    source_label=labels.get(code),
                    index_code=index_links.get(code),
                    index_name=index_names.get(index_links.get(code)),
                    shared_index_codes=shared.get(index_links.get(code), []),
                )
            )
        items.sort(
            key=lambda item: (
                item["status"] == "available",
                item.get("latest") if item.get("latest") is not None else float("-inf"),
            ),
            reverse=True,
        )
        ranking = 0
        ranks = {}
        for item in items:
            if item["status"] == "available" and item.get("latest") is not None:
                ranking += 1
                ranks.setdefault(item["latest"], ranking)
                item["rank"] = ranks[item["latest"]]
            else:
                item["rank"] = None
        selected = (
            chosen
            if chosen is not None
            else [item["code"] for item in items if item["rank"]][:6]
        )
        warnings = [note]
        if dimension != "sentiment":
            warnings.append(
                f"集合依据最新真实持仓快照：{holdings_as_of or '未同步'}；当前持仓回看历史属于事后选择样本。"
            )
            if scope == "held" and not held:
                warnings.append(
                    "暂无最新正持仓ETF，请同步账户或切换全部配置；不自动替换研究集合。"
                )
        if chosen and any(code not in names for code in chosen):
            warnings.append("已忽略不属于当前维度的代码")
        series = []
        for item in items:
            if item["code"] in selected:
                points = item.pop("points")
                if dimension == "trend":
                    points = (
                        list(zip(calendar, points, strict=True))
                        if points and item["status"] == "available"
                        else []
                    )
                series.append(
                    {
                        "code": item["code"],
                        "name": f"{item['code']} · {item['name']}",
                        "index_code": item["index_code"],
                        "points": points,
                        "drawdowns": list(zip(calendar, item.get("drawdowns", [])))
                        if item["status"] == "available"
                        else [],
                    }
                )
            item.pop("points", None)
            item.pop("drawdowns", None)
        if dimension == "sentiment":
            heatmap = {
                "rows": list(names.values()),
                "columns": calendar,
                "values": [
                    [dict(values[code]).get(day) for day in days] for code in names
                ],
            }
        return {
            "dimension": dimension,
            "as_of": days[-1],
            "start": days[0],
            "end": days[-1],
            "universe": {
                "total": len(items),
                "covered": ranking,
                "scope": "market" if dimension == "sentiment" else scope,
                "holdings_as_of": holdings_as_of,
                "independent_sources": len(shared)
                if dimension == "valuation"
                else None,
            },
            "items": items,
            "series": series,
            "heatmap": heatmap,
            "warnings": warnings,
            "meta": {
                "unit": unit,
                "source": source,
                "calculation": note,
                "calendar_version": version,
                "annualization_factor": 252,
                "stale_rule": "共同评价日无有效观测则不参与排名；不前向填充，缺失不补零",
            },
        }


def _scan_recent_signals(
    candles,
    source,
    end_date,
    valuation_rows,
    market_rows,
):
    """计算单只 ETF 截至评价日的最近机会/风险原子因子标签。

    只截取最近 320 根行情并通过标准化份额口径消除拆算跳变，
    严格限制外部估值和恐贪不越过 ``end_date``，避免引入未来信息。
    """
    from app.algorithm_templates import turning_events, turning_profile
    from app.research_factor_context import build_external_factor_truth
    from app.research_factors import FACTORS, factor_truth_rows
    from app.shared_etf_snapshot import normalize_split_history

    if len(candles) < 66:
        return [], "insufficient"
    recent = candles[-320:]
    raw_rows = [
        {
            "trade_date": str(row.date),
            "open": str(row.open),
            "high": str(row.high),
            "low": str(row.low),
            "close": str(row.close),
            "adjusted_close": str(row.adjusted_close),
            "volume": str(row.volume),
        }
        for row in recent
    ]
    start_str = raw_rows[0]["trade_date"]
    end_str = str(end_date)
    actions = source.corporate_actions if source else {"dividends": [], "splits": []}
    local_actions = {
        "dividends": [
            d for d in actions.get("dividends", []) if start_str <= d["ex_date"] <= end_str
        ],
        "splits": [
            s
            for s in actions.get("splits", [])
            if start_str <= s["effective_date"] <= end_str
        ],
    }
    try:
        norm_rows, norm_actions, _ = normalize_split_history(raw_rows, local_actions)
        dividends = norm_actions["dividends"]
        turning = turning_events(
            norm_rows, dividends, turning_profile(recent[0].code)["parameters"]
        )
        external_truth, _ = build_external_factor_truth(
            norm_rows,
            valuation_rows=valuation_rows,
            market_rows=market_rows,
        )
        truth_rows = factor_truth_rows(
            norm_rows, turning, dividends, external_truth=external_truth
        )
    except (ValueError, KeyError, ZeroDivisionError):
        return [], "unavailable"

    if not truth_rows:
        return [], "unavailable"

    # 定义用于全景扫描的高信号代表因子及近期观察窗口（与目录保持同源名称）
    windows = (
        ("oversold_recovery", 3, "opportunity"),
        ("turning_bottom", 5, "opportunity"),
        ("atr_box_breakout", 3, "opportunity"),
        ("volatility_contracting", 1, "neutral"),
        ("valuation_low_percentile", 1, "opportunity"),
        ("erp_high_percentile", 1, "opportunity"),
        ("turning_top", 5, "risk"),
        ("valuation_high_percentile", 1, "risk"),
    )
    active = []
    for factor_id, lookback, tone in windows:
        tail = truth_rows[-lookback:]
        hit_days = [row["trade_date"] for row in tail if row.get(factor_id)]
        if hit_days:
            meta = FACTORS[factor_id]
            active.append(
                {
                    "id": factor_id,
                    "name": meta["name"],
                    "category": meta["category"],
                    "tone": tone,
                    "hit_date": hit_days[-1],
                }
            )
    return active, "available"


@router.get("/panorama")
def research_panorama(
    start: date,
    end: date,
    codes: str | None = None,
    focus_code: str | None = None,
    valuation_metric: str = "pe",
):
    """返回同类比选与全市场机会扫描所需的一屏多维横向对比数据。"""
    from app.index_valuation import METRICS
    from app.index_valuation_routes import metric_rows
    from app.market_sentiment import FACTOR_KEYS
    from app.models import (
        EtfCatalogProfile,
        EtfFlowDaily,
        InstrumentVerifiedSuspension,
        MarketFearGreedDaily,
        MarketRegimeFactorDaily,
        NationalTeamDaily,
        ResearchIndex,
        SentimentCategory,
        SentimentDaily,
    )
    from app.research_compare import adjusted_trend_statistics, compare_observations

    if start > end or valuation_metric not in METRICS:
        raise HTTPException(422, "对比起止日期或估值指标无效")
    chosen = [item.strip() for item in codes.split(",") if item.strip()] if codes else None
    if chosen is not None and len(chosen) > 6:
        raise HTTPException(422, "图表同台对比最多选择六个对象")
    try:
        calendar, version = trading_days(start, end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if not calendar:
        raise HTTPException(422, "所选区间没有交易日")
    days = [date.fromisoformat(d) for d in calendar]

    with Session() as db:
        instruments, held, holdings_as_of = _universe(db)
        profiles = {
            row.instrument_code: row
            for row in db.scalars(select(EtfCatalogProfile))
        }
        sources = {
            row.instrument_code: row for row in db.scalars(select(BacktestSource))
        }
        index_links = {
            link.instrument_code: link.index_code
            for link in db.scalars(select(InstrumentIndexLink))
        }
        index_names = {
            row.index_code: row.index_name for row in db.scalars(select(ResearchIndex))
        }
        shared_by_index = {}
        for inst in instruments:
            idx_code = index_links.get(inst.code)
            if idx_code:
                shared_by_index.setdefault(idx_code, []).append(inst.code)

        # 读取截至 end 的 FundDB 最新份额流截面（含历史 7/30 日净变动）
        latest_flows = {}
        for row in db.scalars(
            select(EtfFlowDaily)
            .where(EtfFlowDaily.trade_date <= days[-1])
            .order_by(EtfFlowDaily.instrument_code, EtfFlowDaily.trade_date.desc())
        ):
            latest_flows.setdefault(row.instrument_code, row)

        # 读取国家队持仓序列用于最新值及同台序列对比
        nt_series = {inst.code: [] for inst in instruments}
        for row in db.scalars(
            select(NationalTeamDaily)
            .where(
                NationalTeamDaily.trade_date >= days[0],
                NationalTeamDaily.trade_date <= days[-1],
            )
            .order_by(NationalTeamDaily.trade_date)
        ):
            if row.instrument_code in nt_series:
                nt_series[row.instrument_code].append(
                    (row.trade_date, row.estimated_holding_pct)
                )
        nt_stats = compare_observations(nt_series, days)

        # 读取核验停牌日与历史日行情（为支持均线与因子预热，读取不早于 end-500 日历日或 start 更早段）
        suspensions = {}
        for row in db.scalars(
            select(InstrumentVerifiedSuspension).where(
                InstrumentVerifiedSuspension.trade_date <= days[-1]
            )
        ):
            if isinstance(row.sources, list) and len(row.sources) >= 2:
                suspensions.setdefault(row.instrument_code, []).append(row.trade_date)

        # 按区间与最长 250 日均线预热所需最早边界批量加载行情，避免扫描无关超早历史。
        candle_floor = min(days[0], days[-1]) - timedelta(days=450)
        candles_by_code = {inst.code: [] for inst in instruments}
        for row in db.scalars(
            select(Candle)
            .where(Candle.date >= candle_floor, Candle.date <= days[-1])
            .order_by(Candle.date)
        ):
            if row.code in candles_by_code:
                candles_by_code[row.code].append(row)

        # 关联指数五维估值（按 index_code 缓存并复用行集，避免重复查询）
        val_cache = {}
        raw_val_rows = {}
        for idx_code in set(index_links.values()):
            per_metric = {}
            idx_raw = []
            for key in METRICS:
                rows_list, ranks = metric_rows(db, idx_code, key)
                filtered = [
                    (r.trade_date, r.metric_value, r.value_status, rank)
                    for r, rank in zip(rows_list, ranks, strict=True)
                    if r.trade_date <= days[-1]
                ]
                for r_day, r_val, r_status, _ in filtered:
                    idx_raw.append(
                        {
                            "trade_date": str(r_day),
                            "metric_key": key,
                            "metric_value": str(r_val),
                            "value_status": r_status,
                        }
                    )
                latest_valid = next(
                    (item for item in reversed(filtered) if item[2] == "valid"), None
                )
                per_metric[key] = {
                    "latest_value": float(latest_valid[1]) if latest_valid else None,
                    "latest_rank": float(latest_valid[3])
                    if latest_valid and latest_valid[3] is not None
                    else None,
                    "as_of": str(latest_valid[0]) if latest_valid else None,
                    "points_by_day": {
                        r_day: float(r_rank)
                        for r_day, _, r_status, r_rank in filtered
                        if r_status == "valid" and r_rank is not None
                    },
                }
            val_cache[idx_code] = per_metric
            raw_val_rows[idx_code] = idx_raw

        market_fg_rows = list(
            db.scalars(
                select(MarketFearGreedDaily)
                .where(MarketFearGreedDaily.trade_date <= days[-1])
                .order_by(MarketFearGreedDaily.trade_date)
            )
        )
        market_rows_ctx = [
            {
                "trade_date": str(r.trade_date),
                "fear_greed_score": str(r.fear_greed_score),
            }
            for r in market_fg_rows
        ]

        # 确定默认图表选中集合：优先 explicit chosen；否则按 focus_code 同类；否则当前持仓或全部前6
        category_by_code = {
            inst.code: inst.research_category or "未分类" for inst in instruments
        }
        focus_cat = category_by_code.get(focus_code) if focus_code else None
        if chosen is not None:
            selected_codes = [c for c in chosen if c in category_by_code][:6]
        elif focus_code and focus_code in category_by_code:
            peers = [
                inst.code
                for inst in instruments
                if category_by_code[inst.code] == focus_cat and inst.code != focus_code
            ]
            selected_codes = [focus_code, *peers][:6]
        elif held:
            selected_codes = [inst.code for inst in instruments if inst.code in held][:6]
        else:
            selected_codes = [inst.code for inst in instruments[:6]]

        items = []
        series = []
        category_counts = {}
        for inst in instruments:
            code = inst.code
            cat = category_by_code[code]
            category_counts[cat] = category_counts.get(cat, 0) + 1
            profile = profiles.get(code)
            flow = latest_flows.get(code)
            source_row = sources.get(code)
            idx_code = index_links.get(code)
            idx_val = val_cache.get(idx_code, {}) if idx_code else {}
            adj_rows = [
                (c.date, c.adjusted_close)
                for c in candles_by_code[code]
            ]
            trend = adjusted_trend_statistics(
                adj_rows, days, verified_suspensions=suspensions.get(code, ())
            )
            signals, signal_status = _scan_recent_signals(
                candles_by_code[code],
                source_row,
                days[-1],
                raw_val_rows.get(idx_code, ()),
                market_rows_ctx,
            )

            mgmt_fee = (
                float(profile.management_fee_pct)
                if profile and profile.management_fee_pct is not None
                else None
            )
            custody_fee = (
                float(profile.custody_fee_pct)
                if profile and profile.custody_fee_pct is not None
                else None
            )
            total_fee = (
                round(mgmt_fee + custody_fee, 4)
                if mgmt_fee is not None and custody_fee is not None
                else None
            )
            nt_info = nt_stats.get(code, {})
            verified_through_end = bool(
                source_row and source_row.checked_through_date >= days[-1]
            )

            items.append(
                {
                    "code": code,
                    "name": inst.name,
                    "research_category": cat,
                    "held": code in held,
                    "index_code": idx_code,
                    "index_name": index_names.get(idx_code) if idx_code else None,
                    "shared_index_codes": shared_by_index.get(idx_code, [])
                    if idx_code
                    else [],
                    "tracking_index_name": profile.tracking_index_name
                    if profile
                    else None,
                    "management_fee_pct": mgmt_fee,
                    "custody_fee_pct": custody_fee,
                    "total_fee_pct": total_fee,
                    "aum_100m": float(flow.aum_100m)
                    if flow and flow.aum_100m is not None
                    else None,
                    "unit_shares_100m": float(flow.unit_shares_100m)
                    if flow and flow.unit_shares_100m is not None
                    else None,
                    "net_share_flow_7d_100m": float(flow.net_share_flow_7d_100m)
                    if flow and flow.net_share_flow_7d_100m is not None
                    else None,
                    "net_share_flow_30d_100m": float(flow.net_share_flow_30d_100m)
                    if flow and flow.net_share_flow_30d_100m is not None
                    else None,
                    "discount_premium_pct": float(flow.discount_premium_pct)
                    if flow and flow.discount_premium_pct is not None
                    else None,
                    "flow_as_of": str(flow.trade_date) if flow else None,
                    "national_team_pct": nt_info.get("latest"),
                    "national_team_as_of": str(nt_info["as_of"])
                    if nt_info.get("as_of")
                    else None,
                    "trend_status": trend["status"],
                    "return_pct": trend.get("change_pct"),
                    "max_drawdown_pct": trend.get("max_drawdown"),
                    "volatility_pct": trend.get("volatility"),
                    "ma_state": trend.get("ma_state"),
                    "trend_as_of": str(trend["as_of"]) if trend.get("as_of") else None,
                    "coverage_pct": trend.get("coverage_pct", 0.0),
                    "adjusted_basis_verified": verified_through_end,
                    "pe_percentile": idx_val.get("pe", {}).get("latest_rank"),
                    "pb_percentile": idx_val.get("pb", {}).get("latest_rank"),
                    "erp_value": idx_val.get("premium_diff", {}).get("latest_value"),
                    "dividend_yield_pct": idx_val.get("xilv", {}).get("latest_value"),
                    "roe_pct": idx_val.get("roe", {}).get("latest_value"),
                    "valuation_as_of": idx_val.get("pe", {}).get("as_of"),
                    "signals": signals,
                    "signal_status": signal_status,
                }
            )
            if code in selected_codes:
                val_map = idx_val.get(valuation_metric, {}).get("points_by_day", {})
                series.append(
                    {
                        "code": code,
                        "name": f"{code} · {inst.name}",
                        "research_category": cat,
                        "index_code": idx_code,
                        "trend_points": list(zip(calendar, trend.get("points", []), strict=True))
                        if trend["status"] == "available"
                        else [],
                        "drawdown_points": list(
                            zip(calendar, trend.get("drawdowns", []), strict=True)
                        )
                        if trend["status"] == "available"
                        else [],
                        "valuation_points": [
                            [day_str, val_map.get(day_obj)]
                            for day_str, day_obj in zip(calendar, days, strict=True)
                        ],
                        "national_team_points": [
                            [day_str, val]
                            for day_str, val in nt_info.get("points", [])
                        ],
                    }
                )

        # 按 selected_codes 顺序整理曲线图例
        series_map = {row["code"]: row for row in series}
        ordered_series = [series_map[c] for c in selected_codes if c in series_map]

        # 全市场及行业恐贪参考快照（严格截至 end）
        latest_fg = market_fg_rows[-1] if market_fg_rows else None
        regime_factors = {}
        for factor_key in FACTOR_KEYS:
            latest_reg = db.scalar(
                select(MarketRegimeFactorDaily)
                .where(
                    MarketRegimeFactorDaily.factor_key == factor_key,
                    MarketRegimeFactorDaily.trade_date <= days[-1],
                )
                .order_by(MarketRegimeFactorDaily.trade_date.desc())
                .limit(1)
            )
            regime_factors[factor_key] = {
                "label": latest_reg.factor_name if latest_reg else factor_key,
                "raw_value": float(latest_reg.raw_value)
                if latest_reg and latest_reg.raw_value is not None
                else None,
                "trade_date": str(latest_reg.trade_date) if latest_reg else None,
            }
        industry_sentiment = []
        for cat_row in db.scalars(
            select(SentimentCategory).order_by(SentimentCategory.category_key)
        ):
            latest_ind = db.scalar(
                select(SentimentDaily)
                .where(
                    SentimentDaily.category_key == cat_row.category_key,
                    SentimentDaily.trade_date <= days[-1],
                )
                .order_by(SentimentDaily.trade_date.desc())
                .limit(1)
            )
            label = (
                cat_row.snapshot_label
                if latest_ind
                and cat_row.snapshot_date == latest_ind.trade_date
                and cat_row.snapshot_score == latest_ind.fear_greed_score
                else None
            )
            industry_sentiment.append(
                {
                    "category_key": cat_row.category_key,
                    "category_name": cat_row.category_name,
                    "score": float(latest_ind.fear_greed_score) if latest_ind else None,
                    "label": label,
                    "trade_date": str(latest_ind.trade_date) if latest_ind else None,
                }
            )

        return {
            "start": days[0],
            "end": days[-1],
            "as_of": days[-1],
            "holdings_as_of": holdings_as_of,
            "categories": [
                {"name": name, "count": count}
                for name, count in sorted(category_counts.items())
            ],
            "universe": {
                "total": len(instruments),
                "held_count": len(held),
                "focus_code": focus_code if focus_code in category_by_code else None,
                "focus_category": focus_cat,
            },
            "selected_codes": selected_codes,
            "valuation_metric": valuation_metric,
            "items": items,
            "series": ordered_series,
            "market_sentiment": {
                "fear_greed_score": float(latest_fg.fear_greed_score)
                if latest_fg
                else None,
                "fear_greed_date": str(latest_fg.trade_date) if latest_fg else None,
                "regime_factors": regime_factors,
                "industries": industry_sentiment,
            },
            "meta": {
                "trend_basis": "基于本地已校验前复权收盘价（adjusted_close）计算累计强弱与回撤，跨越历史份额折算，仅作研究横向对比，不含实盘佣金滑点。",
                "valuation_basis": "关联指数截至评价日的本地十日历年因果分位；共享同一指数的 ETF 分位相同，不重复作为独立信息。",
                "flow_basis": "FundDB 规模、7/30 日份额变动及折溢价率按各自最新数据截止日展示，历史较短仅供观察。",
                "signal_basis": "原子因子近期命中仅反映客观价量与外部数据状态，不构成买卖建议。",
                "calendar_version": version,
            },
        }


@router.get("/object")
def research_object(object_type: str, code: str):
    """以可交易ETF汇总摘要；旧指数请求映射至关联ETF，并保留来源提示。"""
    from app.account_routes import holdings
    from app.index_valuation_routes import overview
    from app.models import (
        AccountEntrust,
        EtfCatalogProfile,
        InstrumentIndexLink,
        NationalTeamDaily,
        NationalTeamInstrument,
    )
    from app.sentiment_routes import categories

    if object_type not in ("etf", "index"):
        raise HTTPException(422, "研究对象类型无效")
    redirected_from = None
    with Session() as db:
        if object_type == "index":
            instruments, held, _ = _universe(db)
            linked_codes = set(
                db.scalars(
                    select(InstrumentIndexLink.instrument_code).where(
                        InstrumentIndexLink.index_code == code
                    )
                )
            )
            candidates = sorted(
                (item.code for item in instruments if item.code in linked_codes),
                key=lambda candidate: (candidate not in held, candidate),
            )
            if not candidates:
                raise HTTPException(
                    404, "该指数没有关联的配置内ETF，不能作为独立研究对象"
                )
            redirected_from = {"type": "index", "code": code}
            object_type, code = "etf", candidates[0]
        item = db.get(Instrument, code)
        if not item:
            raise HTTPException(404, "ETF不在当前配置范围内")
        links = list(
            db.scalars(
                select(InstrumentIndexLink).where(
                    InstrumentIndexLink.instrument_code == code
                )
            )
        )
        index_code = links[0].index_code if links else None
        latest_prices = list(
            db.scalars(
                select(Candle)
                .where(Candle.code == code)
                .order_by(Candle.date.desc())
                .limit(2)
            )
        )
        price_summary = {
            "value": latest_prices[0].close if latest_prices else None,
            "as_of": latest_prices[0].date if latest_prices else None,
            "change_pct": float(
                (latest_prices[0].close / latest_prices[1].close - 1) * 100
            )
            if len(latest_prices) == 2 and latest_prices[1].close > 0
            else None,
        }
        valuations = next(
            (r for r in overview()["indices"] if r["index_code"] == index_code), None
        )
        linked = []
        for link in links:
            nation_row = db.scalar(
                select(NationalTeamDaily)
                .where(NationalTeamDaily.instrument_code == link.instrument_code)
                .order_by(NationalTeamDaily.trade_date.desc())
                .limit(1)
            )
            linked.append(
                {
                    "code": link.instrument_code,
                    "name": db.get(Instrument, link.instrument_code).name,
                    "national_team_ratio": nation_row.estimated_holding_pct
                    if nation_row
                    else None,
                    "national_team_as_of": nation_row.trade_date
                    if nation_row
                    else None,
                }
            )
        holding_data = holdings()
        holding = (
            next(
                (
                    h
                    for h in holding_data["items"]
                    if h["instrument_code"] == code and h["current_amount"] > 0
                ),
                None,
            )
            if holding_data
            else None
        )
        count = db.scalar(
            select(func.count())
            .select_from(AccountEntrust)
            .where(
                AccountEntrust.instrument_code == code,
                AccountEntrust.account_id == 1,
                AccountEntrust.business_amount > 0,
            )
        )
        nation = db.get(NationalTeamInstrument, code)
        profile = db.get(EtfCatalogProfile, code)
        latest = (
            db.scalar(
                select(NationalTeamDaily)
                .where(NationalTeamDaily.instrument_code == code)
                .order_by(NationalTeamDaily.trade_date.desc())
                .limit(1)
            )
            if nation
            else None
        )
        candidates = [code]
        eligibility = []
        for candidate in candidates:
            source = db.get(BacktestSource, candidate)
            last = db.scalar(
                select(Candle)
                .where(Candle.code == candidate)
                .order_by(Candle.date.desc())
                .limit(1)
            )
            eligibility.append(
                {
                    "code": candidate,
                    "status": "available"
                    if source and last and source.checked_through_date >= last.date
                    else "needs_validation",
                    "reason": "具体区间仍须通过日历、预热与权益校验"
                    if source and last and source.checked_through_date >= last.date
                    else "需要行情或更新权益核验",
                }
            )
        return {
            "object": {
                "type": object_type,
                "code": code,
                "name": item.name,
            },
            "redirected_from": redirected_from,
            "linked": {
                "index_code": index_code,
                "instruments": linked,
                "national_team_tracked": bool(nation),
            },
            "summary": {
                "price": price_summary,
                "valuation": valuations,
                "holding": holding,
                "investment_status": "not_synced"
                if holding_data and holding_data["as_of"] is None
                else "holding"
                if holding
                else "closed"
                if count
                else "not_traded",
                "holdings_as_of": holding_data["as_of"] if holding_data else None,
                "trade_count": count,
                "national_team": {
                    "ratio": latest.estimated_holding_pct if latest else None,
                    "as_of": latest.trade_date if latest else None,
                },
                "sentiment": categories(),
                "catalog_profile": {
                    "fund_full_name": profile.fund_full_name,
                    "category_primary": profile.category_primary,
                    "category_tag": profile.category_tag,
                    "tracking_index_code": profile.tracking_index_code,
                    "tracking_index_name": profile.tracking_index_name,
                    "index_corr": float(profile.index_corr)
                    if profile.index_corr is not None
                    else None,
                    "setup_date": profile.setup_date,
                    "management_fee_pct": float(profile.management_fee_pct)
                    if profile.management_fee_pct is not None
                    else None,
                    "custody_fee_pct": float(profile.custody_fee_pct)
                    if profile.custody_fee_pct is not None
                    else None,
                }
                if profile
                else None,
                "factors": {"status": "not_implemented"},
            },
            "eligibility": eligibility,
            "warnings": (
                [
                    "旧指数链接已映射至关联ETF；指数仅提供因子来源，可在ETF列表切换其他关联标的。"
                ]
                if redirected_from
                else []
            )
            + [
                "行业恐贪仅作市场背景，未建立直接映射",
                "当前快照不是历史时点持仓；国家队比例不代表个人持仓",
            ],
        }
