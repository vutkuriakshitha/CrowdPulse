"""Venue profiles: what the operator should do, phrased for the kind of venue.

The default profile is a large religious gathering (temple darshan queues, mosque prayer
halls, Hajj / Kumbh-style festivals): dense, slow, mostly standing crowds that move in
waves (darshan opening, end of prayer, procession arrival), often in heat, with many
elderly people and several languages. Crush risk rises sharply above about
5 people/m² (Fruin level of service F; Still, *Introduction to Crowd Science*), so the
platform warns *before* a zone gets there and says how many minutes are left.

Set VENUE_PROFILE=stadium to get the generic stadium wording.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.entities.crowd import ActionType

# p/m² at which a standing, pushing crowd becomes a crush risk
CRITICAL_DENSITY = 5.0
# early-warning horizon: alert when a zone is forecast to reach critical within this many minutes
EARLY_WARNING_MIN = 10


@dataclass(frozen=True)
class ActionCopy:
    title: str  # may use {zone}
    steps: tuple[str, ...]


@dataclass(frozen=True)
class VenueProfile:
    key: str
    label: str
    actions: dict[ActionType, ActionCopy]
    announcements: dict[str, str] = field(default_factory=dict)  # language -> message


RELIGIOUS = VenueProfile(
    key="religious_gathering",
    label="Religious gathering (temple / mosque / festival)",
    actions={
        ActionType.HOLD_INGRESS: ActionCopy(
            "Pause entry into Zone {zone} (hold the darshan / prayer queue at the gate)",
            (
                "Close the entry barricade for Zone {zone}; keep exits open",
                "Hold arriving pilgrims in the waiting hall / outer queue, not on stairs or ramps",
                "Reopen in small batches only when Zone {zone} drops below Elevated",
            ),
        ),
        ActionType.ACTIVATE_PA: ActionCopy(
            "Announce: move slowly, do not push (all languages)",
            (
                "Play the calm-movement message in every language below, on repeat",
                "Ask priests / imams / organisers to repeat it from the stage or mic",
                "Do not announce 'danger' or 'stampede' - it causes surges",
            ),
        ),
        ActionType.DEPLOY_GUARDS: ActionCopy(
            "Send volunteers and police to the barricades in Zone {zone}",
            (
                "Place marshals at every barricade gap and queue bend in Zone {zone}",
                "Form a human chain to stop cross-movement and queue jumping",
                "Keep emergency lanes clear of vendors and footwear stands",
            ),
        ),
        ActionType.ROUTE_EVACUATION: ActionCopy(
            "Switch Zone {zone} to one-way flow; open the emergency route",
            (
                "Make entry and exit paths one-way, separated by barricades",
                "Open the reserved emergency route and keep it staffed",
                "Stop any procession or palanquin from entering Zone {zone}",
            ),
        ),
        ActionType.DEPLOY_MEDICAL: ActionCopy(
            "Stage medical team and drinking water at the edge of Zone {zone}",
            (
                "Position a first-aid team and stretcher at the nearest exit of Zone {zone}",
                "Set up water points (heat exhaustion is common in long queues)",
                "Watch for fainting, elderly and children separated from family",
            ),
        ),
        ActionType.CLOSE_EXIT: ActionCopy(
            "Restrict the secondary gate in Zone {zone} (weather)",
            ("Keep at least one exit fully open at all times",),
        ),
    },
    announcements={
        "English": "Please walk slowly. Do not push. Follow the volunteers. Everyone will get darshan / prayer time.",
        "Hindi": "कृपया धीरे चलें। धक्का न दें। स्वयंसेवकों के निर्देशों का पालन करें। सभी को दर्शन का समय मिलेगा।",
        "Telugu": "దయచేసి నెమ్మదిగా నడవండి. తోసుకోకండి. వాలంటీర్ల సూచనలు పాటించండి. అందరికీ దర్శనం లభిస్తుంది.",
        "Urdu": "براہ کرم آہستہ چلیں۔ دھکا نہ دیں۔ رضاکاروں کی ہدایات پر عمل کریں۔",
    },
)

STADIUM = VenueProfile(key="stadium", label="Stadium / event venue", actions={}, announcements={})

PROFILES = {p.key: p for p in (RELIGIOUS, STADIUM)}


def get_profile(key: str | None) -> VenueProfile:
    return PROFILES.get((key or "").strip().lower(), RELIGIOUS)


def minutes_to_critical(current_density: float, forecast_by_minute: dict[int, float]) -> int | None:
    """0 if already critical; first forecast minute at/above CRITICAL_DENSITY; None if not within horizon."""
    if current_density >= CRITICAL_DENSITY:
        return 0
    for minute in sorted(forecast_by_minute):
        if forecast_by_minute[minute] >= CRITICAL_DENSITY:
            return int(minute)
    return None


def urgency(dcrs: float, mins_to_critical: int | None) -> tuple[str, int]:
    """(urgency level, act within N minutes) for the alert as a whole."""
    if dcrs >= 80 or mins_to_critical == 0:
        return "immediate", 0
    if mins_to_critical is not None and mins_to_critical <= 5:
        return "immediate", max(1, mins_to_critical - 2)
    if dcrs >= 60 or (mins_to_critical is not None and mins_to_critical <= EARLY_WARNING_MIN):
        return "act_soon", 5
    return "prepare", 15


def headline(zone_code: str, density: float, dcrs: float, mins_to_critical: int | None, trend: float) -> str:
    if mins_to_critical == 0:
        when = "already at crush-risk density"
    elif mins_to_critical is not None:
        when = f"forecast to reach crush-risk density in about {mins_to_critical} min"
    elif trend > 0.02:
        when = "density rising"
    else:
        when = "density steady"
    return f"Zone {zone_code}: {density:.1f} people/m², risk {dcrs:.0f}, {when}."
