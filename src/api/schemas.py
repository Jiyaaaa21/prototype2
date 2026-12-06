"""
Response models: the contract between the API and the front end.

`extra="forbid"` is deliberate: if an engine starts returning a field that is not
declared here, validation fails loudly instead of the field silently disappearing.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Window(Strict):
    start: str
    end: str


class Meta(Strict):
    api_version: str
    generated_at: str
    window: Window
    comparison_months: int
    formula_versions: dict[str, str]
    dataset_fingerprint: str
    as_of: str | None = None          # set when the Overview is shown at a twin-clock month


class Compare(Strict):
    """One comparison of a KPI (against the previous period, or against last year)."""
    valid: bool
    reason: str | None
    period: str | None
    previous_period: str | None
    current: float | None
    previous: float | None
    current_text: str | None = None
    previous_text: str | None = None
    change: float | None
    change_kind: Literal["relative", "absolute"]
    change_text: str | None
    status: Literal["improving", "stable", "declining", "unavailable"]
    direction: Literal["good", "bad", "flat", "none"]


class KPI(Strict):
    key: str
    name: str
    value: float | None
    value_text: str
    unit: Literal["BRL", "count", "ratio", "score"]
    higher_is_better: bool
    definition: str
    limitation: str
    sample_size: int
    evidence: str
    plain: str
    vs_previous: Compare
    vs_last_year: Compare
    net_gmv: float | None = None          # GMV only
    net_gmv_text: str | None = None


class MonthlyPoint(Strict):
    month: str
    orders: int
    gmv: float | None
    net_gmv: float | None
    removed_gmv: float | None
    aov: float | None
    cancellation_rate: float | None
    on_time_rate: float | None
    satisfaction: float | None
    in_window: bool
    sparse: bool


class Measure(Strict):
    quantity: str
    estimate: float
    ci: list[float]
    n: int


class RankedKPI(Strict):
    rank: int
    key: str
    name: str
    current_value: str
    impact_level: Literal["High", "Medium", "Low", "No measurable effect"]
    direction: str
    explanation: str
    affected_components: list[str]
    related_kpis: list[str]
    recommended_action: str
    evidence: str
    measure: Measure
    measure_plain: str | None = None


class TopKPIs(Strict):
    headline: list[str]
    lenses: dict[Literal["overall", "satisfaction"], list[RankedKPI]]
    deferred: dict[str, str]


class Mover(Strict):
    kpi: str
    name: str
    change: float
    change_text: str
    multiple_of_threshold: float
    against: str


class Health(Strict):
    label: Literal["Performing Well", "Needs Attention", "At Risk", "Not assessed"]
    trend: str
    triggers: list[str]
    main_positive: Mover | None
    main_concern: Mover | None
    context: str | None
    statuses: dict[str, Any]
    rules_version: str
    thresholds: dict[str, Any]
    at_risk_sales_drop: float
    rule_note: str


class Insight(Strict):
    id: str
    kind: Literal["deteriorating", "attention", "improving", "structural"]
    kpi: str
    kpis: list[str]
    title: str
    summary: str
    happened: str
    matters: str
    component: str
    investigate: str
    evidence: str
    matters_evidence: str


class Action(Strict):
    id: str
    title: str
    status: Literal["Recommended", "Recommended with conditions", "Requires further testing",
                    "Inconclusive due to insufficient evidence", "Not recommended"]
    conditions: str
    reason: str
    benefit: str
    trade_off: str
    supporting: list[str]
    evidence: str
    priority: int
    next_step: str | None = None


class Assessment(Strict):
    health: Health
    insights: list[Insight]
    actions: list[Action]


class GlossaryItem(Strict):
    term: str
    meaning: str


class Guide(Strict):
    """Plain-language help for a page: what it is for, the words it uses and what each label means."""
    intro: str
    glossary: list[GlossaryItem]
    explain: dict[str, str]


class YearValue(Strict):
    value: float | None
    text: str


class YearTotal(Strict):
    """One calendar year of the reliable window, every KPI over the months the window holds for it."""
    year: int
    label: str
    values: dict[str, YearValue]


class YearRow(Strict):
    """One month or quarter of the later year set against the same one a year earlier."""
    label: str
    cells: dict[str, Compare]


class VerdictLine(Strict):
    tone: Literal["good", "bad", "flat"]
    text: str


class Years(Strict):
    """The business year on year, on the months both years have. Evidence: Empirically validated."""
    early: int
    late: int
    basis: str
    evidence: str
    totals: list[YearTotal]
    kpis: dict[str, Compare]
    months: list[YearRow]
    quarters: list[YearRow]
    verdict: list[VerdictLine]


class Overview(Strict):
    meta: Meta
    kpis: list[KPI]
    monthly: list[MonthlyPoint]
    years: Years | None = None
    top_kpis: TopKPIs
    assessment: Assessment
    guide: Guide


class Status(Strict):
    state: Literal["preparing", "ready", "failed"]
    detail: str | None = None
    api_version: str
    generated_at: str | None = None


# ---------------------------------------------------------------- performance
class PerformanceMeta(Strict):
    api_version: str
    generated_at: str
    window: Window
    formula_versions: dict[str, str]
    dataset_fingerprint: str


class PerfKPI(Strict):
    key: str
    name: str
    value: float | None
    value_text: str
    availability: str
    definition: str
    limitation: str
    sample_size: int
    evidence: str
    plain: str


class CategoryRow(Strict):
    category: str
    gmv: float
    share: float
    orders: int


class CategoryBlock(Strict):
    top: list[CategoryRow]
    other_share: float
    uncategorised_share: float
    named_categories: int
    top5_share: float
    total_gmv: float
    summary: str
    availability: str
    limitation: str


class SellerRow(Strict):
    seller_id: str
    gmv: float
    share: float
    orders: int


class SellerBlock(Strict):
    count: int
    top_fraction: float
    top_fraction_sellers: int
    top_fraction_share: float
    largest_share: float
    top: list[SellerRow]
    summary: str
    availability: str
    limitation: str


class SalesMonth(Strict):
    month: str
    orders: int
    sparse: bool
    gmv: float
    net_gmv: float
    aov: float | None
    first_time_orders: int
    repeat_orders: int


class SalesCustomers(Strict):
    kpis: list[PerfKPI]
    category: CategoryBlock
    sellers: SellerBlock
    monthly: list[SalesMonth]


class StatusMonth(Strict):
    month: str
    delivered: int
    canceled: int
    unavailable: int
    in_progress: int
    other: int


class StatusBlock(Strict):
    totals: dict[str, int]
    monthly: list[StatusMonth]


class Bucket(Strict):
    label: str
    orders: int
    share: float | None


class DeliveryMonth(Strict):
    month: str
    delivered: int
    sparse: bool
    mean_days: float
    median_days: float
    p90_days: float
    late_share: float
    late_3d_share: float


class DeliveryBlock(Strict):
    n: int
    late_days: float
    buckets: list[Bucket]
    monthly: list[DeliveryMonth]


class LateBin(Strict):
    label: str
    sellers: int


class SellerLateness(Strict):
    eligible: int
    min_orders: int
    late_days: float
    median_late_rate: float | None
    p90_late_rate: float | None
    bins: list[LateBin]
    summary: str


class PaymentMethod(Strict):
    type: str
    value: float
    share: float | None
    payments: int


class Payments(Strict):
    methods: list[PaymentMethod]
    total_value: float
    orders_with_payment: int
    avg_card_installments: float | None
    summary: str
    availability: str
    limitation: str


class OrdersOperations(Strict):
    kpis: list[PerfKPI]
    status: StatusBlock
    delivery: DeliveryBlock
    sellers: SellerLateness
    payments: Payments


class Performance(Strict):
    meta: PerformanceMeta
    sales_customers: SalesCustomers
    orders_operations: OrdersOperations
    guide: Guide
    slice: "Slice | None" = None


# ---- Business Components -------------------------------------------------------------------

class ComponentKPI(Strict):
    key: str
    name: str
    value_text: str
    availability: str
    definition: str
    limitation: str
    evidence: str
    sample_size: int
    plain: str
    change_text: str | None = None        # latest 3 months vs previous 3 (Overview KPIs only)
    direction: Literal["good", "bad", "flat", "none"] | None = None


class NotMeasured(Strict):
    name: str
    availability: str
    limitation: str


class ComponentIssue(Strict):
    id: str
    kind: Literal["deteriorating", "attention", "improving", "structural"]
    title: str
    happened: str
    evidence: str


class RelationLink(Strict):
    cause: str
    effect: str
    kind: Literal["identity", "association", "association_ns", "assumption", "untestable"]
    kind_label: str
    direction: Literal["positive", "negative", "none"]
    evidence: str
    summary: str


class Relationship(Strict):
    from_component: str
    to_component: str
    links: list[RelationLink]


class MapNode(Strict):
    key: str
    name: str
    note: str                  # "No issue found" / "2 issues found"
    attention: bool            # an issue that is deteriorating or needs attention was found here


class MapEdge(Strict):
    source: str                # component key
    target: str
    kind: Literal["identity", "association", "association_ns", "assumption", "untestable"]   # strongest link between the two
    kind_label: str
    count: int                 # how many measured links run this way


class MapLegend(Strict):
    kind: str
    label: str
    meaning: str


class ComponentMap(Strict):
    nodes: list[MapNode]
    edges: list[MapEdge]
    legend: list[MapLegend]
    caption: str


class BusinessComponent(Strict):
    key: str
    name: str
    covers: str
    kpis: list[ComponentKPI]
    not_measured: list[NotMeasured]
    issues: list[ComponentIssue]
    influences: list[str]
    influenced_by: list[str]


class ComponentsMeta(Strict):
    api_version: str
    generated_at: str
    window: Window
    formula_versions: dict[str, str]
    dataset_fingerprint: str


class Components(Strict):
    meta: ComponentsMeta
    components: list[BusinessComponent]
    relationships: list[Relationship]
    map: ComponentMap
    note: str
    guide: Guide


# ---- What-If Simulation --------------------------------------------------------------------
from pydantic import Field  # noqa: E402


class WhatIfMeta(Strict):
    api_version: str
    generated_at: str
    formula_versions: dict[str, str]


class WhatIfRequest(Strict):
    """What the owner chose. Ranges match the sliders; anything outside is rejected, not clipped."""
    focus: Literal["business", "product"] = "business"
    product_id: str | None = None
    price_change_pct: float = Field(0.0, ge=-50.0, le=50.0)
    discount_pct: float = Field(0.0, ge=0.0, le=30.0)
    freight_change_pct: float = Field(0.0, ge=-100.0, le=50.0)
    commission_pct: float = Field(20.0, ge=10.0, le=30.0)
    seller_cost_pct: float = Field(72.67, ge=60.0, le=85.0)
    elasticity: float = Field(0.0, ge=-4.0, le=0.0)
    name: str = Field("Scenario", min_length=1, max_length=60)


class WhatIfSlider(Strict):
    key: str
    label: str
    help: str
    unit: str                 # "%" or "" (elasticity)
    min: float
    max: float
    step: float
    default: float
    group: Literal["decision", "assumption"]


class WhatIfPreset(Strict):
    id: str
    label: str
    values: dict[str, float]


class WhatIfProductChoice(Strict):
    id: str
    label: str
    category: str
    orders: int
    sellers: int


class WhatIfAssumption(Strict):
    label: str
    value_text: str
    basis: str                # plain-language evidence class
    source: str


class WhatIfEvidence(Strict):
    used_for: str
    source: str
    finding: str
    limit: str


class WhatIfReference(Strict):
    name: str
    value: float
    plain: str


class WhatIfGlossaryEntry(Strict):
    term: str
    meaning: str


class WhatIfSetup(Strict):
    meta: WhatIfMeta
    sliders: list[WhatIfSlider]
    presets: list[WhatIfPreset]
    products: list[WhatIfProductChoice]
    default_product_id: str | None
    assumptions: list[WhatIfAssumption]
    evidence: list[WhatIfEvidence]
    references: list[WhatIfReference]
    glossary: list[WhatIfGlossaryEntry]


class WhatIfProfileHistory(Strict):
    month: str
    orders: int
    avg_price: float | None


class WhatIfProfile(Strict):
    orders: int
    sellers: int
    first_month: str
    last_month: str
    avg_price: float
    price_min: float
    price_max: float
    order_value_text: str
    avg_price_text: str
    price_range_text: str
    freight_share_text: str
    history: list[WhatIfProfileHistory]


class WhatIfScope(Strict):
    focus: Literal["business", "product"]
    label: str
    orders_in_scope: int
    orders_total: int
    scope_text: str


class WhatIfProduct(Strict):
    scope: WhatIfScope
    profile: WhatIfProfile
    price_min_pct: float
    price_max_pct: float
    price_hint: str


class WhatIfBasis(Strict):
    kind: Literal["historical", "assumption"]
    label: str
    explanation: str
    elasticity: float
    volume_multiplier: float


class WhatIfReconciliation(Strict):
    passed: int
    total: int
    failed: list[str]
    text: str


class WhatIfCard(Strict):
    key: str
    label: str
    technical_name: str
    baseline: float
    scenario: float
    change: float
    change_pct: float | None
    value_text: str
    baseline_text: str
    change_text: str
    direction: Literal["up", "down", "flat"]
    sentence: str


class WhatIfCompareRow(Strict):
    key: str
    label: str
    is_count: bool
    baseline: float
    scenario: float
    change_pct: float | None


class WhatIfFlowNode(Strict):
    key: str
    name: str
    note: str
    active: bool


class WhatIfFlowEdge(Strict):
    source: str
    target: str
    active: bool


class WhatIfSellerBar(Strict):
    label: str
    base_payout: float
    scen_payout: float


class WhatIfMonthPoint(Strict):
    month: str
    baseline: float
    scenario: float


class WhatIfBreakEvenChange(Strict):
    reference: str
    elasticity: float
    change_text: str
    change_pct: float


class WhatIfBreakEvenRow(Strict):
    metric: str
    break_even: float | None
    break_even_text: str
    sentence: str
    no_reaction_pct: float
    changes: list[WhatIfBreakEvenChange]


class WhatIfSeries(Strict):
    name: str
    values: list[float]


class WhatIfSensitivity(Strict):
    grid: list[float]
    series: list[WhatIfSeries]
    assumed: float | None


class WhatIfBreakEven(Strict):
    title: str
    explanation: str
    rows: list[WhatIfBreakEvenRow]
    sensitivity: WhatIfSensitivity | None


class WhatIfTraceStep(Strict):
    item: str
    baseline: float | None
    scenario: float | None
    change: float | None
    formula: str
    fields: str


class WhatIfTraceStage(Strict):
    stage: str
    steps: list[WhatIfTraceStep]


class WhatIfResult(Strict):
    meta: WhatIfMeta
    name: str
    scope: WhatIfScope
    period: str
    changes: list[str]
    headline: list[str]
    basis: WhatIfBasis
    reconciliation: WhatIfReconciliation
    cards: list[WhatIfCard]
    compare: list[WhatIfCompareRow]
    flow_nodes: list[WhatIfFlowNode]
    flow_edges: list[WhatIfFlowEdge]
    sellers: list[WhatIfSellerBar]
    months: list[WhatIfMonthPoint]
    break_even: WhatIfBreakEven | None
    trace: list[WhatIfTraceStage]
    caveats: list[str]


class WhatIfPortfolioRow(Strict):
    product_id: str
    label: str
    category: str
    orders: int
    sellers: int
    base_order_value: float
    scen_order_value: float
    change: float
    change_pct: float | None
    commission_change: float
    commission_break_even_text: str


class WhatIfPortfolio(Strict):
    meta: WhatIfMeta
    title: str
    explanation: str
    rows: list[WhatIfPortfolioRow]


class WhatIfReportFile(Strict):
    kind: Literal["excel", "pdf"]
    label: str
    name: str
    url: str


class WhatIfReport(Strict):
    meta: WhatIfMeta
    note: str
    files: list[WhatIfReportFile]


# ------------------------------------------------------------------ Dynamic Twin
class DynSlider(Strict):
    key: str
    label: str
    help: str
    unit: str
    min: float
    max: float
    step: float
    default: float
    group: Literal["target", "market", "controller"]


class DynChoice(Strict):
    id: str
    label: str
    plain: str
    technical: str


class DynWindow(Strict):
    start: str
    end: str
    months: int
    month_labels: list[str]            # "January 2017", one per month number
    note: str


class DynSourceRow(Strict):
    item: str
    status: str
    note: str


class DynSetup(Strict):
    meta: WhatIfMeta
    window: DynWindow
    sliders: list[DynSlider]
    controllers: list[DynChoice]
    rules: list[DynChoice]
    default_controller: str
    default_rule: str
    discount_limit_pct: float
    commission_low_pct: float
    commission_high_pct: float
    sources: list[DynSourceRow]
    limits: list[str]
    glossary: list[WhatIfGlossaryEntry]


class DynamicRequest(Strict):
    """Anything outside the slider ranges is rejected, not clipped."""
    name: str = Field(default="My dynamic scenario", min_length=1, max_length=60)
    orders_target_pct: float = Field(default=10.0, ge=-20, le=30)
    target_month: int = Field(default=3, ge=0, le=15)
    shock_pct: float = Field(default=-10.0, ge=-30, le=30)
    shock_month: int = Field(default=10, ge=1, le=19)
    shock_announced: bool = False
    true_elasticity: float = Field(default=-2.19, ge=-4.0, le=-0.3)
    lag_months: float = Field(default=1.5, ge=0.5, le=4.0)
    dead_time_months: float = Field(default=0.5, ge=0.0, le=2.0)
    noise_pct: float = Field(default=2.0, ge=0.0, le=6.0)
    assumed_elasticity: float = Field(default=-2.19, ge=-4.0, le=-0.3)
    controller: str = "PI-AW"
    rule: str = "SIMC"


class DynCard(Strict):
    key: str
    label: str
    value_text: str
    sub: str
    help: str


class DynMonth(Strict):
    month: str
    index: int
    target: float
    uncontrolled_index: float
    orders_index: float
    discount_pct: float
    commission_pct: float
    margin_pct: float
    margin_target_pct: float
    commission_revenue: float
    uncontrolled_commission_revenue: float
    orders: float
    sales_value: float
    seller_margin: float
    discount_pinned: bool
    commission_pinned: bool


class DynamicResult(Strict):
    meta: WhatIfMeta
    name: str
    headline: list[str]
    warnings: list[str]
    cards: list[DynCard]
    months: list[DynMonth]
    controller_text: str
    rule_text: str
    caveats: list[str]


# ------------------------------------------------------------------ Dynamic Twin: what matters most, experts and advice
class ImpactRequest(Strict):
    rank_by: Literal["combined", "commission_revenue", "seller_margin", "orders", "customer_outlay"] = "combined"
    assumed_elasticity: float = Field(default=-2.19, ge=-4.0, le=-0.3)


class ImpactRow(Strict):
    rank: int
    driver: str
    basis: str
    basis_kind: Literal["tested", "research", "statistics", "rates", "limits"]
    score: float
    bar_pct: float                     # score as a share of the largest score, for drawing the bar
    score_text: str
    swings: dict[str, float]


class ImpactOutcome(Strict):
    key: str
    label: str


class SafeCell(Strict):
    result: str
    lever: str
    verdict: Literal["safe", "unsafe", "none"]
    text: str


class HistoryRow(Strict):
    rank: int
    label: str
    rho: float
    low: float
    high: float
    n_months: int
    distinguishable: bool
    text: str


class ImpactResult(Strict):
    meta: WhatIfMeta
    headline: list[str]
    rank_label: str
    outcomes: list[ImpactOutcome]
    rows: list[ImpactRow]
    safe_title: str
    safe_explanation: str
    levers: list[str]
    results: list[str]
    safe: list[SafeCell]
    history_title: str
    history_summary: str
    history: list[HistoryRow]
    caveats: list[str]


class ExpertIn(Strict):
    name: str = Field(min_length=1, max_length=40)
    elasticity: float = Field(ge=-6.0, le=-0.05)
    confidence: float = Field(ge=0.1, le=1.0)


class ExpertsRequest(Strict):
    experts: list[ExpertIn] = Field(default_factory=list, max_length=10)
    spread: float = Field(default=0.5, ge=0.1, le=1.5)


class ExpertRow(Strict):
    name: str
    elasticity: float
    confidence: float
    weight_text: str
    basis: str


class ExpertsResult(Strict):
    meta: WhatIfMeta
    sentence: str
    cards: list[DynCard]
    rows: list[ExpertRow]
    suggested_value: float
    caveats: list[str]


class AdviceRequest(DynamicRequest):
    experts: list[ExpertIn] = Field(default_factory=list, max_length=10)
    spread: float = Field(default=0.5, ge=0.1, le=1.5)


class TuningRow(Strict):
    rule: str
    plain: str
    kp: float
    ki: float
    reference: str


class AdviceFinding(Strict):
    severity: Literal["act", "look", "info"]
    severity_label: str
    title: str
    evidence: str
    action: str
    basis: str


class AdviceResult(Strict):
    meta: WhatIfMeta
    timing_sentence: str
    tuning: list[TuningRow]
    findings: list[AdviceFinding]
    caveats: list[str]


# ------------------------------------------------------------------ Dynamic Twin: compare adjusters
class CompareRequest(DynamicRequest):
    show_all: bool = False


class CompareColumn(Strict):
    key: str
    label: str
    help: str


class CompareRow(Strict):
    id: str
    label: str
    plain: str
    stable: bool
    tags: list[str]
    cells: dict[str, str]


class ChartSeries(Strict):
    id: str
    label: str
    values: list[float]


class CompareChart(Strict):
    months: list[str]
    target: list[float]
    uncontrolled: list[float]
    series: list[ChartSeries]


class CompareResult(Strict):
    meta: WhatIfMeta
    headline: list[str]
    columns: list[CompareColumn]
    adjusters_title: str
    adjusters: list[CompareRow]
    styles_title: str
    styles: list[CompareRow]
    chart: CompareChart
    more_adjusters: int
    more_styles: int
    caveats: list[str]


class RobustRow(Strict):
    rank: int
    adjuster_id: str
    adjuster: str
    style_id: str
    style: str
    tracking: str
    worst_case: str
    failures: str
    sellers: str


class RobustResult(Strict):
    meta: WhatIfMeta
    headline: list[str]
    how: str
    rows: list[RobustRow]
    caveats: list[str]


# ---- Predictive Insights --------------------------------------------------------------------------------------------
class OutlookRow(Strict):
    """One month on the chart: what happened, what a forecast made a month earlier said, and the range around it."""
    month: str
    kind: Literal["history", "test", "outlook"]
    actual: float | None
    forecast: float | None
    low: float | None
    high: float | None


class OutlookMethod(Strict):
    id: str
    label: str
    plain: str
    avg_miss: str              # "9.6%"
    avg_miss_value: float      # the same miss as a fraction (0.096), for drawing
    avg_miss_orders: str       # "664 orders"
    lean: str                  # "tends to guess 386 too low"
    worst: str                 # "71% off in November 2017"
    recent_miss: str | None    # "5.1%" over the most recent months, when there are enough tests
    recent_miss_value: float | None
    chosen: bool


class OrdersOutlook(Strict):
    status: Literal["beats_naive", "no_better_than_naive", "insufficient_history", "insufficient_evidence"]
    evidence: str
    headline: list[str]
    how: str
    rows: list[OutlookRow]
    methods: list[OutlookMethod]
    recent_note: str | None
    caveats: list[str]


class PredictiveMeta(Strict):
    api_version: str
    generated_at: str
    window: Window
    formula_versions: dict[str, str]
    dataset_fingerprint: str


class Predictive(Strict):
    meta: PredictiveMeta
    orders: OrdersOutlook
    guide: Guide


# ---- Predictive Insights: late-delivery risk ------------------------------------------------------------------------
class LatePeriod(Strict):
    name: str                  # "Used to build the model" ...
    span: str                  # "Jan 2017 to Mar 2018"
    orders: int
    late_rate: str             # "6.4%"


class LateBand(Strict):
    label: str                 # "Lowest" ... "Highest"
    orders: int
    late: int
    rate: float
    rate_text: str
    range_text: str            # "between 0.5% and 1.0%"


class LateRankRow(Strict):
    label: str
    detail: str | None
    orders: int
    late: int
    rate: float                # the late rate as a fraction, for drawing
    rate_text: str
    range_text: str
    recent_text: str           # "5.1% of 210 orders" or "too few orders"
    low: float | None = None   # likely range of the late rate, as fractions, for drawing
    high: float | None = None


class LateRanking(Strict):
    id: Literal["routes", "sellers", "categories"]
    title: str
    caption: str
    rows: list[LateRankRow]


class LateChoice(Strict):
    value: str
    label: str


class LateCalc(Strict):
    seller_states: list[LateChoice]
    customer_states: list[LateChoice]
    categories: list[LateChoice]
    min_days: int
    max_days: int
    default_days: int
    typical_text: str
    shows_probability: bool


class LateScores(Strict):
    model: str                 # "67%"
    baseline: str
    gain: str                  # "between 14 and 19 points"


class Late(Strict):
    meta: PredictiveMeta
    status: Literal["validated", "not_better_than_baseline", "insufficient_evidence"]
    evidence_model: str
    evidence_observed: str
    definition: str
    headline: list[str]
    how: str
    periods: list[LatePeriod]
    scores: LateScores | None
    bands: list[LateBand]
    probability_note: str | None
    caveats: list[str]
    rankings: list[LateRanking]
    calculator: LateCalc | None


class LateCheckRequest(Strict):
    seller_state: str
    customer_state: str
    category: str
    promised_days: float


class LateReason(Strict):
    group: str
    effect: Literal["raises", "lowers", "little"]
    text: str


class LateCheckResult(Strict):
    band: str
    band_index: int
    headline: str
    observed: str
    probability: str | None
    reasons: list[LateReason]
    notes: list[str]
    evidence_model: str
    evidence_observed: str


# ---- Optimization: where to act on late deliveries ------------------------------------------------------------------
class ActionRow(Strict):
    label: str
    detail: str | None
    orders: int
    late: int
    rate: float
    rate_text: str
    range_text: str
    excess: float              # extra late orders against the typical rate, for drawing
    excess_text: str           # "52 more late orders than typical"
    whole_text: str            # "3.9% over the whole period"


class ActionGroup(Strict):
    id: Literal["routes", "sellers"]
    title: str
    caption: str
    summary: str
    rows: list[ActionRow]
    clear_count: int


class ActionsSetup(Strict):
    meta: PredictiveMeta
    evidence_observed: str
    evidence_assumption: str
    headline: list[str]
    groups: list[ActionGroup]
    effect_options: list[LateChoice]
    caveats: list[str]
    guide: Guide


class ActionsRequest(Strict):
    kind: Literal["routes", "sellers"]
    effect: float = Field(gt=0, le=1)


class ActionStep(Strict):
    rank: int
    label: str
    avoided: float
    avoided_text: str
    cumulative: float
    cumulative_text: str


class ActionsResult(Strict):
    kind: Literal["routes", "sellers"]
    headline: str
    steps: list[ActionStep]
    note: str
    evidence: str


# ---- Optimization: which pricing idea is worth testing first ---------------------------------------------------------
class PricingReference(Strict):
    reference: str             # "Tellis 1988 average (-1.76)"
    commission: str            # "+8.3%"
    orders: str
    sellers: str


class PricingIdea(Strict):
    id: str
    label: str
    changes: str               # "raise prices by 10%"
    verdict: Literal["pays_off", "depends", "loses"]
    verdict_text: str
    break_even_text: str       # "-1.18" or "none"
    break_even_sentence: str
    references: list[PricingReference]
    notes: list[str]


class LateChoiceRange(Strict):
    label: str
    min: float
    max: float
    step: float


class PricingSetup(Strict):
    meta: PredictiveMeta
    evidence: str
    headline: list[str]
    ideas: list[PricingIdea]
    bounds: dict[str, LateChoiceRange]
    caveats: list[str]


class PricingRequest(Strict):
    price_change_pct: float = Field(0.0, ge=-30.0, le=30.0)
    discount_pct: float = Field(0.0, ge=0.0, le=30.0)
    freight_change_pct: float = Field(0.0, ge=-100.0, le=50.0)


# ---- Ask Your Business Twin ------------------------------------------------------------------------------------------
class AskQuestion(Strict):
    id: str
    text: str


class AskGroup(Strict):
    title: str
    questions: list[AskQuestion]


class AskCatalog(Strict):
    intro: str
    groups: list[AskGroup]
    limits: list[str]
    explain: dict[str, str]          # what each evidence label means


class AskRequest(Strict):
    question: str | None = Field(None, min_length=1, max_length=300)
    question_id: str | None = Field(None, min_length=1, max_length=60)

    @model_validator(mode="after")
    def _one_of(self):
        if (self.question is None) == (self.question_id is None):
            raise ValueError("Send either a question or a question_id.")
        if self.question is not None and not self.question.strip():
            raise ValueError("The question is empty.")
        return self


class AskAnswer(Strict):
    status: Literal["answered", "not_sure"]
    asked: str
    question_id: str | None
    question: str | None
    answer: list[str]
    evidence: str | None
    source_label: str | None
    source_path: str | None
    note: str | None
    suggestions: list[AskQuestion]


# ---------------------------------------------------------------- live twin (clock + prediction tracker)
class TwinMeta(Strict):
    version: str
    dataset_fingerprint: str


class TwinStop(Strict):
    key: str                          # "YYYY-MM" or "latest"
    label: str


class TwinClock(Strict):
    stops: list[TwinStop]
    as_of: str                        # the stop shown
    month: str                        # the month that stop stands for ("latest" -> the data's last month)
    label: str


class TwinInflow(Strict):
    month: str
    orders: int                       # orders placed in the month
    deliveries: int                   # deliveries completed in the month
    reviews: int                      # reviews written in the month


class TwinSummary(Strict):
    in_range: int                     # forecasts whose actual fell inside the likely range, last `months` scored months
    total: int
    months: int
    text: str | None


class TwinAlert(Strict):
    kpi: str
    name: str
    text: str


class TwinNext(Strict):
    month: str
    forecast: float
    low: float
    high: float


class TwinLast(Strict):
    month: str
    forecast: float
    actual: float
    miss_text: str
    outside: bool


class TwinRow(Strict):
    month: str
    actual: float | None
    forecast: float | None
    low: float | None
    high: float | None
    outside: Literal["above", "below"] | None


class TwinKpi(Strict):
    key: str
    name: str
    unit: Literal["count", "BRL", "ratio", "score"]
    typical_miss: float | None
    typical_miss_text: str | None
    in_range: int
    recent: int
    alert: bool
    next: TwinNext | None
    last: TwinLast | None
    rows: list[TwinRow]


class CalPoint(Strict):
    month: str
    value: float


class CalLearned(Strict):
    key: str
    name: str
    unit: Literal["score", "ratio", "number"]
    value: float | None
    shifted_month: str | None         # latest month in the last three where the value moved beyond its normal range
    series: list[CalPoint]


class CalFixed(Strict):
    key: str
    name: str
    value_text: str


class TwinCalibration(Strict):
    learned: list[CalLearned]
    fixed: list[CalFixed]


class Twin(Strict):
    meta: TwinMeta
    clock: TwinClock
    inflow: TwinInflow
    summary: TwinSummary
    alerts: list[TwinAlert]
    kpis: list[TwinKpi]
    calibration: TwinCalibration | None = None


# ---------------------------------------------------------------- live twin: forward simulation
class TwinForwardRequest(Strict):
    as_of: str | None = Field(None, pattern=r"^(\d{4}-\d{2}|latest)$")
    price_change_pct: float = Field(0.0, ge=-30, le=30)
    discount_pct: float = Field(0.0, ge=0, le=30)
    freight_change_pct: float = Field(0.0, ge=-100, le=100)
    faster_days: float = Field(0.0, ge=0, le=10)
    fix_sellers_pct: float = Field(0.0, ge=0, le=100)
    repeat_link: Literal["measured", "olist", "literature"] = "measured"


class ForwardLever(Strict):
    key: str
    label: str
    help: str
    unit: str
    min: float
    max: float
    step: float
    default: float
    assumption: bool = False          # the size of this change is not in the data


class ForwardLink(Strict):
    id: Literal["measured", "olist", "literature"]
    label: str
    effect: float                     # relative change in repeat purchase after a late delivery


class ForwardRow(Strict):
    month: str
    actual: float | None
    baseline: float | None
    low: float | None
    high: float | None
    changed: float | None


class ForwardKpi(Strict):
    key: str
    name: str
    unit: Literal["count", "BRL", "ratio", "score"]
    summary: Literal["total", "average"]
    baseline: float
    changed: float
    change: float
    change_kind: Literal["relative", "absolute"]
    rows: list[ForwardRow]


class ForwardChain(Strict):
    faster_days: float
    repeat_link: str
    on_time: list[float]              # [now, with the change]
    satisfaction: list[float]
    late_share: list[float]
    repeat_rate: list[float]
    extra_orders: float


class ForwardClock(Strict):
    as_of: str
    now: str
    now_label: str


class ForwardMeta(Strict):
    version: str


class TwinForward(Strict):
    meta: ForwardMeta
    clock: ForwardClock
    months: list[str]
    levers: list[ForwardLever]
    links: list[ForwardLink]
    kpis: list[ForwardKpi]
    chain: ForwardChain


# ---------------------------------------------------------------- live twin: action log check
class ActionCheckRequest(Strict):
    made_at: str = Field(..., pattern=r"^(\d{4}-\d{2}|latest)$")      # clock month the plan was logged at
    as_of: str | None = Field(None, pattern=r"^(\d{4}-\d{2}|latest)$")  # clock month it is seen from
    goal: Literal["orders", "net_gmv", "on_time_rate", "satisfaction"] = "orders"
    price_change_pct: float = Field(0.0, ge=-30, le=30)
    discount_pct: float = Field(0.0, ge=0, le=30)
    freight_change_pct: float = Field(0.0, ge=-100, le=100)
    faster_days: float = Field(0.0, ge=0, le=10)
    fix_sellers_pct: float = Field(0.0, ge=0, le=100)
    repeat_link: Literal["measured", "olist", "literature"] = "measured"


class ActionRow(Strict):
    month: str
    baseline: float
    low: float
    high: float
    changed: float
    actual: float | None


class ActionVerdict(Strict):
    kind: Literal["worked", "no_effect", "other_way", "too_early", "not_started"]
    months: int
    actual: float | None
    low: float | None
    high: float | None


class ActionCheck(Strict):
    made_at: str
    made_label: str
    now: str
    clock: str
    goal: str
    goal_name: str
    unit: Literal["count", "BRL", "ratio", "score"]
    rows: list[ActionRow]
    verdict: ActionVerdict


# ---------------------------------------------------------------- business performance: what drives sales
class DrvPoint(Strict):
    month: str
    value: float


class DrvNode(Strict):
    key: str
    name: str
    unit: Literal["BRL", "count", "ratio", "number", "days", "score"]
    parent: str | None
    value: float
    previous: float
    change: float
    change_kind: Literal["relative", "absolute"]
    service: bool
    series: list[DrvPoint]


class DrvBar(Strict):
    key: str
    name: str
    points: float                     # contribution to the net-sales change, as a fraction (0.01 = one point)
    share: float


class DrvMoved(Strict):
    change: float
    bars: list[DrvBar]


class DrvSensitivity(Strict):
    key: str
    label: str
    net_change: float
    net_sales: float
    stars_change: float
    evidence: Literal["Arithmetic", "Measured", "Published research"]


class DrvLink(Strict):
    label: str
    path: str


class DrvAdvice(Strict):
    id: str
    tone: Literal["bad", "watch", "good", "info"]
    title: str
    finding: str
    action: str
    evidence: Literal["Arithmetic", "Measured", "Published research"]
    source: str | None
    link: DrvLink | None


class DrvClock(Strict):
    as_of: str
    month: str
    label: str


class DrvPeriods(Strict):
    cur: str
    prev: str
    svc_cur: str
    svc_prev: str


class DrvMeta(Strict):
    version: str


class QSplit(Strict):
    reviewed: int
    on_time: int
    late: int
    low_late: int
    low_on_time: int
    share_on_time: float              # share of the 1-2 star reviews that came from on-time orders
    issue_rate: float | None          # 1-2 star share of on-time orders
    late_low_rate: float | None


class QReason(Strict):
    key: str
    label: str
    orders: int


class QReasons(Strict):
    low_on_time: int
    with_comment: int
    other: int
    no_comment: int
    reasons: list[QReason]


class QSpot(Strict):
    id: str
    name: str
    orders: int
    low: int
    rate: float
    excess: float


class QSpots(Strict):
    flagged: int
    order_share: float
    low_share: float
    excess: float
    rows: list[QSpot]


class DrvQuality(Strict):
    period: str
    split: QSplit
    reasons: QReasons
    typical_rate: float
    sellers: QSpots
    categories: QSpots


class Drivers(Strict):
    meta: DrvMeta
    clock: DrvClock
    periods: DrvPeriods
    nodes: list[DrvNode]
    moved: DrvMoved
    sensitivity: list[DrvSensitivity]
    advice: list[DrvAdvice]
    quality: DrvQuality
    slice: "Slice | None" = None
    levers: list[ForwardLever]
    elasticity: float


class DriversSimRequest(Strict):
    as_of: str | None = Field(None, pattern=r"^(\d{4}-\d{2}|latest)$")
    new_customers_pct: float = Field(0.0, ge=-30, le=30)
    repeat_pct: float = Field(0.0, ge=-50, le=100)
    items_pct: float = Field(0.0, ge=-20, le=20)
    price_pct: float = Field(0.0, ge=-20, le=20)
    completion_pts: float = Field(0.0, ge=-2, le=5)
    faster_days: float = Field(0.0, ge=0, le=10)
    fix_sellers_pct: float = Field(0.0, ge=0, le=100)
    category: str | None = None
    customer_state: str | None = Field(None, max_length=2)
    seller_state: str | None = Field(None, max_length=2)


class DriversSim(Strict):
    orders: list[float]               # [as it was, with the changes]
    completion: list[float]
    order_value: list[float]
    net_sales: list[float]
    net_change: float
    late_share: list[float]
    stars: list[float]
    issue_rate: list[float] | None = None


# ---------------------------------------------------------------- PI Control
class CtlVariant(Strict):
    kind: str
    name: str
    plain: str
    technical: str
    kp: float | None
    ki: float | None
    kd: float | None
    goals: list[str]


class CtlRule(Strict):
    id: str
    label: str
    plain: str
    technical: str


class CtlModel(Strict):
    gain: float
    tau: float
    dead_time: float


class CtlGoal(Strict):
    id: Literal["orders", "on_time", "satisfaction"]
    label: str
    unit: Literal["count", "ratio", "score"]
    lever: str
    min: float
    max: float
    step: float


class CtlMeta(Strict):
    version: str


class ControlSetup(Strict):
    meta: CtlMeta
    rule: str
    rules: list[CtlRule]
    family: list[CtlVariant]
    model: CtlModel
    goals: list[CtlGoal]
    default_kind: str


class ControlCompareRequest(Strict):
    rule: str = "SIMC"
    target_pct: float = Field(10.0, ge=0, le=30)
    shock_pct: float = Field(-10.0, ge=-30, le=30)


class CtlRun(Strict):
    kind: str
    name: str
    stable: bool
    rank: int
    orders_index: list[float]
    discount: list[float]          # percent
    itae: float
    overshoot: float               # percent of the target step
    settling: float | None         # months after the target step
    recovery: float | None         # months after the shock
    saturated: float               # percent of months at the discount limit
    effort: float                  # total discount movement, percentage points
    final_error: float             # points of the orders index, average of the last three months


class ControlCompare(Strict):
    months: list[str]
    target: list[float]
    target_month: str
    shock_month: str
    variants: list[CtlRun]


class AutopilotRequest(Strict):
    as_of: str | None = Field(None, pattern=r"^(\d{4}-\d{2}|latest)$")
    goal: Literal["orders", "on_time", "satisfaction"] = "orders"
    target: float | None = None    # none: 8% above the orders outlook, 96% on time, 4.4 stars
    kind: str = "PI-AW"
    rule: str = "SIMC"
    max_days: float = Field(10.0, ge=1, le=10)
    max_discount: float = Field(20.0, ge=1, le=20)   # percent, orders goal


class ApClock(Strict):
    as_of: str
    now: str
    now_label: str


class ApRow(Strict):
    month: str
    value: float
    baseline: float
    lever: float
    at_limit: bool


class ApSummary(Strict):
    avg_gap: float
    settle_month: str | None
    settle_label: str | None
    months_at_limit: int
    lever_avg: float
    lever_last: float
    net_sales_change: float | None = None
    on_time_avg: float | None = None
    stars_avg: float | None = None


class Autopilot(Strict):
    clock: ApClock
    goal: str
    goal_label: str
    unit: Literal["count", "ratio", "score"]
    target: float
    kind: str
    lever_name: str
    lever_unit: str
    rows: list[ApRow]
    summary: ApSummary
    model: CtlModel


# ---------------------------------------------------------------- detailed outlook
class OdRow(Strict):
    month: str
    expected: float
    low: float
    high: float
    last_year: float | None
    vs_last_year: float | None          # share (totals, order value) or points (rates, stars)
    ly_step: float | None               # last year's change from the month before, drift removed
    seasonal_flag: bool
    trend: float                        # the tested method's value; differs from expected only on adjusted months
    adjusted: bool
    adjust_label: str | None


class OdTotals(Strict):
    low: float
    expected: float
    trend: float
    high: float
    scenario: float | None
    recent: float                       # the same summary over the latest known months
    recent_months: int


class OdRecord(Strict):
    method: str
    method_label: str
    beats_naive: bool
    avg_miss: float
    miss_kind: Literal["relative", "absolute"]
    tests: int
    in_range: int | None                # tracked KPIs: forecasts whose actual landed in the range
    scored: int | None


class OdPoint(Strict):
    month: str
    value: float


class OdMeasure(Strict):
    key: str
    name: str
    unit: Literal["count", "BRL", "ratio", "score"]
    group: Literal["core", "more", "behind"]
    summary: Literal["total", "average"]
    lower_is_better: bool
    last_month: str
    last_value: float
    history: list[OdPoint]
    rows: list[OdRow]
    scenario: list[float] | None
    totals: OdTotals
    record: OdRecord


class OdBehind(Strict):
    months: list[str]
    orders: list[float]
    repeat_share: list[float]
    first: list[float]
    repeat: list[float]
    repeat_share_recent: float
    completed: list[float] | None = None
    order_value: list[float] | None = None
    net_from_parts: list[float] | None = None
    net_direct: list[float] | None = None


class OdMixRow(Strict):
    name: str
    share: float
    orders: float


class OdMix(Strict):
    months: str
    categories: list[OdMixRow]
    states: list[OdMixRow]


class OdClock(Strict):
    as_of: str
    now: str
    now_label: str


class OdMeta(Strict):
    version: str


class OdNote(Strict):
    key: str
    kind: Literal["adjusted"]
    text: str


class OdMonth(Strict):
    month: str
    label: str
    headline: str | None
    summary: str
    first: float
    repeat: float
    notes: list[OdNote]


class OutlookDetail(Strict):
    meta: OdMeta
    clock: OdClock
    now: str
    measures: list[OdMeasure]
    skipped: list[str]
    behind: OdBehind
    months: list[OdMonth]
    mix: OdMix


# ---------------------------------------------------------------- explore
class Slice(Strict):
    label: str
    orders_recent: int                 # orders in the latest 3 months of the slice
    few: bool                          # too few to read changes reliably


class ExKpi(Strict):
    key: str
    name: str
    unit: Literal["BRL", "count", "ratio", "score"]
    change_kind: Literal["relative", "absolute"]
    higher_is_better: bool
    current: float | None
    previous: float | None
    change: float | None


class ExPeriod(Strict):
    as_of: str
    start: str
    end: str
    months: int
    label: str
    previous_label: str | None
    previous_reason: str | None
    kpis: list[ExKpi]


class ExMonthKpi(Strict):
    key: str
    name: str
    unit: Literal["BRL", "count", "ratio", "score"]
    change_kind: Literal["relative", "absolute"]
    higher_is_better: bool
    value: float | None
    vs_previous: float | None
    vs_last_year: float | None


class ExShare(Strict):
    name: str
    sales: float
    share: float
    items: int


class ExState(Strict):
    name: str
    orders: int
    sales: float
    share: float


class ExMonth(Strict):
    as_of: str
    month: str
    label: str
    kpis: list[ExMonthKpi]
    delivery_days: float | None
    categories: list[ExShare]
    states: list[ExState]
    sellers: list[ExShare]


class ExOption(Strict):
    id: str
    label: str
    items: int


class ExFilters(Strict):
    categories: list[ExOption]
    customer_states: list[ExOption]
    seller_states: list[ExOption]
    few_orders: int


Drivers.model_rebuild()
Performance.model_rebuild()
