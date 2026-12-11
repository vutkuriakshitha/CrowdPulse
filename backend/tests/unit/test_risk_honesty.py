"""Risk score must come from measured values: empty/sparse zones stay low, no invented surge."""

import time
from uuid import uuid4

from app.ai.forecasting.zone_forecaster import ZoneGraphForecaster, state_from_metrics
from app.ai.risk.dcrs import DCRSEngine
from app.ai.risk.zone_metrics import build_zone_metrics, density_trend_per_min


def _m(count, density, speed=None, samples=0, opposing=0.0, trend=0.0):
    return build_zone_metrics(
        str(uuid4()),
        timestamp=time.time(),
        count=count,
        density=density,
        mean_speed=speed,
        speed_samples=samples,
        opposing_flow=opposing,
        density_trend=trend,
    )


def test_empty_zone_has_no_speed_drop_and_scores_green():
    eng = DCRSEngine()
    risk, feats, _ = eng.evaluate(_m(0, 0.0, speed=0.0, samples=0))
    assert feats["speed_drop"] == 0.0
    assert feats["opposing_flow"] == 0.0
    assert risk.band.value == "green"
    assert risk.dcrs < 15


def test_unmeasured_speed_is_not_treated_as_stopped():
    eng = DCRSEngine()
    _, feats, _ = eng.evaluate(_m(30, 3.0, speed=None, samples=0))
    assert feats["speed_drop"] == 0.0


def test_slow_people_in_sparse_zone_do_not_raise_risk():
    eng = DCRSEngine()
    sparse, f_sparse, _ = eng.evaluate(_m(3, 0.4, speed=0.1, samples=20, opposing=0.9))
    assert f_sparse["speed_drop"] == 0.0 and f_sparse["opposing_flow"] == 0.0
    assert sparse.band.value == "green"


def test_dense_slow_zone_scores_higher_than_sparse_zone():
    eng = DCRSEngine()
    sparse, _, _ = eng.evaluate(_m(6, 0.6, speed=1.1, samples=20))
    dense, _, _ = eng.evaluate(_m(36, 3.6, speed=0.3, samples=20, opposing=0.6))
    assert dense.dcrs > sparse.dcrs + 30
    assert dense.band.value in ("orange", "red")


def test_no_priors_are_invented():
    m = _m(10, 1.0, speed=1.0, samples=5)
    assert m.time_prior == 0.0
    assert m.historical_hotspot == 0.0
    assert m.forecast_surge == 0.0


def test_sparse_zone_next_to_dense_zone_is_not_forecast_to_surge():
    # Old forecaster averaged neighbour densities, so a 0.6 p/m^2 zone next to a 3.6 p/m^2
    # zone was "forecast" to surge by ~1.45 p/m^2 and scored High.
    a, c = "A", "C"
    fc = ZoneGraphForecaster({a: [c], c: [a]})
    ma = _m(6, 0.6, speed=1.1, samples=20)
    mc = _m(36, 3.6, speed=0.4, samples=20)
    out = fc.forecast({a: state_from_metrics(a, ma), c: state_from_metrics(c, mc)}, [10])
    surge_a = fc.surge_feature(0.6, out[a][10])
    assert surge_a < 0.2
    ma.forecast_surge = surge_a
    risk, _, _ = DCRSEngine().evaluate(ma)
    assert risk.band.value == "green"


def test_measured_rising_trend_produces_surge():
    fc = ZoneGraphForecaster({})
    m = _m(20, 2.0, speed=0.8, samples=10, trend=0.1)  # +0.1 p/m^2 per minute
    out = fc.forecast({"Z": state_from_metrics("Z", m)}, [10])
    # damped trend: 0.1 * sum(0.8^k, k=1..10) = 0.357 p/m^2
    assert abs(fc.surge_feature(2.0, out["Z"][10]) - 0.357) < 0.01


def test_rise_that_stays_sparse_is_not_a_surge():
    fc = ZoneGraphForecaster({})
    assert fc.surge_feature(0.1, 0.45) == 0.0


def test_density_trend_needs_enough_evidence():
    assert density_trend_per_min([1, 2], [0, 1], 10) == 0.0
    assert density_trend_per_min([1, 2, 3, 4], [0, 1, 2, 3], 10) == 0.0  # < 5 s of video
    # 1 person per second over 10 m^2 = 6 p/m^2 per minute, measured over a full minute
    t = list(range(0, 61, 5))
    assert abs(density_trend_per_min(t, t, 10) - 6.0) < 1e-6
    # the same slope seen for only 15 s is trusted a quarter as much
    assert abs(density_trend_per_min([0, 5, 10, 15], [0, 5, 10, 15], 10) - 1.5) < 1e-6


def test_noisy_counts_on_a_short_clip_are_not_a_trend():
    # people walking in and out of a small zone on a 20 s street clip (vtest.avi):
    # the counts wobble, they are not a build-up
    counts = [2, 5, 3, 6, 2, 4, 6, 3, 5, 6]
    times = [i * 2.0 for i in range(10)]
    assert density_trend_per_min(counts, times, 14.4) == 0.0


def test_rise_to_a_still_sparse_level_adds_little_surge():
    fc = ZoneGraphForecaster({})
    # 0.4 -> 1.2 p/m^2 is still free walking; 2.0 -> 3.5 is a real surge
    assert fc.surge_feature(0.4, 1.2) < 0.4
    assert fc.surge_feature(2.0, 3.5) == 1.5


def test_different_inputs_give_different_scores():
    eng = DCRSEngine()
    scores = {
        eng.evaluate(_m(n, n / 10, speed=1.0, samples=10))[0].dcrs for n in (5, 12, 20, 28)
    }
    assert len(scores) == 4


def test_motion_signals_use_person_height_and_running_pace():
    from app.ai.perception.analytics import TrackSample, compute_zone_analytics

    # one person, 170 px tall (=100 px/m), walking 130 px in 1 s = 1.3 m/s
    seq = [TrackSample(1, "A", 100 + 130 * i, 300, float(i), 0.9, height_px=170) for i in range(4)]
    out = compute_zone_analytics(seq, zone_areas={"A": 50.0}, latest_counts={"A": 1})["A"]
    assert abs(out["mean_speed"] - 1.3) < 0.05
    assert out["abnormal_motion"] == 0.0  # walking, not running
    assert out["group_cohesion"] == 0.0   # walking alone
    assert out["opposing_flow"] == 0.0


def _walk(tid, x0, y0, vx_px, n=4, h=170):
    from app.ai.perception.analytics import TrackSample
    return [TrackSample(tid, "A", x0 + vx_px * i, y0, float(i), 0.9, height_px=h) for i in range(n)]


def test_pair_walking_together_is_cohesive_not_counterflow():
    from app.ai.perception.analytics import compute_zone_analytics
    seq = _walk(1, 100, 300, 120) + _walk(2, 100, 380, 120)  # 0.8 m apart, same pace
    out = compute_zone_analytics(seq, zone_areas={"A": 50.0}, latest_counts={"A": 2})["A"]
    assert out["group_cohesion"] == 1.0
    assert out["opposing_flow"] == 0.0


def test_people_passing_head_on_is_counterflow():
    from app.ai.perception.analytics import compute_zone_analytics
    seq = _walk(1, 100, 300, 120) + _walk(2, 700, 400, -120)  # opposite ways, ~1-2 m apart
    out = compute_zone_analytics(seq, zone_areas={"A": 50.0}, latest_counts={"A": 2})["A"]
    # they are within 3 m of each other for 2 of the 3 motion samples
    assert abs(out["opposing_flow"] - 2 / 3) < 0.01
    assert out["group_cohesion"] == 0.0


def test_far_apart_different_directions_is_not_counterflow():
    from app.ai.perception.analytics import compute_zone_analytics
    seq = _walk(1, 100, 100, 120) + _walk(2, 2000, 1500, -120)  # >10 m apart
    out = compute_zone_analytics(seq, zone_areas={"A": 50.0}, latest_counts={"A": 2})["A"]
    assert out["opposing_flow"] == 0.0


def test_minutes_to_critical_and_urgency():
    from app.ai.decision.venue_profile import minutes_to_critical, urgency

    assert minutes_to_critical(5.2, {1: 5.3}) == 0
    assert minutes_to_critical(4.0, {1: 4.3, 2: 4.7, 3: 5.1, 4: 5.5}) == 3
    assert minutes_to_critical(2.0, {1: 2.0, 10: 2.1}) is None
    assert urgency(85, None) == ("immediate", 0)
    assert urgency(50, 3) == ("immediate", 1)
    assert urgency(50, 8)[0] == "act_soon"
    assert urgency(30, None)[0] == "prepare"


def test_early_warning_alert_before_zone_is_high():
    """A zone at Elevated risk but forecast to reach crush density soon still raises an alert."""
    from app.application.use_cases.evaluate_risk import EvaluateVenueRiskUseCase
    from app.infrastructure.persistence.seed import DEMO_CAMERAS, DEMO_ZONES, VENUE_ID
    from app.infrastructure.persistence.twin_store import twin_store

    twin_store.load_venue({"id": str(VENUE_ID), "name": "t", "cameras": DEMO_CAMERAS,
                           "zones": [{k: (str(v) if k == "id" else v) for k, v in z.items()} for z in DEMO_ZONES]})
    zid = twin_store.venue["zones"][0]["id"]
    # 3.0 p/m², calm, but filling at 1 p/m² per minute (gate just opened)
    twin_store.set_zone_metrics(zid, build_zone_metrics(zid, timestamp=time.time(), count=60, density=3.0,
                                                        mean_speed=1.1, speed_samples=10, density_trend=1.0))
    res = EvaluateVenueRiskUseCase().execute(clear_alerts=True)
    card = next(z for z in res["zones"] if z["zone"]["id"] == zid)
    assert card["timing"]["minutes_to_critical"] is not None and card["timing"]["minutes_to_critical"] <= 5
    alert = next(a for a in res["alerts"] if a["zone_id"] == zid)
    assert alert["urgency"] == "immediate"
    assert alert["actions"][0]["action_type"] == "hold_ingress"
    assert alert["actions"][0]["payload"]["steps"]
    twin_store.reset_all_to_no_data()
