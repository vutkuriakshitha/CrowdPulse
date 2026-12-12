"""Action 'confidence' is graded trigger strength, not a constant 100%."""

from app.ai.decision.ml_recommender import get_action_recommender, playbook_strengths
from app.domain.entities.crowd import ActionType


def test_just_past_threshold_is_about_half():
    fired = playbook_strengths({"dcrs": 55.5})
    s, text = fired[ActionType.OPEN_EXIT]
    assert 0.5 <= s < 0.6
    assert "Risk score" in text


def test_strength_grows_with_margin_and_never_hits_one():
    lo = playbook_strengths({"dcrs": 58})[ActionType.OPEN_EXIT][0]
    hi = playbook_strengths({"dcrs": 75})[ActionType.OPEN_EXIT][0]
    top = playbook_strengths({"dcrs": 99})[ActionType.OPEN_EXIT][0]
    assert lo < hi <= top < 1.0


def test_low_risk_zone_gets_no_actions():
    assert playbook_strengths({"dcrs": 20, "density_norm": 0.15}) == {}


def test_recommendations_differ_between_zones():
    rec = get_action_recommender()
    a = rec.recommend(dcrs=62, band="orange", features={"density_norm": 0.6})
    b = rec.recommend(dcrs=88, band="red", features={"density_norm": 0.95, "exit_pressure": 1.0})
    assert {r.score for r in a} != {r.score for r in b}
    assert all(r.trigger for r in a + b)
    assert all(r.score < 1.0 for r in a + b)
