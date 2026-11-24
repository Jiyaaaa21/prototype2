"""
Expert opinion as structured input, not decoration.

Two kinds of expert knowledge enter the twin:
 1. ELASTICITY EXPERTS: published estimates (config/evidence.py) plus any experts the user
    adds (name, estimate, confidence). They are combined by a linear opinion pool (a
    confidence-weighted mixture), which gives a central value for tuning and a range for
    robustness tests. Olist itself cannot estimate elasticity.
 2. TUNING EXPERTS: classical controller-tuning rules (src/control/tuning.py).

Nothing here is an invented opinion: the default panel holds only the two published means.
The spread each expert is given is a user-set assumption (published means come from
different markets and carry no Olist-specific uncertainty).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import norm

from config.evidence import LITERATURE_ELASTICITIES


@dataclass(frozen=True)
class Expert:
    name: str
    elasticity: float
    confidence: float = 1.0
    basis: str = "User judgement"
    note: str = ""

    def __post_init__(self):
        if not self.elasticity < 0:
            raise ValueError("Expert elasticity must be negative.")
        if not 0 < self.confidence <= 1:
            raise ValueError("Confidence must be in (0, 1].")


LITERATURE_EXPERTS = tuple(Expert(n, e, 1.0, "Literature") for n, e in LITERATURE_ELASTICITIES.items())


class ExpertPanel:
    def __init__(self, experts=LITERATURE_EXPERTS, spread: float = 0.5):
        if spread <= 0:
            raise ValueError("spread must be positive.")
        if not experts:
            raise ValueError("A panel needs at least one expert.")
        self.experts = tuple(experts)
        self.spread = float(spread)

    def with_expert(self, expert: Expert) -> "ExpertPanel":
        return ExpertPanel(self.experts + (expert,), self.spread)

    def _w(self) -> np.ndarray:
        c = np.array([x.confidence for x in self.experts], float)
        return c / c.sum()

    def _cdf(self, x: float) -> float:
        e = np.array([x_.elasticity for x_ in self.experts])
        return float(np.sum(self._w() * norm.cdf(x, loc=e, scale=self.spread)))

    def quantile(self, q: float) -> float:
        lo, hi = -10.0, 0.0
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if self._cdf(mid) < q:
                lo = mid
            else:
                hi = mid
        return min(0.5 * (lo + hi), -0.05)

    def pooled(self) -> dict:
        w, e = self._w(), np.array([x.elasticity for x in self.experts])
        mean = float(np.sum(w * e))
        sd = float(np.sqrt(np.sum(w * (self.spread ** 2 + e ** 2)) - mean ** 2))
        return {"mean": mean, "sd": sd, "p10": self.quantile(0.10), "p50": self.quantile(0.50),
                "p90": self.quantile(0.90), "min": float(e.min()), "max": float(e.max()),
                "n_experts": len(self.experts), "disagreement": float(e.max() - e.min())}

    def robustness_set(self) -> list[float]:
        """Elasticities to stress a controller against: expert extremes and the pooled mean."""
        p = self.pooled()
        return sorted({round(p["max"], 3), round(p["mean"], 3), round(p["min"], 3)}, reverse=True)

    def table(self) -> pd.DataFrame:
        w = self._w()
        return pd.DataFrame([{"Expert": x.name, "Elasticity": x.elasticity, "Confidence": x.confidence,
                              "Pool weight": wi, "Basis": x.basis, "Note": x.note}
                             for x, wi in zip(self.experts, w)])
