import { useMemo, useState } from "react";
import AppLink from "../components/AppLink";
import ChartCaption from "../components/ChartCaption";
import ResearchChart from "../components/ResearchChart";
import { journeyUrl } from "../lib/strategyJourney";
import { dateAgo, metrics, number, useResearchQuery } from "../lib/research";
import { useApiResource } from "../lib/useApiResource";

type FactorSignal = {
  id: string;
  name: string;
  category: string;
  tone: "opportunity" | "risk" | "neutral";
  hit_date: string;
};

type PanoramaItem = {
  code: string;
  name: string;
  research_category: string;
  held: boolean;
  index_code: string | null;
  index_name: string | null;
  shared_index_codes: string[];
  tracking_index_name: string | null;
  management_fee_pct: number | null;
  custody_fee_pct: number | null;
  total_fee_pct: number | null;
  aum_100m: number | null;
  unit_shares_100m: number | null;
  net_share_flow_7d_100m: number | null;
  net_share_flow_30d_100m: number | null;
  discount_premium_pct: number | null;
  flow_as_of: string | null;
  national_team_pct: number | null;
  national_team_as_of: string | null;
  trend_status: string;
  return_pct: number | null;
  max_drawdown_pct: number | null;
  volatility_pct: number | null;
  ma_state?: Record<string, string>;
  trend_as_of: string | null;
  coverage_pct: number;
  adjusted_basis_verified: boolean;
  pe_percentile: number | null;
  pb_percentile: number | null;
  erp_value: number | null;
  dividend_yield_pct: number | null;
  roe_pct: number | null;
  valuation_as_of: string | null;
  signals: FactorSignal[];
  signal_status: string;
};

type PanoramaSeries = {
  code: string;
  name: string;
  research_category: string;
  index_code: string | null;
  trend_points: [string, number][];
  drawdown_points: [string, number][];
  valuation_points: [string, number | null][];
  national_team_points: [string, number | null][];
};

type PanoramaResult = {
  start: string;
  end: string;
  as_of: string;
  holdings_as_of: string | null;
  categories: { name: string; count: number }[];
  universe: {
    total: number;
    held_count: number;
    focus_code: string | null;
    focus_category: string | null;
  };
  selected_codes: string[];
  valuation_metric: string;
  items: PanoramaItem[];
  series: PanoramaSeries[];
  market_sentiment: {
    fear_greed_score: number | null;
    fear_greed_date: string | null;
    regime_factors: Record<
      string,
      { label: string; raw_value: number | null; trade_date: string | null }
    >;
    industries: {
      category_key: string;
      category_name: string;
      score: number | null;
      label: string | null;
      trade_date: string | null;
    }[];
  };
  meta: {
    trend_basis: string;
    valuation_basis: string;
    flow_basis: string;
    signal_basis: string;
    calendar_version: string;
  };
};

type PresetMode = "same_category" | "all" | "held" | "category";
type OpportunityFilter = "all" | "low_valuation" | "bottom_signal" | "inflow";
type ChartMode = "trend" | "drawdown" | "valuation" | "national";
type SortKey =
  | "code"
  | "return_pct"
  | "max_drawdown_pct"
  | "volatility_pct"
  | "pe_percentile"
  | "erp_value"
  | "total_fee_pct"
  | "aum_100m"
  | "net_share_flow_7d_100m"
  | "discount_premium_pct"
  | "national_team_pct";

const CHART_MODES: { key: ChartMode; label: string }[] = [
  { key: "trend", label: "累计强弱（前复权=100）" },
  { key: "drawdown", label: "同期回撤（%）" },
  { key: "valuation", label: "估值分位（%）" },
  { key: "national", label: "国家队比例（%）" },
];

const OPPORTUNITY_FILTERS: { key: OpportunityFilter; label: string }[] = [
  { key: "all", label: "全部状态" },
  { key: "low_valuation", label: "低估值 / 高性价比" },
  { key: "bottom_signal", label: "近期止跌 / 底确认" },
  { key: "inflow", label: "近7日份额净申购" },
];

function signedPercent(value: number | null | undefined, digits = 2) {
  if (value == null || !Number.isFinite(value)) return "—";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(digits)}%`;
}

function signedNumber(value: number | null | undefined, digits = 2) {
  if (value == null || !Number.isFinite(value)) return "—";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(digits)}`;
}

function colorClass(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value) || value === 0) return "";
  return value > 0 ? "market-up" : "market-down";
}

function isLowValuation(item: PanoramaItem) {
  return (
    (item.pe_percentile != null && item.pe_percentile <= 30) ||
    (item.pb_percentile != null && item.pb_percentile <= 30) ||
    item.signals.some(
      (s) => s.id === "valuation_low_percentile" || s.id === "erp_high_percentile",
    )
  );
}

function hasBottomSignal(item: PanoramaItem) {
  return item.signals.some(
    (s) => s.id === "oversold_recovery" || s.id === "turning_bottom",
  );
}

export default function Compare({ theme }: { theme: string }) {
  const rawParams = new URLSearchParams(location.search);
  const initialFocus = rawParams.get("code") ?? "";
  const defaultShowSentiment = rawParams.get("dimension") === "sentiment";
  const [query, update] = useResearchQuery({
    start: dateAgo(365),
    end: dateAgo(1),
    codes: "",
    metric: "pe",
    code: initialFocus,
    preset: initialFocus ? "same_category" : "all",
    category: "",
    opportunity: "all",
  });
  const { start, end } = query;
  const focusCode = query.code || "";
  const metric = metrics[query.metric] ? query.metric : "pe";
  const chartMetric = query.codes;
  const apiParams = new URLSearchParams({
    start,
    end,
    valuation_metric: metric,
  });
  if (focusCode) apiParams.set("focus_code", focusCode);
  if (chartMetric && chartMetric !== "none") apiParams.set("codes", chartMetric);
  const endpoint =
    start && end && start <= end ? `/research/panorama?${apiParams}` : null;
  const resource = useApiResource<PanoramaResult>(endpoint);
  const data = resource.data;

  const [chartMode, setChartMode] = useState<ChartMode>("trend");
  const [sortKey, setSortKey] = useState<SortKey>("return_pct");
  const [ascending, setAscending] = useState(false);

  const validPreset: PresetMode =
    query.preset === "same_category" && data?.universe.focus_category
      ? "same_category"
      : query.preset === "held" || query.preset === "category" || query.preset === "all"
        ? (query.preset as PresetMode)
        : data?.universe.focus_category
          ? "same_category"
          : "all";
  const opportunity: OpportunityFilter = OPPORTUNITY_FILTERS.some(
    (item) => item.key === query.opportunity,
  )
    ? (query.opportunity as OpportunityFilter)
    : "all";

  const selectedCodes =
    chartMetric === "none"
      ? []
      : data?.selected_codes ?? (chartMetric ? chartMetric.split(",").filter(Boolean) : []);

  const filteredItems = useMemo(() => {
    const base = data?.items ?? [];
    const byScope = base.filter((item) => {
      if (validPreset === "same_category" && data?.universe.focus_category) {
        return item.research_category === data.universe.focus_category;
      }
      if (validPreset === "held") return item.held;
      if (validPreset === "category" && query.category) {
        return item.research_category === query.category;
      }
      return true;
    });
    const byOpportunity = byScope.filter((item) => {
      if (opportunity === "low_valuation") return isLowValuation(item);
      if (opportunity === "bottom_signal") return hasBottomSignal(item);
      if (opportunity === "inflow") {
        return item.net_share_flow_7d_100m != null && item.net_share_flow_7d_100m > 0;
      }
      return true;
    });
    return [...byOpportunity].sort((a, b) => {
      if (sortKey === "code") {
        return ascending
          ? a.code.localeCompare(b.code)
          : b.code.localeCompare(a.code);
      }
      const va = a[sortKey];
      const vb = b[sortKey];
      if (va == null && vb == null) return a.code.localeCompare(b.code);
      if (va == null) return 1;
      if (vb == null) return -1;
      return ascending ? va - vb : vb - va;
    });
  }, [data, validPreset, query.category, opportunity, sortKey, ascending]);

  function toggleSort(key: SortKey) {
    if (sortKey === key) {
      setAscending(!ascending);
    } else {
      setSortKey(key);
      setAscending(key === "total_fee_pct" || key === "pe_percentile" || key === "code");
    }
  }

  function applyPreset(nextPreset: PresetMode, nextCategory = "") {
    if (!data) {
      update({ preset: nextPreset, category: nextCategory });
      return;
    }
    const nextList = data.items.filter((item) => {
      if (nextPreset === "same_category" && data.universe.focus_category) {
        return item.research_category === data.universe.focus_category;
      }
      if (nextPreset === "held") return item.held;
      if (nextPreset === "category" && nextCategory) {
        return item.research_category === nextCategory;
      }
      return true;
    });
    const autoCodes =
      nextPreset === "same_category" && focusCode
        ? [focusCode, ...nextList.filter((i) => i.code !== focusCode).map((i) => i.code)].slice(0, 6)
        : nextList.slice(0, 6).map((i) => i.code);
    update({
      preset: nextPreset,
      category: nextCategory,
      codes: autoCodes.length ? autoCodes.join(",") : "none",
    });
  }

  function toggleChartCode(targetCode: string) {
    if (selectedCodes.includes(targetCode)) {
      const next = selectedCodes.filter((c) => c !== targetCode);
      update({ codes: next.length ? next.join(",") : "none" });
      return;
    }
    if (selectedCodes.length >= 6) return;
    update({ codes: [...selectedCodes, targetCode].join(",") });
  }

  function pickVisibleTop6() {
    const top = filteredItems.slice(0, 6).map((item) => item.code);
    update({ codes: top.length ? top.join(",") : "none" });
  }

  const chartSeries = useMemo(() => {
    const rows = data?.series ?? [];
    if (chartMode === "drawdown") {
      return rows.map((row) => ({ name: row.name, points: row.drawdown_points }));
    }
    if (chartMode === "valuation") {
      return rows.map((row) => ({ name: row.name, points: row.valuation_points }));
    }
    if (chartMode === "national") {
      return rows.map((row) => ({ name: row.name, points: row.national_team_points }));
    }
    return rows.map((row) => ({ name: row.name, points: row.trend_points }));
  }, [data, chartMode]);

  const chartUnit =
    chartMode === "trend"
      ? "前复权指数（起点=100）"
      : chartMode === "drawdown"
        ? "区间回撤（%）"
        : chartMode === "valuation"
          ? `${metrics[metric].name}（本地分位 %）`
          : "国家队估算比例（%）";

  const focusItem = data?.items.find((item) => item.code === focusCode);

  return (
    <>
      <header className="page-header">
        <div>
          <AppLink
            className="back-link"
            href={journeyUrl("etfs", focusCode || undefined, { start, end, detail: "overview" })}
          >
            返回 ETF 研究
          </AppLink>
          <h1>横向对比</h1>
          <p>同类比选（费率 / 规模 / 折溢价 / 跟踪强弱）与全市场机会扫描（估值水位 / 原子因子 / 资金流）</p>
        </div>
      </header>

      <section className="panel research-chart-panel integrated-research">
        <div className="chart-toolbar">
          <div className="range-buttons" role="group" aria-label="快捷对比场景">
            {focusItem && (
              <button
                type="button"
                aria-pressed={validPreset === "same_category"}
                onClick={() => applyPreset("same_category")}
              >
                与 {focusItem.code} 同类（{focusItem.research_category}）
              </button>
            )}
            <button
              type="button"
              aria-pressed={validPreset === "all"}
              onClick={() => applyPreset("all")}
            >
              全市场扫描（{data?.universe.total ?? 0}只）
            </button>
            <button
              type="button"
              aria-pressed={validPreset === "held"}
              onClick={() => applyPreset("held")}
            >
              当前正持仓（{data?.universe.held_count ?? 0}只）
            </button>
            {!!data?.categories.length && (
              <label>
                分类筛选{" "}
                <select
                  aria-label="研究分类筛选"
                  value={validPreset === "category" ? query.category : ""}
                  onChange={(e) =>
                    e.target.value
                      ? applyPreset("category", e.target.value)
                      : applyPreset("all")
                  }
                >
                  <option value="">选择研究分类…</option>
                  {data.categories.map((cat) => (
                    <option key={cat.name} value={cat.name}>
                      {cat.name}（{cat.count}只）
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>

          <div className="date-controls">
            <div className="range-buttons" role="group" aria-label="快捷日期区间">
              {[
                { label: "3M", days: 90 },
                { label: "6M", days: 180 },
                { label: "1Y", days: 365 },
                { label: "3Y", days: 1095 },
              ].map((item) => {
                const targetStart = dateAgo(item.days);
                const targetEnd = dateAgo(1);
                return (
                  <button
                    key={item.label}
                    type="button"
                    aria-pressed={start === targetStart && end === targetEnd}
                    onClick={() => update({ start: targetStart, end: targetEnd })}
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>
            <label>
              起始{" "}
              <input
                type="date"
                value={start}
                onChange={(e) => update({ start: e.target.value })}
              />
            </label>
            <label>
              截止{" "}
              <input
                type="date"
                value={end}
                onChange={(e) => update({ end: e.target.value })}
              />
            </label>
          </div>
        </div>

        <div className="compare-opportunity-bar">
          <div className="range-buttons" role="group" aria-label="机会状态筛选">
            {OPPORTUNITY_FILTERS.map((item) => (
              <button
                key={item.key}
                type="button"
                aria-pressed={opportunity === item.key}
                onClick={() => update({ opportunity: item.key })}
              >
                {item.label}
              </button>
            ))}
          </div>

          <div className="compare-selected-strip" aria-label="图上已选对比标的">
            <span className="muted">图上对比（{selectedCodes.length}/6）：</span>
            {selectedCodes.length === 0 && <span className="muted">暂未勾选，请点击下表复选框添加</span>}
            {selectedCodes.map((code) => {
              const found = data?.items.find((row) => row.code === code);
              return (
                <button
                  key={code}
                  type="button"
                  className="compare-chip"
                  onClick={() => toggleChartCode(code)}
                  title="点击移出图表对比"
                >
                  <span className="mono">{code}</span>
                  {found ? ` · ${found.name}` : ""} ×
                </button>
              );
            })}
            {filteredItems.length > 0 && (
              <button type="button" onClick={pickVisibleTop6}>
                代入当前列表前 {Math.min(6, filteredItems.length)} 只
              </button>
            )}
            {selectedCodes.length > 0 && (
              <button type="button" onClick={() => update({ codes: "none" })}>
                清空图线
              </button>
            )}
          </div>
        </div>

        {!start || !end || start > end ? (
          <div className="empty" role="alert">请选择有效日期区间</div>
        ) : resource.loading && !data ? (
          <div className="empty" role="status">正在加载多维横向全景与因子扫描…</div>
        ) : resource.error ? (
          <div className="empty" role="alert">
            {resource.error} <button onClick={resource.retry}>重试</button>
          </div>
        ) : data && (
          <>
            <div className="quote-strip">
              <div>
                <span>对比区间</span>
                <strong className="mono">{data.start} — {data.end}</strong>
              </div>
              <div>
                <span>当前筛选标的</span>
                <strong>{filteredItems.length} / {data.universe.total} 只</strong>
              </div>
              <div>
                <span>持仓快照</span>
                <strong className="mono">{data.holdings_as_of ?? "未同步"}</strong>
              </div>
              {data.market_sentiment.fear_greed_score != null && (
                <div>
                  <span>全市场恐贪（{data.market_sentiment.fear_greed_date}）</span>
                  <strong className="mono">{number(data.market_sentiment.fear_greed_score, 1)}</strong>
                </div>
              )}
            </div>

            <div className="chart-toolbar">
              <div className="range-buttons" role="group" aria-label="对比图表视角">
                {CHART_MODES.map((mode) => (
                  <button
                    key={mode.key}
                    type="button"
                    aria-pressed={chartMode === mode.key}
                    onClick={() => setChartMode(mode.key)}
                  >
                    {mode.label}
                  </button>
                ))}
              </div>
              {chartMode === "valuation" && (
                <label>
                  估值指标{" "}
                  <select
                    aria-label="估值指标"
                    value={metric}
                    onChange={(e) => update({ metric: e.target.value })}
                  >
                    {Object.entries(metrics).map(([key, value]) => (
                      <option key={key} value={key}>{value.name}</option>
                    ))}
                  </select>
                </label>
              )}
            </div>

            {selectedCodes.length > 0 ? (
              <ResearchChart
                theme={theme}
                unit={chartUnit}
                bounded={chartMode === "valuation" || chartMode === "national"}
                series={chartSeries}
              />
            ) : (
              <div className="empty">当前未选图线对象，可在下方表格点击任意 ETF 左侧复选框加入对比。</div>
            )}

            <ChartCaption
              title={`对比口径：${chartUnit}`}
              meta={`${data.meta.trend_basis} ${chartMode === "valuation" ? data.meta.valuation_basis : ""}`}
            />

            <h2>多维全景总表（点击列头排序，勾选加入上方对比图）</h2>
            {filteredItems.length === 0 ? (
              <div className="empty">
                {validPreset === "held"
                  ? "暂无当前正持仓 ETF，请同步账户或切换「全市场扫描」。"
                  : "当前筛选条件下暂无符合的 ETF，请放宽条件重试。"}
              </div>
            ) : (
              <div className="table-scroll">
                <table aria-label="ETF多维全景对比表">
                  <thead>
                    <tr>
                      <th>图选 / ETF</th>
                      <th aria-sort={sortKey === "return_pct" ? (ascending ? "ascending" : "descending") : "none"}>
                        <button type="button" onClick={() => toggleSort("return_pct")}>
                          区间涨跌 {sortKey === "return_pct" ? (ascending ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th aria-sort={sortKey === "max_drawdown_pct" ? (ascending ? "ascending" : "descending") : "none"}>
                        <button type="button" onClick={() => toggleSort("max_drawdown_pct")}>
                          最大回撤 {sortKey === "max_drawdown_pct" ? (ascending ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th>波动 / 均线</th>
                      <th aria-sort={sortKey === "pe_percentile" ? (ascending ? "ascending" : "descending") : "none"}>
                        <button type="button" onClick={() => toggleSort("pe_percentile")}>
                          PE分位 / ERP / 股息 {sortKey === "pe_percentile" ? (ascending ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th aria-sort={sortKey === "total_fee_pct" ? (ascending ? "ascending" : "descending") : "none"}>
                        <button type="button" onClick={() => toggleSort("total_fee_pct")}>
                          总费率 / 规模 {sortKey === "total_fee_pct" ? (ascending ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th aria-sort={sortKey === "net_share_flow_7d_100m" ? (ascending ? "ascending" : "descending") : "none"}>
                        <button type="button" onClick={() => toggleSort("net_share_flow_7d_100m")}>
                          7日份额 / 折溢价 {sortKey === "net_share_flow_7d_100m" ? (ascending ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th aria-sort={sortKey === "national_team_pct" ? (ascending ? "ascending" : "descending") : "none"}>
                        <button type="button" onClick={() => toggleSort("national_team_pct")}>
                          国家队% {sortKey === "national_team_pct" ? (ascending ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th>近期因子状态（观察）</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredItems.map((item) => {
                      const inChart = selectedCodes.includes(item.code);
                      const isFocus = item.code === focusCode;
                      return (
                        <tr key={item.code} className={isFocus ? "compare-focus-row" : undefined}>
                          <td>
                            <div className="compare-etf-cell">
                              <input
                                type="checkbox"
                                aria-label={`在图表中对比 ${item.code} ${item.name}`}
                                checked={inChart}
                                disabled={!inChart && selectedCodes.length >= 6}
                                onChange={() => toggleChartCode(item.code)}
                              />
                              <div>
                                <AppLink href={journeyUrl("etfs", item.code, { detail: "overview", start, end })}>
                                  <span className="mono">{item.code}</span> · {item.name}
                                </AppLink>
                                <small className="subtext">
                                  {item.research_category}
                                  {item.held ? " · 持仓" : ""}
                                  {item.tracking_index_name ? ` · 跟踪：${item.tracking_index_name}` : ""}
                                </small>
                                {item.index_code && (
                                  <small className="subtext">
                                    估值源：{item.index_name ?? ""} {item.index_code}
                                    {item.shared_index_codes.length > 1
                                      ? `（共享：${item.shared_index_codes.filter((c) => c !== item.code).join("、")}）`
                                      : ""}
                                  </small>
                                )}
                              </div>
                            </div>
                          </td>
                          <td className={`number mono ${colorClass(item.return_pct)}`}>
                            {item.trend_status === "available"
                              ? signedPercent(item.return_pct)
                              : "数据不足"}
                            <small className="subtext">
                              覆盖 {number(item.coverage_pct, 0)}%
                            </small>
                          </td>
                          <td className="number mono market-down">
                            {item.max_drawdown_pct != null ? `${item.max_drawdown_pct.toFixed(2)}%` : "—"}
                          </td>
                          <td className="number">
                            <span className="mono">
                              {item.volatility_pct != null ? `${item.volatility_pct.toFixed(1)}%` : "—"}
                            </span>
                            <small className="subtext">
                              20 {item.ma_state?.["20"] ?? "—"} / 60 {item.ma_state?.["60"] ?? "—"} / 250 {item.ma_state?.["250"] ?? "—"}
                            </small>
                          </td>
                          <td className="number">
                            <span className="mono">
                              {item.pe_percentile != null ? `${item.pe_percentile.toFixed(1)}%` : "—"}
                            </span>
                            <small className="subtext mono">
                              ERP {signedNumber(item.erp_value, 2)} · 息 {item.dividend_yield_pct != null ? `${item.dividend_yield_pct.toFixed(2)}%` : "—"}
                            </small>
                          </td>
                          <td className="number">
                            <span className="mono">
                              {item.total_fee_pct != null ? `${item.total_fee_pct.toFixed(2)}%` : "—"}
                            </span>
                            <small className="subtext mono">
                              {item.aum_100m != null ? `${item.aum_100m.toFixed(1)} 亿` : "规模暂无"}
                            </small>
                          </td>
                          <td className="number">
                            <span className={`mono ${colorClass(item.net_share_flow_7d_100m)}`}>
                              {item.net_share_flow_7d_100m != null
                                ? `${signedNumber(item.net_share_flow_7d_100m, 2)}亿`
                                : "—"}
                            </span>
                            <small className="subtext mono">
                              折溢 {signedPercent(item.discount_premium_pct, 2)}
                            </small>
                          </td>
                          <td className="number mono">
                            {item.national_team_pct != null ? `${item.national_team_pct.toFixed(2)}%` : "—"}
                            <small className="subtext">{item.national_team_as_of ?? ""}</small>
                          </td>
                          <td>
                            {item.signals.length > 0 ? (
                              <div className="compare-signal-list">
                                {item.signals.map((sig) => (
                                  <span
                                    key={sig.id}
                                    className={`badge ${sig.tone === "opportunity" ? "success" : sig.tone === "risk" ? "warning" : "info"}`}
                                    title={`${sig.category} · 命中日 ${sig.hit_date}`}
                                  >
                                    {sig.name}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <span className="muted">
                                {item.signal_status === "available" ? "近期无显著信号" : "预热/权益不足"}
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <details open={defaultShowSentiment}>
              <summary>全市场与行业恐贪温度参考（独立背景，不参与 ETF 排名）</summary>
              <div className="quote-strip" style={{ marginTop: 12 }}>
                <div>
                  <span>全市场恐贪（{data.market_sentiment.fear_greed_date ?? "—"}）</span>
                  <strong className="mono">{number(data.market_sentiment.fear_greed_score, 1)}</strong>
                </div>
                {Object.entries(data.market_sentiment.regime_factors).map(([key, item]) => (
                  <div key={key}>
                    <span>{item.label}</span>
                    <strong className="mono">{number(item.raw_value, 2)}</strong>
                  </div>
                ))}
              </div>
              <div className="table-scroll" style={{ marginTop: 12 }}>
                <table aria-label="行业恐贪参考">
                  <thead>
                    <tr>
                      <th>行业类别</th>
                      <th>恐贪分数</th>
                      <th>源标签</th>
                      <th>源日期</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.market_sentiment.industries.map((ind) => (
                      <tr key={ind.category_key}>
                        <td>{ind.category_name}</td>
                        <td className="number mono">{number(ind.score, 1)}</td>
                        <td>{ind.label ?? "暂无"}</td>
                        <td className="mono">{ind.trade_date ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted" style={{ marginTop: 8 }}>
                {data.meta.flow_basis} {data.meta.signal_basis}
              </p>
            </details>
          </>
        )}
      </section>
    </>
  );
}
