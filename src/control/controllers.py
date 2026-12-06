"""
PI controller family for the business twin.

All controllers share one interface and work in the loop's own units:
    r, y : setpoint and measurement (orders index, or seller margin rate)
    u    : lever (discount fraction, or commission rate)
    direction +1: error > 0 raises the lever (discount);  -1 lowers it (commission)

Variants (Astrom & Hagglund, "Advanced PID Control", 2006, unless noted):
  P            proportional only: reference showing the steady-state offset
  PI           positional PI, output clamped, integrator NOT protected (windup-prone)
  PI-AW        PI + back-calculation anti-windup
  PI-Velocity  incremental form with output clamp and rate limit (no integrator state)
  PI-2DOF      setpoint-weighted PI: damps setpoint steps, keeps disturbance rejection
  PI-FF        PI + feedforward from the model (setpoint/known shock, or a decoupler)
  PI-GS        gain-scheduled PI: gains follow the plant gain at the operating point
  PI-Deadband  PI ignoring small errors, with rate limit: fewer, bigger moves
Extended family (the PI Control page; Astrom & Hagglund 2006, Smith 1957):
  PID          PI-AW plus a filtered derivative on the measurement (no kick on target changes)
  PI-Smith     PI-AW around a Smith predictor: the loop sees a model's undelayed response,
               so it can be tuned as if there were no dead time
  PI-Cascade   an outer PI sets the target of an inner PI (src/control/autopilot.py)
"""
from __future__ import annotations

from collections import deque

from dataclasses import dataclass

import numpy as np


def _clip(x: float, lo: float, hi: float) -> float:
    return float(min(max(x, lo), hi))


class Controller:
    kind = "base"

    def __init__(self, kp: float, ki: float, u_bias: float, u_min: float, u_max: float,
                 direction: int = +1, ts: float = 1.0, **kw):
        if direction not in (+1, -1):
            raise ValueError("direction must be +1 or -1")
        if u_min >= u_max:
            raise ValueError("u_min must be below u_max")
        if kp < 0 or ki < 0:
            raise ValueError("Controller gains are magnitudes and must be >= 0.")
        self.kp, self.ki, self.u_bias = float(kp), float(ki), float(u_bias)
        self.u_min, self.u_max = float(u_min), float(u_max)
        self.dir, self.ts = direction, float(ts)
        self.params = kw
        self.reset()

    def reset(self) -> None:
        self.i = 0.0
        self.u = _clip(self.u_bias, self.u_min, self.u_max)
        self.saturated = False
        self.e_prev = 0.0
        self.first = True

    def update(self, r: float, y: float, ctx: dict | None = None) -> float:  # pragma: no cover
        raise NotImplementedError

    # shared helper: clamp, record saturation
    def _out(self, u_raw: float) -> float:
        u = _clip(u_raw, self.u_min, self.u_max)
        self.saturated = abs(u - u_raw) > 1e-12
        self.u = u
        return u


class PController(Controller):
    kind = "P"

    def update(self, r, y, ctx=None):
        return self._out(self.u_bias + self.dir * self.kp * (r - y))


class PIController(Controller):
    """Positional PI. The integrator keeps accumulating while the output is clamped."""
    kind = "PI"

    def update(self, r, y, ctx=None):
        e = r - y
        self.i += self.ki * e * self.ts
        return self._out(self.u_bias + self.dir * (self.kp * e + self.i))


class PIAntiWindup(Controller):
    """
    Back-calculation anti-windup: bleed the integrator by (u_clamped - u_raw)/Tt.
    The integrator is updated BEFORE the output is formed, exactly like the plain PI,
    so with no saturation this controller is identical to PI (only saturation differs).
    """
    kind = "PI-AW"

    def __init__(self, *a, tt_ratio: float = 0.5, **kw):
        self.tt_ratio = tt_ratio
        super().__init__(*a, **kw)

    def _tt(self) -> float:
        ti = self.kp / self.ki if self.ki > 0 else 1e9
        return max(self.tt_ratio * ti, self.ts)

    def _pi_step(self, e_p: float, e_i: float, u_base: float, gain: float = 1.0,
                 rate_limit: float | None = None) -> float:
        i_new = self.i + gain * self.ki * e_i * self.ts
        u_raw = u_base + self.dir * (gain * self.kp * e_p + i_new)
        u_cmd = u_raw
        if rate_limit is not None:
            u_cmd = _clip(u_raw, self.u - rate_limit, self.u + rate_limit)
        u = self._out(u_cmd)
        self.i = i_new + (self.ts / self._tt()) * self.dir * (u - u_raw)
        return u

    def update(self, r, y, ctx=None):
        e = r - y
        return self._pi_step(e, e, self.u_bias)


class PIVelocity(Controller):
    kind = "PI-Velocity"

    def __init__(self, *a, rate_limit: float | None = None, **kw):
        self.rate_limit = rate_limit
        super().__init__(*a, **kw)

    def update(self, r, y, ctx=None):
        e = r - y
        de = 0.0 if self.first else e - self.e_prev
        self.first, self.e_prev = False, e
        du = self.dir * (self.kp * de + self.ki * e * self.ts)
        if self.rate_limit is not None:
            du = _clip(du, -self.rate_limit, self.rate_limit)
        return self._out(self.u + du)       # previous u is already clamped: no windup


class PITwoDOF(PIAntiWindup):
    """P acts on (b*r - y); I acts on (r - y). b < 1 softens setpoint steps."""
    kind = "PI-2DOF"

    def __init__(self, *a, b: float = 0.5, **kw):
        if not 0.0 <= b <= 1.0:
            raise ValueError("setpoint weight b must be in [0, 1]")
        self.b = b
        super().__init__(*a, **kw)

    def update(self, r, y, ctx=None):
        return self._pi_step(self.b * r - y, r - y, self.u_bias)


class PIFeedforward(PIAntiWindup):
    """
    ctx['u_ff'] is the model-inverse lever; the PI only trims the model error.
    Both the feedforward and the setpoint seen by the feedback error pass through a
    reference model (first-order, ff_tau = the plant's lag plus dead time). Without it
    the integrator accumulates the plant's natural lag as if it were error, and
    feedforward plus integral action overshoot together.
    """
    kind = "PI-FF"

    def __init__(self, *a, ff_tau: float = 0.0, **kw):
        self.ff_tau = ff_tau
        super().__init__(*a, **kw)

    def reset(self):
        super().reset()
        self._ff = None
        self._rf = None

    def update(self, r, y, ctx=None):
        ff = (ctx or {}).get("u_ff", self.u_bias)
        if self._ff is None:
            self._ff, self._rf = ff, r
        else:
            a = self.ts / (self.ff_tau + self.ts)
            self._ff += a * (ff - self._ff)
            self._rf += a * (r - self._rf)
        e = self._rf - y
        return self._pi_step(e, e, self._ff)


class PIGainScheduled(PIAntiWindup):
    """ctx['gain_ratio'] = nominal plant gain / gain at the operating point."""
    kind = "PI-GS"

    def update(self, r, y, ctx=None):
        g = _clip((ctx or {}).get("gain_ratio", 1.0), 0.3, 3.0)
        e = r - y
        return self._pi_step(e, e, self.u_bias, gain=g)


class PIDeadband(PIAntiWindup):
    kind = "PI-Deadband"

    def __init__(self, *a, deadband: float = 0.02, rate_limit: float | None = None, **kw):
        if deadband < 0:
            raise ValueError("deadband must be >= 0")
        self.deadband, self.rate_limit = deadband, rate_limit
        super().__init__(*a, **kw)

    def update(self, r, y, ctx=None):
        e = r - y
        e_eff = 0.0 if abs(e) <= self.deadband else e - np.sign(e) * self.deadband
        return self._pi_step(e_eff, e_eff, self.u_bias, rate_limit=self.rate_limit)


class PIDController(PIAntiWindup):
    """PI-AW plus derivative on the measurement, low-pass filtered (Tf = Td / filter_n)."""
    kind = "PID"

    def __init__(self, *a, kd: float = 0.0, filter_n: float = 5.0, **kw):
        if kd < 0:
            raise ValueError("kd must be >= 0")
        self.kd, self.filter_n = float(kd), float(filter_n)
        super().__init__(*a, **kw)

    def reset(self):
        super().reset()
        self.y_prev = None
        self.d_f = 0.0

    def update(self, r, y, ctx=None):
        dy = 0.0 if self.y_prev is None else (y - self.y_prev) / self.ts
        self.y_prev = y
        td = self.kd / self.kp if self.kp > 0 else 0.0
        tf = td / self.filter_n
        a = tf / (tf + self.ts) if tf > 0 else 0.0
        self.d_f = a * self.d_f + (1 - a) * dy
        e = r - y
        return self._pi_step(e, e, self.u_bias + self.dir * (-self.kd * self.d_f))


class PISmithPredictor(PIAntiWindup):
    """
    Smith predictor: a first-order model (gain model_k in measurement units per lever unit, lag model_tau) runs
    alongside the plant. The PI acts on y + (model now - model delay_samples ago), i.e. on an estimate of the
    response without the dead time.
    """
    kind = "PI-Smith"

    def __init__(self, *a, model_k: float = 0.0, model_tau: float = 1.0, delay_samples: int = 1, **kw):
        if model_tau <= 0 or delay_samples < 0:
            raise ValueError("model_tau must be > 0 and delay_samples >= 0")
        self.model_k, self.model_tau, self.delay = float(model_k), float(model_tau), int(delay_samples)
        super().__init__(*a, **kw)

    def reset(self):
        super().reset()
        self.x = 0.0
        self.hist: deque = deque(maxlen=self.delay + 1)

    def update(self, r, y, ctx=None):
        self.hist.append(self.x)
        x_delayed = self.hist[0] if len(self.hist) > self.delay else 0.0
        y_s = y + self.x - x_delayed
        e = r - y_s
        u = self._pi_step(e, e, self.u_bias)
        phi = float(np.exp(-self.ts / self.model_tau))
        self.x = phi * self.x + self.model_k * (1 - phi) * (u - self.u_bias)
        return u


CONTROLLERS = {c.kind: c for c in (PController, PIController, PIAntiWindup, PIVelocity,
                                   PITwoDOF, PIFeedforward, PIGainScheduled, PIDeadband)}

DESCRIPTIONS = {
    "P": "Proportional only. Leaves a permanent offset; the baseline for comparison.",
    "PI": "Classic PI. Removes the offset but winds up when the lever hits its bounds.",
    "PI-AW": "PI with back-calculation anti-windup: recovers quickly after saturation.",
    "PI-Velocity": "Incremental PI with rate limit: bumpless, no integrator to wind up.",
    "PI-2DOF": "Setpoint-weighted PI: less overshoot on target changes, same disturbance rejection.",
    "PI-FF": "PI plus model feedforward: acts before the error appears (targets, known events, decoupling).",
    "PI-GS": "Gain-scheduled PI: re-scales gains as freight share and discount depth change the plant gain.",
    "PI-Deadband": "PI that ignores small errors and limits move size: fewer price moves, less noise chasing.",
}


EXTENDED = {**CONTROLLERS, "PID": PIDController, "PI-Smith": PISmithPredictor}

DESCRIPTIONS_EXTENDED = {
    **DESCRIPTIONS,
    "PID": "PI-AW plus a filtered derivative on the measurement: damps the response by reacting to the trend.",
    "PI-Smith": "PI around a Smith predictor: a model removes the dead time from what the controller sees.",
    "PI-Cascade": "Two PIs in series: the outer one sets the target of a faster inner one.",
}


def make_controller(kind: str, kp: float, ki: float, u_bias: float, u_min: float,
                    u_max: float, direction: int = +1, ts: float = 1.0, **kw) -> Controller:
    if kind not in EXTENDED:
        raise KeyError(f"Unknown controller '{kind}'. Choose from {sorted(EXTENDED)}")
    return EXTENDED[kind](kp, ki, u_bias, u_min, u_max, direction=direction, ts=ts, **kw)
