"""Action recommender: a transparent response playbook plus a learned ranker.

How actions are chosen
----------------------
1. Response playbook (PLAYBOOK below): each action lists the measured conditions that
   trigger it, e.g. "density >= 70% of safe capacity". An action is recommended only
   when one of its conditions is met by the live readings.
2. Strength (shown in the UI as "match"): how far the readings are past the trigger,
   squashed to 0..1 with a logistic curve. 50% = just at the threshold, ~90% = well past it.
   This is NOT a probability that the action is correct, and it is never a constant 100%.
3. Gradient Boosting model: trained on synthetic samples labelled by the same playbook.
   Because those labels are deterministic, its probability is ~1.0 almost everywhere,
   which is why it was showing "100% confidence". It is kept only as a cross-check
   ("model_probability" in the action payload), not as the confidence figure.

Viva line:
"Actions come from an auditable response playbook; each card shows which measured
condition triggered it and how far past the threshold the zone is. A Gradient Boosting
model trained on playbook-labelled synthetic data is reported as a consistency check."
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import joblib
import numpy as np

logger = logging.getLogger(__name__)
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.multioutput import MultiOutputClassifier
from sklearn.preprocessing import StandardScaler

from app.domain.entities.crowd import ActionType


ACTION_ORDER: list[ActionType] = [
    ActionType.OPEN_EXIT,
    ActionType.DEPLOY_GUARDS,
    ActionType.REDIRECT_ZONE,
    ActionType.ACTIVATE_PA,
    ActionType.ROUTE_EVACUATION,
    ActionType.DEPLOY_MEDICAL,
    ActionType.HOLD_INGRESS,
    ActionType.CLOSE_EXIT,
]

FEATURE_NAMES = [
    "dcrs",
    "density_norm",
    "speed_drop",
    "opposing_flow",
    "exit_pressure",
    "abnormal_motion",
    "forecast_surge",
    "historical_hotspot",
    "weather_factor",
    "band_code",
]

DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "models" / "gb_action_recommender.joblib"
)


@dataclass
class RankedAction:
    action_type: ActionType
    score: float
    priority: int
    trigger: str = ""
    model_probability: float | None = None


# (feature, threshold, scale, human label). Scale = distance past the threshold that
# moves strength from 50% to ~73%.
_C = tuple[str, float, float, str]

PLAYBOOK: dict[ActionType, list[list[_C]]] = {
    ActionType.OPEN_EXIT: [
        [("dcrs", 55, 8, "Risk score")],
        [("density_norm", 0.7, 0.08, "Density vs safe capacity")],
        [("exit_pressure", 0.7, 0.1, "Exit pressure")],
    ],
    ActionType.DEPLOY_GUARDS: [
        [("dcrs", 50, 8, "Risk score")],
        [("opposing_flow", 0.45, 0.08, "Counter-flow")],
        [("density_norm", 0.65, 0.08, "Density vs safe capacity")],
    ],
    ActionType.REDIRECT_ZONE: [
        [("density_norm", 0.75, 0.08, "Density vs safe capacity")],
        [("forecast_surge", 0.5, 0.1, "Forecast density rise (p/m²)")],
        [("historical_hotspot", 0.5, 0.1, "Historical hotspot")],
    ],
    ActionType.ACTIVATE_PA: [
        [("dcrs", 45, 8, "Risk score")],
        [("speed_drop", 0.35, 0.08, "Speed drop")],
        [("opposing_flow", 0.4, 0.08, "Counter-flow")],
    ],
    ActionType.ROUTE_EVACUATION: [
        [("exit_pressure", 0.65, 0.1, "Exit pressure")],
        [("dcrs", 70, 6, "Risk score"), ("density_norm", 0.7, 0.08, "Density vs safe capacity")],
    ],
    ActionType.DEPLOY_MEDICAL: [
        [("abnormal_motion", 0.55, 0.08, "Abnormal motion")],
        [("dcrs", 80, 5, "Risk score")],
        [("speed_drop", 0.6, 0.08, "Speed drop"), ("density_norm", 0.8, 0.08, "Density vs safe capacity")],
    ],
    ActionType.HOLD_INGRESS: [
        [("band_code", 3, 0.5, "Risk band"), ("forecast_surge", 0.4, 0.1, "Forecast density rise (p/m²)")],
        [("dcrs", 85, 5, "Risk score")],
    ],
    ActionType.CLOSE_EXIT: [
        [("weather_factor", 0.9, 0.05, "Weather severity"),
         ("dcrs", -40, 8, "Risk score below 40"),
         ("density_norm", -0.3, 0.08, "Density below 30%")],
    ],
}


def _logistic(x: float) -> float:
    return float(1.0 / (1.0 + np.exp(-max(min(x, 30.0), -30.0))))


def _fmt(name: str, v: float) -> str:
    if name == "density_norm":
        return f"{v * 100:.0f}%"
    if name == "dcrs":
        return f"{abs(v):.0f}"
    return f"{v:.2f}"


def playbook_strengths(values: dict[str, float]) -> dict[ActionType, tuple[float, str]]:
    """Return {action: (strength 0..1, trigger text)} for every action whose rule fires."""
    out: dict[ActionType, tuple[float, str]] = {}
    for action, groups in PLAYBOOK.items():
        best: tuple[float, str] | None = None
        for group in groups:
            terms = []
            ok = True
            for feat, thr, scale, label in group:
                raw = float(values.get(feat, 0.0))
                # negative threshold = "below |thr|" condition
                v, t = (-raw, thr) if thr < 0 else (raw, thr)
                if v < t:
                    ok = False
                    break
                cmp = "<" if thr < 0 else "≥"
                terms.append(
                    (_logistic((v - t) / scale), f"{label} {_fmt(feat, raw)} ({cmp} {_fmt(feat, abs(thr))})")
                )
            if not ok or not terms:
                continue
            # capped below 1: a threshold rule never makes an action certain
            strength = min(0.99, min(t[0] for t in terms))
            text = " and ".join(t[1] for t in terms)
            if best is None or strength > best[0]:
                best = (strength, text)
        if best is not None:
            out[action] = best

    # High risk but no specific trigger: baseline response set
    dcrs = float(values.get("dcrs", 0.0))
    if not out and dcrs >= 60:
        s = min(0.99, _logistic((dcrs - 60) / 8))
        for a in (ActionType.OPEN_EXIT, ActionType.DEPLOY_GUARDS, ActionType.ACTIVATE_PA):
            out[a] = (s, f"Risk score {dcrs:.0f} (≥ 60), no single dominant factor")
    return out


def _band_code(band: str) -> float:
    return {"green": 0.0, "yellow": 1.0, "orange": 2.0, "red": 3.0}.get(band.lower(), 1.0)


def _label_from_features(row: np.ndarray) -> np.ndarray:
    (
        dcrs,
        density_norm,
        speed_drop,
        opposing_flow,
        exit_pressure,
        abnormal_motion,
        forecast_surge,
        historical_hotspot,
        weather_factor,
        band_code,
    ) = row

    y = np.zeros(len(ACTION_ORDER), dtype=int)

    if dcrs >= 55 or density_norm >= 0.7 or exit_pressure >= 0.7:
        y[0] = 1
    if dcrs >= 50 or opposing_flow >= 0.45 or density_norm >= 0.65:
        y[1] = 1
    if density_norm >= 0.75 or forecast_surge >= 0.5 or historical_hotspot >= 0.5:
        y[2] = 1
    if dcrs >= 45 or speed_drop >= 0.35 or opposing_flow >= 0.4:
        y[3] = 1
    if exit_pressure >= 0.65 or (dcrs >= 70 and density_norm >= 0.7):
        y[4] = 1
    if abnormal_motion >= 0.55 or dcrs >= 80 or (speed_drop >= 0.6 and density_norm >= 0.8):
        y[5] = 1
    if (band_code >= 3 and forecast_surge >= 0.4) or dcrs >= 85:
        y[6] = 1
    if weather_factor >= 0.9 and dcrs < 40 and density_norm < 0.3:
        y[7] = 1

    if dcrs >= 60 and y.sum() == 0:
        y[0] = 1
        y[1] = 1
        y[3] = 1
    return y


def _make_training_set(n: int = 2500, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    X = np.zeros((n, len(FEATURE_NAMES)), dtype=float)
    Y = np.zeros((n, len(ACTION_ORDER)), dtype=int)

    for i in range(n):
        dcrs = float(rng.uniform(5, 98))
        density_norm = float(np.clip(rng.normal(dcrs / 100.0, 0.15), 0, 2))
        speed_drop = float(np.clip(rng.beta(2, 3) * (dcrs / 90), 0, 1))
        opposing_flow = float(np.clip(rng.beta(2, 4) * (dcrs / 85), 0, 1))
        exit_pressure = float(np.clip(rng.beta(2, 3) * (dcrs / 80), 0, 2))
        abnormal_motion = float(np.clip(rng.beta(2, 5) * (dcrs / 90), 0, 1))
        forecast_surge = float(np.clip(rng.gamma(2, 0.15) * (dcrs / 100), 0, 2))
        historical_hotspot = float(rng.uniform(0, 1))
        weather_factor = float(
            rng.choice([0, 0, 0, 0.3, 0.6, 0.9], p=[0.5, 0.15, 0.1, 0.1, 0.1, 0.05])
        )
        if dcrs < 40:
            band = 0.0 if dcrs < 25 else 1.0
        elif dcrs < 60:
            band = 1.0 if dcrs < 50 else 2.0
        elif dcrs < 80:
            band = 2.0
        else:
            band = 3.0

        row = np.array(
            [
                dcrs,
                density_norm,
                speed_drop,
                opposing_flow,
                exit_pressure,
                abnormal_motion,
                forecast_surge,
                historical_hotspot,
                weather_factor,
                band,
            ],
            dtype=float,
        )
        X[i] = row
        Y[i] = _label_from_features(row)
    return X, Y


class GradientBoostingActionRecommender:
    """Supervised multi-label Gradient Boosting for action recommendation."""

    def __init__(self, n_estimators: int = 80, random_state: int = 42):
        self.scaler = StandardScaler()
        base = GradientBoostingClassifier(
            n_estimators=n_estimators,
            max_depth=3,
            learning_rate=0.08,
            random_state=random_state,
        )
        self.model = MultiOutputClassifier(base)
        self._fitted = False

    def fit(self, n_samples: int = 2500) -> "GradientBoostingActionRecommender":
        X, Y = _make_training_set(n_samples)
        Xs = self.scaler.fit_transform(X)
        self.model.fit(Xs, Y)
        self._fitted = True
        return self

    def save(self, path: Path | str | None = None) -> Path:
        if not self._fitted:
            self.fit()
        out = Path(path) if path else DEFAULT_MODEL_PATH
        out.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"scaler": self.scaler, "model": self.model}, out)
        return out

    @classmethod
    def load(cls, path: Path | str | None = None) -> "GradientBoostingActionRecommender":
        src = Path(path) if path else DEFAULT_MODEL_PATH
        payload = joblib.load(src)
        obj = cls()
        obj.scaler = payload["scaler"]
        obj.model = payload["model"]
        obj._fitted = True
        return obj

    def status(self) -> dict:
        return {
            "algorithm": "Response playbook + GradientBoostingClassifier cross-check",
            "training_data": "synthetic samples labelled by the playbook (not real incidents)",
            "confidence_meaning": "strength past the trigger threshold; 0.5 = at threshold",
            "wrapper": "MultiOutputClassifier",
            "fitted": self._fitted,
            "n_actions": len(ACTION_ORDER),
            "features": FEATURE_NAMES,
            "actions": [a.value for a in ACTION_ORDER],
            "model_path": str(DEFAULT_MODEL_PATH),
            "model_cached_on_disk": DEFAULT_MODEL_PATH.exists(),
            "top_importances": self.top_feature_importances(5) if self._fitted else [],
        }

    def feature_vector(
        self,
        *,
        dcrs: float,
        band: str,
        features: dict[str, float],
    ) -> np.ndarray:
        return np.array(
            [
                [
                    dcrs,
                    features.get("density_norm", 0.0),
                    features.get("speed_drop", 0.0),
                    features.get("opposing_flow", 0.0),
                    features.get("exit_pressure", 0.0),
                    features.get("abnormal_motion", 0.0),
                    features.get("forecast_surge", 0.0),
                    features.get("historical_hotspot", 0.0),
                    features.get("weather_factor", 0.0),
                    _band_code(band),
                ]
            ],
            dtype=float,
        )

    def predict_scores(
        self,
        *,
        dcrs: float,
        band: str,
        features: dict[str, float],
    ) -> dict[ActionType, float]:
        if not self._fitted:
            self.fit()
        x = self.feature_vector(dcrs=dcrs, band=band, features=features)
        xs = self.scaler.transform(x)
        scores: dict[ActionType, float] = {}
        for idx, est in enumerate(self.model.estimators_):
            proba = est.predict_proba(xs)[0]
            classes = list(est.classes_)
            p_pos = float(proba[classes.index(1)]) if 1 in classes else 0.0
            scores[ACTION_ORDER[idx]] = p_pos
        return scores

    def recommend(
        self,
        *,
        dcrs: float,
        band: str,
        features: dict[str, float],
        threshold: float = 0.45,
        top_k: int = 6,
    ) -> list[RankedAction]:
        """Playbook decides and grades; the GB probability is attached as a cross-check."""
        values = dict(features)
        values["dcrs"] = float(dcrs)
        values["band_code"] = _band_code(band)
        fired = playbook_strengths(values)
        try:
            model_p = self.predict_scores(dcrs=dcrs, band=band, features=features)
        except Exception:  # noqa: BLE001
            model_p = {}
        ranked = [
            RankedAction(
                action_type=a,
                score=round(strength, 3),
                priority=0,
                trigger=text,
                model_probability=(round(model_p[a], 3) if a in model_p else None),
            )
            for a, (strength, text) in fired.items()
        ]
        # strongest trigger first; equal strength falls back to the playbook's action order
        ranked.sort(key=lambda r: (-r.score, ACTION_ORDER.index(r.action_type)))
        ranked = ranked[:top_k]
        for i, r in enumerate(ranked):
            r.priority = i + 1
        return ranked

    def top_feature_importances(self, k: int = 5) -> list[tuple[str, float]]:
        if not self._fitted:
            self.fit()
        imps = np.zeros(len(FEATURE_NAMES), dtype=float)
        for est in self.model.estimators_:
            imps += est.feature_importances_
        imps /= max(len(self.model.estimators_), 1)
        order = np.argsort(imps)[::-1][:k]
        return [(FEATURE_NAMES[i], float(imps[i])) for i in order]


# Backward-compatible alias used by CDSE / tests
RandomForestActionRecommender = GradientBoostingActionRecommender


@lru_cache(maxsize=1)
def get_action_recommender() -> GradientBoostingActionRecommender:
    """Load persisted GB model if present; otherwise train and save. Cached in-memory."""
    if DEFAULT_MODEL_PATH.exists():
        try:
            rec = GradientBoostingActionRecommender.load(DEFAULT_MODEL_PATH)
            logger.info("Loaded cached GB recommender from %s", DEFAULT_MODEL_PATH)
            return rec
        except Exception:  # noqa: BLE001
            pass
    rec = GradientBoostingActionRecommender().fit()
    try:
        rec.save(DEFAULT_MODEL_PATH)
        logger.info("Fitted and saved GB recommender to %s", DEFAULT_MODEL_PATH)
    except Exception:  # noqa: BLE001
        pass
    return rec


def warm_recommender() -> dict:
    """Force-load GB model into memory (startup warmup)."""
    rec = get_action_recommender()
    return rec.status()


def apply_safety_constraints(
    ranked: Iterable[RankedAction],
    *,
    available_exits: list[str],
    adjacent_zones: list[str],
) -> list[RankedAction]:
    """Hard safety filter ONLY — does not invent recommendations."""
    safe: list[RankedAction] = []
    for r in ranked:
        if r.action_type == ActionType.CLOSE_EXIT and len(available_exits) <= 1:
            continue
        if r.action_type == ActionType.OPEN_EXIT and not available_exits:
            continue
        if r.action_type == ActionType.REDIRECT_ZONE and not adjacent_zones:
            continue
        safe.append(r)
    return safe
