"""
Dataset validator for the Olist tables.

Checks schema, keys, relationships, duplicates, missing values, date parsing and
ranges, temporal coverage, internal consistency and outliers. It reports; it
never modifies or drops data.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

import pandas as pd

from src.data_governance import schema as sc

# A month with fewer orders than this is "sparse" and unfit for trend or
# period-over-period comparison.
SPARSE_ORDERS_THRESHOLD = 100
# Payment reconciliation tolerance in BRL.
PAYMENT_TOLERANCE = 0.01
# Outlier fence: Q3 + k * IQR. Outliers are counted, never removed.
IQR_K = 3.0

STRING_COLUMNS = {
    "customers": ["customer_zip_code_prefix"],
    "sellers": ["seller_zip_code_prefix"],
    "geolocation": ["geolocation_zip_code_prefix"],
}


class Severity(str, Enum):
    ERROR = "ERROR"      # violates schema or integrity; blocks downstream use
    WARNING = "WARNING"  # affects KPIs; must be handled or disclosed
    INFO = "INFO"        # informational


@dataclass
class Finding:
    check: str
    severity: Severity
    table: str
    message: str
    count: int | None = None
    detail: dict | None = None


@dataclass
class ValidationReport:
    generated_at: str
    data_dir: str | None
    reliable_window: dict
    review_rule: str
    files: dict
    facts: dict
    findings: list[Finding] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not any(f.severity is Severity.ERROR for f in self.findings)

    def summary(self) -> dict:
        out = {s.value: 0 for s in Severity}
        for f in self.findings:
            out[f.severity.value] += 1
        return out

    def get(self, check: str, table: str | None = None) -> list[Finding]:
        return [f for f in self.findings
                if f.check == check and (table is None or f.table == table)]

    def to_dict(self) -> dict:
        return {
            "generated_at": self.generated_at,
            "data_dir": self.data_dir,
            "passed": self.passed,
            "summary": self.summary(),
            "reliable_window": self.reliable_window,
            "review_rule": self.review_rule,
            "files": self.files,
            "facts": self.facts,
            "findings": [
                {**f.__dict__, "severity": f.severity.value} for f in self.findings
            ],
        }

    def to_json(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(self.to_dict(), indent=2, default=str),
                              encoding="utf-8")


# --------------------------------------------------------------------------
# Reliable-window helpers (reused by the KPI engine)
# --------------------------------------------------------------------------

def reliable_window() -> tuple[pd.Period, pd.Period]:
    return pd.Period(sc.RELIABLE_WINDOW_START, "M"), pd.Period(sc.RELIABLE_WINDOW_END, "M")


def in_reliable_window(timestamps: pd.Series) -> pd.Series:
    """True where the timestamp's month lies inside the reliable window."""
    start, end = reliable_window()
    months = pd.to_datetime(timestamps).dt.to_period("M")
    return (months >= start) & (months <= end)


def iqr_outliers(values: pd.Series, k: float = IQR_K) -> dict:
    v = pd.to_numeric(values, errors="coerce").dropna()
    if v.empty:
        return {"count": 0, "fence": None, "max": None}
    q1, q3 = v.quantile(0.25), v.quantile(0.75)
    fence = float(q3 + k * (q3 - q1))
    return {"count": int((v > fence).sum()), "fence": round(fence, 2), "max": float(v.max())}


# --------------------------------------------------------------------------
# Validator
# --------------------------------------------------------------------------

class DatasetValidator:
    def __init__(self, tables: dict[str, pd.DataFrame], data_dir: str | None = None,
                 files: dict | None = None) -> None:
        self.tables = {name: df.copy() for name, df in tables.items()}
        self.data_dir = data_dir
        self.files = files or {}
        self.findings: list[Finding] = []
        self.facts: dict = {}
        self._unparsed: dict[str, dict[str, int]] = {}
        self._parse_dates()

    # ---- construction ----------------------------------------------------
    @classmethod
    def from_directory(cls, data_dir: str | Path) -> "DatasetValidator":
        data_dir = Path(data_dir)
        tables, files = {}, {}
        for name, fname in sc.FILES.items():
            path = data_dir / fname
            if not path.exists():
                continue
            dtype = {c: "string" for c in STRING_COLUMNS.get(name, [])}
            tables[name] = pd.read_csv(path, dtype=dtype or None)
            files[name] = {
                "file": fname,
                "rows": int(len(tables[name])),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        return cls(tables, data_dir=str(data_dir), files=files)

    def _parse_dates(self) -> None:
        for table, cols in sc.DATE_COLUMNS.items():
            df = self.tables.get(table)
            if df is None:
                continue
            for col in cols:
                if col not in df.columns:
                    continue
                parsed = pd.to_datetime(df[col], errors="coerce")
                bad = int((df[col].notna() & parsed.isna()).sum())
                if bad:
                    self._unparsed.setdefault(table, {})[col] = bad
                df[col] = parsed

    # ---- helpers ---------------------------------------------------------
    def _add(self, check: str, severity: Severity, table: str, message: str,
             count: int | None = None, detail: dict | None = None) -> None:
        self.findings.append(Finding(check, severity, table, message, count, detail))

    def _t(self, name: str) -> pd.DataFrame | None:
        return self.tables.get(name)

    # ---- checks ----------------------------------------------------------
    def check_schema(self) -> None:
        for table, expected in sc.EXPECTED_COLUMNS.items():
            df = self._t(table)
            if df is None:
                self._add("schema", Severity.ERROR, table, f"Table '{table}' is missing.")
                continue
            missing = [c for c in expected if c not in df.columns]
            extra = [c for c in df.columns if c not in expected]
            if missing:
                self._add("schema", Severity.ERROR, table,
                          f"Missing columns: {missing}", len(missing), {"missing": missing})
            if extra:
                self._add("schema", Severity.WARNING, table,
                          f"Unexpected columns: {extra}", len(extra), {"extra": extra})
            self.facts.setdefault("rows", {})[table] = int(len(df))

    def check_primary_keys(self) -> None:
        for table, key in sc.PRIMARY_KEYS.items():
            df = self._t(table)
            if df is None or any(c not in df.columns for c in key):
                continue
            nulls = int(df[key].isna().any(axis=1).sum())
            if nulls:
                self._add("primary_key_null", Severity.ERROR, table,
                          f"{nulls} rows have a null in key {key}.", nulls)
            dups = int(df.duplicated(subset=key, keep="first").sum())
            if dups:
                # review_id repeats in the source file; the per-order rule handles it.
                sev = Severity.WARNING if table == "reviews" else Severity.ERROR
                self._add("primary_key_duplicate", sev, table,
                          f"{dups} duplicate rows on key {key}.", dups, {"key": key})

    def check_foreign_keys(self) -> None:
        for fk in sc.FOREIGN_KEYS:
            child, parent = self._t(fk.child), self._t(fk.parent)
            if child is None or parent is None:
                continue
            values = child[fk.column].dropna()
            orphans = int((~values.isin(parent[fk.parent_column])).sum())
            if orphans:
                sev = Severity.ERROR if fk.required else Severity.WARNING
                self._add("foreign_key", sev, fk.child,
                          f"{orphans} rows in {fk.child}.{fk.column} have no match in "
                          f"{fk.parent}.{fk.parent_column}.", orphans,
                          {"column": fk.column, "parent": fk.parent})
        # Zip prefixes with no geolocation entry (informational: geolocation is a lookup only).
        geo = self._t("geolocation")
        if geo is not None:
            for table, col in (("customers", "customer_zip_code_prefix"),
                               ("sellers", "seller_zip_code_prefix")):
                df = self._t(table)
                if df is not None and col in df.columns:
                    n = int((~df[col].dropna().isin(geo["geolocation_zip_code_prefix"])).sum())
                    if n:
                        self._add("foreign_key", Severity.INFO, table,
                                  f"{n} rows have a zip prefix absent from geolocation.", n)

    def check_duplicates_and_missing(self) -> None:
        for table, df in self.tables.items():
            dup = int(df.duplicated().sum())
            if dup:
                sev = Severity.INFO if table == "geolocation" else Severity.WARNING
                self._add("duplicate_rows", sev, table, f"{dup} fully duplicated rows.", dup)
            miss = df.isna().sum()
            miss = miss[miss > 0]
            if len(miss):
                detail = {c: {"count": int(n), "pct": round(100 * n / len(df), 2)}
                          for c, n in miss.items()}
                self._add("missing_values", Severity.INFO, table,
                          f"Missing values in {len(miss)} column(s).", int(miss.sum()), detail)

    def check_dates(self) -> None:
        ranges = {}
        for table, cols in sc.DATE_COLUMNS.items():
            df = self._t(table)
            if df is None:
                continue
            for col in cols:
                if col not in df.columns:
                    continue
                bad = self._unparsed.get(table, {}).get(col, 0)
                if bad:
                    self._add("date_parse", Severity.ERROR, table,
                              f"{bad} values in {col} are not valid timestamps.", bad)
                s = df[col].dropna()
                if len(s):
                    ranges[f"{table}.{col}"] = {"min": str(s.min()), "max": str(s.max())}
        self.facts["date_ranges"] = ranges

    def check_temporal_coverage(self) -> None:
        orders = self._t("orders")
        if orders is None or "order_purchase_timestamp" not in orders.columns:
            return
        months = orders["order_purchase_timestamp"].dropna().dt.to_period("M")
        if months.empty:
            return
        counts = months.value_counts().sort_index()
        full = pd.period_range(counts.index.min(), counts.index.max(), freq="M")
        counts = counts.reindex(full, fill_value=0)
        start, end = reliable_window()
        monthly = [{"month": str(m), "orders": int(n),
                    "in_reliable_window": bool(start <= m <= end),
                    "sparse": bool(n < SPARSE_ORDERS_THRESHOLD)}
                   for m, n in counts.items()]
        self.facts["monthly_orders"] = monthly
        empty = [r["month"] for r in monthly if r["orders"] == 0]
        if empty:
            self._add("temporal_gap", Severity.WARNING, "orders",
                      f"Months with no orders inside the data span: {empty}", len(empty),
                      {"months": empty})
        outside = [r for r in monthly if not r["in_reliable_window"]]
        if outside:
            self._add("outside_reliable_window", Severity.INFO, "orders",
                      f"{len(outside)} month(s) fall outside the reliable window "
                      f"{sc.RELIABLE_WINDOW_START} to {sc.RELIABLE_WINDOW_END}.", len(outside),
                      {"months": {r["month"]: r["orders"] for r in outside}})
        inside_sparse = [r for r in monthly if r["in_reliable_window"] and r["sparse"]]
        if inside_sparse:
            self._add("sparse_month_in_window", Severity.WARNING, "orders",
                      f"{len(inside_sparse)} month(s) inside the reliable window have fewer than "
                      f"{SPARSE_ORDERS_THRESHOLD} orders.", len(inside_sparse),
                      {"months": [r["month"] for r in inside_sparse]})
        window_counts = [r["orders"] for r in monthly if r["in_reliable_window"]]
        if window_counts:
            self.facts["window_months"] = len(window_counts)
            self.facts["window_min_monthly_orders"] = min(window_counts)
        self.facts["order_status_counts"] = orders["order_status"].value_counts().to_dict() \
            if "order_status" in orders.columns else {}

    def check_consistency(self) -> None:
        o, it = self._t("orders"), self._t("order_items")
        pay, rev = self._t("payments"), self._t("reviews")
        if o is not None and {"order_status", "order_delivered_customer_date"} <= set(o.columns):
            delivered = o["order_status"] == "delivered"
            n = int((delivered & o["order_delivered_customer_date"].isna()).sum())
            if n:
                self._add("delivered_without_date", Severity.WARNING, "orders",
                          f"{n} delivered orders have no delivery date; excluded from delivery KPIs.", n)
            n = int((~delivered & o["order_delivered_customer_date"].notna()).sum())
            if n:
                self._add("delivery_date_on_undelivered", Severity.WARNING, "orders",
                          f"{n} non-delivered orders carry a delivery date.", n)
            pairs = [
                ("delivered_before_purchase", "order_delivered_customer_date",
                 "order_purchase_timestamp", Severity.ERROR),
                ("approved_before_purchase", "order_approved_at",
                 "order_purchase_timestamp", Severity.WARNING),
                ("delivered_before_carrier", "order_delivered_customer_date",
                 "order_delivered_carrier_date", Severity.WARNING),
                ("estimate_before_purchase", "order_estimated_delivery_date",
                 "order_purchase_timestamp", Severity.WARNING),
            ]
            for name, later, earlier, sev in pairs:
                if {later, earlier} <= set(o.columns):
                    n = int((o[later] < o[earlier]).sum())
                    if n:
                        self._add(name, sev, "orders", f"{n} orders: {later} is before {earlier}.", n)
        if o is not None and it is not None:
            no_items = o[~o["order_id"].isin(it["order_id"])]
            if len(no_items):
                self._add("orders_without_items", Severity.INFO, "orders",
                          f"{len(no_items)} orders have no item rows; excluded from value KPIs.",
                          len(no_items), {"by_status": no_items["order_status"].value_counts().to_dict()})
        if it is not None and pay is not None:
            self._check_payments(it, pay)
        if it is not None:
            for col, label in (("price", "non-positive price"), ("freight_value", "negative freight")):
                bad = int((it[col] <= 0).sum()) if col == "price" else int((it[col] < 0).sum())
                if bad:
                    self._add("invalid_value", Severity.ERROR, "order_items", f"{bad} rows with {label}.", bad)
        if pay is not None:
            zero = int((pay["payment_value"] == 0).sum())
            if zero:
                self._add("zero_payment", Severity.WARNING, "payments",
                          f"{zero} payment rows have value 0.", zero,
                          {"by_type": pay.loc[pay["payment_value"] == 0, "payment_type"].value_counts().to_dict()})
            neg = int((pay["payment_value"] < 0).sum())
            if neg:
                self._add("invalid_value", Severity.ERROR, "payments", f"{neg} negative payments.", neg)
        if rev is not None:
            bad = int((~rev["review_score"].between(1, 5)).sum())
            if bad:
                self._add("review_score_range", Severity.ERROR, "reviews",
                          f"{bad} review scores outside 1 to 5.", bad)
            multi = rev.groupby("order_id").size()
            multi = multi[multi > 1]
            if len(multi):
                self._add("multiple_reviews_per_order", Severity.INFO, "reviews",
                          f"{len(multi)} orders have more than one review; rule: {sc.REVIEW_RULE}.",
                          int(len(multi)), {"rule": sc.REVIEW_RULE})
            if {"review_creation_date", "review_answer_timestamp"} <= set(rev.columns):
                n = int((rev["review_answer_timestamp"] < rev["review_creation_date"]).sum())
                if n:
                    self._add("review_answer_before_creation", Severity.WARNING, "reviews",
                              f"{n} reviews answered before the survey was created.", n)
        cu, o = self._t("customers"), self._t("orders")
        if cu is not None and o is not None:
            merged = o.merge(cu[["customer_id", "customer_unique_id"]], on="customer_id", how="inner")
            per = merged.groupby("customer_unique_id")["order_id"].nunique()
            self.facts["customers"] = {
                "customer_ids": int(cu["customer_id"].nunique()),
                "unique_customers": int(per.size),
                "repeat_customers": int((per >= 2).sum()),
                "repeat_rate_pct": round(100 * float((per >= 2).mean()), 2),
            }

    def _check_payments(self, it: pd.DataFrame, pay: pd.DataFrame) -> None:
        items_total = (it.groupby("order_id")[["price", "freight_value"]].sum().sum(axis=1))
        paid = pay.groupby("order_id")["payment_value"].sum()
        both = pd.concat([items_total, paid], axis=1, keys=["items", "paid"]).dropna()
        no_pay = int((~items_total.index.isin(paid.index)).sum())
        if no_pay:
            self._add("items_without_payment", Severity.WARNING, "payments",
                      f"{no_pay} orders have items but no payment row.", no_pay)
        if len(both):
            # compare in whole cents: summing floats in a different order (pandas versions) must not move an order across the line
            mismatch = int(((both["items"] - both["paid"]).abs().round(2) > PAYMENT_TOLERANCE).sum())
            pct = round(100 * mismatch / len(both), 2)
            self.facts["payment_reconciliation"] = {
                "orders_compared": int(len(both)), "mismatched": mismatch, "mismatch_pct": pct,
                "tolerance_brl": PAYMENT_TOLERANCE}
            if mismatch:
                self._add("payment_vs_items", Severity.INFO, "payments",
                          f"{mismatch} orders ({pct}%) where items + freight differ from payments "
                          f"by more than {PAYMENT_TOLERANCE} BRL (interest, vouchers, rounding).",
                          mismatch)

    def check_outliers(self) -> None:
        targets = [("order_items", "price"), ("order_items", "freight_value"),
                   ("payments", "payment_value"), ("products", "product_weight_g")]
        out = {}
        for table, col in targets:
            df = self._t(table)
            if df is not None and col in df.columns:
                out[f"{table}.{col}"] = iqr_outliers(df[col])
        o = self._t("orders")
        if o is not None and {"order_delivered_customer_date", "order_purchase_timestamp"} <= set(o.columns):
            days = (o["order_delivered_customer_date"] - o["order_purchase_timestamp"]).dt.total_seconds() / 86400
            out["orders.delivery_days"] = iqr_outliers(days)
        self.facts["outliers"] = out
        for key, r in out.items():
            if r["count"]:
                self._add("outliers", Severity.INFO, key.split(".")[0],
                          f"{r['count']} values in {key} above the IQR fence ({r['fence']}); "
                          f"max {r['max']}. Kept, not removed.", r["count"], r)

    # ---- orchestration ---------------------------------------------------
    def validate(self) -> ValidationReport:
        self.findings, self.facts = [], {}
        self.check_schema()
        self.check_primary_keys()
        self.check_foreign_keys()
        self.check_duplicates_and_missing()
        self.check_dates()
        self.check_temporal_coverage()
        self.check_consistency()
        self.check_outliers()
        return ValidationReport(
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            data_dir=self.data_dir,
            reliable_window={"start": sc.RELIABLE_WINDOW_START, "end": sc.RELIABLE_WINDOW_END,
                             "sparse_orders_threshold": SPARSE_ORDERS_THRESHOLD},
            review_rule=sc.REVIEW_RULE,
            files=self.files,
            facts=self.facts,
            findings=list(self.findings),
        )
