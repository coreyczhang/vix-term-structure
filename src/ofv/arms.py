"""Three arms for the volatility-forecasting test, scored per horizon.

    har_lin    Ridge on the HAR ladder            (the classic linear benchmark)
    har_gbm    GBM on the HAR ladder              (same model as the test arm, the FAIR bar)
    flow       GBM on HAR + the order-flow block  (the test arm)

flow gain = flow - har_gbm isolates the order-flow features with the model class held fixed,
so a gain is not just nonlinearity a linear HAR would have missed. That is the honest marginal
effect. har_lin is reported only to show how much of the lift is nonlinearity vs. flow.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

GBM_KW = {"max_iter": 200, "learning_rate": 0.05, "max_leaf_nodes": 31, "random_state": 0}


def oos_r2(y, p, ybar) -> float:
    """Out-of-sample R2 against the TRAIN mean, matching the lab's convention."""
    return 1.0 - np.sum((y - p) ** 2) / np.sum((y - ybar) ** 2)


@dataclass
class ArmResult:
    horizon: str
    har_lin: float
    har_gbm: float
    flow: float

    @property
    def flow_gain(self) -> float:
        """Order flow's marginal R2 over HAR, same model (GBM) on both sides."""
        return self.flow - self.har_gbm

    @property
    def nonlin_gain(self) -> float:
        """How much of the HAR fit is nonlinearity (GBM over Ridge)."""
        return self.har_gbm - self.har_lin


def run_arms(X_har_tr, X_har_va, X_flow_tr, X_flow_va, y_tr_by_h, y_va_by_h,
             *, random_state: int = 0) -> list[ArmResult]:
    """Fit the three arms on one train/validation split, score every horizon.

    X_flow_* must be HAR columns followed by the FLOW columns, so the flow arm strictly
    extends the HAR feature set.
    """
    gbm_kw = {**GBM_KW, "random_state": random_state}
    sc = StandardScaler().fit(X_har_tr)
    Xh_tr_s, Xh_va_s = sc.transform(X_har_tr), sc.transform(X_har_va)

    out: list[ArmResult] = []
    for h, y_tr in y_tr_by_h.items():
        y_va = y_va_by_h[h]
        ybar = float(np.mean(y_tr))
        lin = Ridge(alpha=1.0).fit(Xh_tr_s, y_tr)
        hgb = HistGradientBoostingRegressor(**gbm_kw).fit(X_har_tr, y_tr)
        fgb = HistGradientBoostingRegressor(**gbm_kw).fit(X_flow_tr, y_tr)
        out.append(ArmResult(
            horizon=h,
            har_lin=oos_r2(y_va, lin.predict(Xh_va_s), ybar),
            har_gbm=oos_r2(y_va, hgb.predict(X_har_va), ybar),
            flow=oos_r2(y_va, fgb.predict(X_flow_va), ybar),
        ))
    return out
