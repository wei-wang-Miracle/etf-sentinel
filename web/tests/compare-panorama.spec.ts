import { expect, json, test } from "./fixtures";

const panoramaPayload = {
  start: "2025-12-03",
  end: "2026-12-02",
  as_of: "2026-12-02",
  holdings_as_of: "2026-11-30",
  categories: [
    { name: "创业板", count: 2 },
    { name: "大盘宽基", count: 1 },
  ],
  universe: {
    total: 3,
    held_count: 1,
    focus_code: "159205",
    focus_category: "创业板",
  },
  selected_codes: ["159205", "159915"],
  valuation_metric: "pe",
  items: [
    {
      code: "159205",
      name: "创业板ETF东财",
      research_category: "创业板",
      held: false,
      index_code: "399006.SZ",
      index_name: "创业板指",
      shared_index_codes: ["159205"],
      tracking_index_name: "创业板指数",
      management_fee_pct: 0.15,
      custody_fee_pct: 0.05,
      total_fee_pct: 0.2,
      aum_100m: 28.7,
      unit_shares_100m: 23.5,
      net_share_flow_7d_100m: 0.02,
      net_share_flow_30d_100m: 0.5,
      discount_premium_pct: -0.02,
      flow_as_of: "2026-12-02",
      national_team_pct: null,
      national_team_as_of: null,
      trend_status: "available",
      return_pct: -17.46,
      max_drawdown_pct: -49.74,
      volatility_pct: 28.5,
      ma_state: { "20": "高于", "60": "不高于", "250": "不高于" },
      trend_as_of: "2026-12-02",
      coverage_pct: 100.0,
      adjusted_basis_verified: true,
      pe_percentile: 6.9,
      pb_percentile: 12.1,
      erp_value: 2.03,
      dividend_yield_pct: 0.85,
      roe_pct: 14.2,
      valuation_as_of: "2026-12-02",
      signals: [
        { id: "turning_bottom", name: "阶段底部确认", category: "结构确认", tone: "opportunity", hit_date: "2026-12-01" },
        { id: "valuation_low_percentile", name: "关联指数低估值保护", category: "估值背景", tone: "opportunity", hit_date: "2026-12-02" },
      ],
      signal_status: "available",
    },
    {
      code: "159915",
      name: "易方达创业板ETF",
      research_category: "创业板",
      held: false,
      index_code: null,
      index_name: null,
      shared_index_codes: [],
      tracking_index_name: "创业板指数",
      management_fee_pct: 0.15,
      custody_fee_pct: 0.05,
      total_fee_pct: 0.2,
      aum_100m: 1477.62,
      unit_shares_100m: 810.0,
      net_share_flow_7d_100m: 24.5,
      net_share_flow_30d_100m: 50.1,
      discount_premium_pct: 0.04,
      flow_as_of: "2026-12-02",
      national_team_pct: 2.15,
      national_team_as_of: "2026-12-02",
      trend_status: "available",
      return_pct: -17.19,
      max_drawdown_pct: -49.97,
      volatility_pct: 28.6,
      ma_state: { "20": "高于", "60": "不高于", "250": "不高于" },
      trend_as_of: "2026-12-02",
      coverage_pct: 100.0,
      adjusted_basis_verified: true,
      pe_percentile: null,
      pb_percentile: null,
      erp_value: null,
      dividend_yield_pct: null,
      roe_pct: null,
      valuation_as_of: null,
      signals: [],
      signal_status: "available",
    },
    {
      code: "510300",
      name: "沪深300ETF",
      research_category: "大盘宽基",
      held: true,
      index_code: "000300.SH",
      index_name: "沪深300",
      shared_index_codes: ["510300"],
      tracking_index_name: "沪深300指数",
      management_fee_pct: 0.15,
      custody_fee_pct: 0.05,
      total_fee_pct: 0.2,
      aum_100m: 2333.38,
      unit_shares_100m: 500.0,
      net_share_flow_7d_100m: -3.2,
      net_share_flow_30d_100m: -10.5,
      discount_premium_pct: -0.01,
      flow_as_of: "2026-12-02",
      national_team_pct: 12.5,
      national_team_as_of: "2026-12-02",
      trend_status: "available",
      return_pct: -8.31,
      max_drawdown_pct: -22.24,
      volatility_pct: 16.4,
      ma_state: { "20": "高于", "60": "高于", "250": "高于" },
      trend_as_of: "2026-12-02",
      coverage_pct: 100.0,
      adjusted_basis_verified: true,
      pe_percentile: 45.2,
      pb_percentile: 38.0,
      erp_value: 4.8,
      dividend_yield_pct: 2.9,
      roe_pct: 10.5,
      valuation_as_of: "2026-12-02",
      signals: [],
      signal_status: "available",
    },
  ],
  series: [
    {
      code: "159205",
      name: "159205 · 创业板ETF东财",
      research_category: "创业板",
      index_code: "399006.SZ",
      trend_points: [["2025-12-03", 100], ["2026-12-02", 82.54]],
      drawdown_points: [["2025-12-03", 0], ["2026-12-02", -49.74]],
      valuation_points: [["2025-12-03", 15], ["2026-12-02", 6.9]],
      national_team_points: [],
    },
    {
      code: "159915",
      name: "159915 · 易方达创业板ETF",
      research_category: "创业板",
      index_code: null,
      trend_points: [["2025-12-03", 100], ["2026-12-02", 82.81]],
      drawdown_points: [["2025-12-03", 0], ["2026-12-02", -49.97]],
      valuation_points: [["2025-12-03", null], ["2026-12-02", null]],
      national_team_points: [["2026-01-05", 2.0], ["2026-12-02", 2.15]],
    },
  ],
  market_sentiment: {
    fear_greed_score: 27.46,
    fear_greed_date: "2026-12-02",
    regime_factors: {
      volatility: { label: "指数波动：50ETF期权波动率", raw_value: 14.35, trade_date: "2026-12-02" },
    },
    industries: [
      { category_key: "tech", category_name: "科技", score: 31.2, label: "偏恐惧", trade_date: "2026-12-02" },
    ],
  },
  meta: {
    trend_basis: "基于前复权收盘价",
    valuation_basis: "关联指数本地十年因果分位",
    flow_basis: "FundDB 规模与份额变动仅供参考",
    signal_basis: "原子因子仅反映客观状态",
    calendar_version: "test",
  },
};

test("横向对比聚焦同类比选与全市场机会扫描，支持显式勾选图线与切换视角", async ({ page }) => {
  await page.route("**/api/research/panorama?*", (route) => json(route, panoramaPayload));

  await page.goto("/?page=etfs&code=159205&auxiliary=compare&start=2025-12-03&end=2026-12-02");
  await expect(page.getByRole("heading", { name: "横向对比" })).toBeVisible();

  // 默认进入聚焦与 159205 同类的创业板标的，并显式展示图上对比芯片
  const table = page.getByRole("table", { name: "ETF多维全景对比表" });
  await expect(table.getByText("159205")).toBeVisible();
  await expect(table.getByText("159915")).toBeVisible();
  await expect(table.getByText("510300")).toHaveCount(0);
  await expect(page.getByText("阶段底部确认", { exact: true })).toBeVisible();
  await expect(page.getByLabel("图上已选对比标的")).toContainText("159205 · 创业板ETF东财");

  // 切换到全市场机会扫描并按低估值筛选
  await page.getByRole("button", { name: /全市场扫描/ }).click();
  await expect(table.getByText("510300")).toBeVisible();
  await page.getByRole("button", { name: "低估值 / 高性价比" }).click();
  await expect(table.getByText("159205")).toBeVisible();
  await expect(table.getByText("159915")).toHaveCount(0);
  await expect(table.getByText("510300")).toHaveCount(0);

  // 切换到估值分位视角及查看市场温度参考面板
  await page.getByRole("button", { name: "估值分位（%）" }).click();
  await expect(page.getByLabel("估值指标")).toBeVisible();
  await page.getByText(/全市场与行业恐贪温度参考/).click();
  await expect(page.getByRole("table", { name: "行业恐贪参考" })).toContainText("科技");
});
