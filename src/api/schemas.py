"""
Response models: the contract between the API and the front end.

`extra="forbid"` is deliberate: if an engine starts returning a field that is not
declared here, validation fails loudly instead of the field silently disappearing.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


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


class Compare(Strict):
    """One comparison of a KPI (against the previous period, or against last year)."""
    valid: bool
    reason: str | None
    period: str | None
    previous_period: str | None
    current: float | None
    previous: float | None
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
    vs_previous: Compare
    vs_last_year: Compare
    net_gmv: float | None = None          # GMV only
    net_gmv_text: str | None = None


class MonthlyPoint(Strict):
    month: str
    orders: int
    gmv: float | None
    net_gmv: float | None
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
    title: str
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


class Overview(Strict):
    meta: Meta
    kpis: list[KPI]
    monthly: list[MonthlyPoint]
    top_kpis: TopKPIs
    assessment: Assessment


class Status(Strict):
    state: Literal["preparing", "ready", "failed"]
    detail: str | None = None
    api_version: str
    generated_at: str | None = None
