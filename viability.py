"""Planting-viability scoring: turn current weather + plant data into a score.

This module computes the `planting_viability` data point. It is a *transparent
heuristic* — a decision aid, not a guarantee — that answers a practical
question: "is it a reasonable time to plant THIS plant in THIS garden right
now?"

Inputs
------
* The plant's curated data points (`temperature_min_f`, `frost_free_days_min`)
  and its durations (Annual/Biennial/Perennial).
* A current weather snapshot (see `weather_client.WeatherClient`).
* The garden's locale (for latitude/hemisphere and average first-frost date).

Model
-----
The score is 0-100 and built from three factors:

1. **Season window** (the dominant signal). Spring (Apr-Jun) and fall (Sep-Oct)
   are ideal, midsummer (Jul-Aug) is warm/stressful but workable, shoulder
   months (Mar, Nov) are risky, and deep winter (Dec-Feb) is treated as "not
   plantable" (frozen ground) and short-circuits to a score of 0.

2. **Frost/hardiness safety** (deducts up to 40 pts). Compares the coldest
   temperature in the near-term forecast against the plant's cold tolerance.
   Frost-tender plants (survival minimum above 20°F) are also flagged when the
   forecast approaches freezing (32°F), because frost damages tender growth even
   if it wouldn't technically kill the plant.

3. **Season remaining** (deducts up to 30 pts). For Annual/Biennial plants that
   must complete their life cycle in one season, compares the days until the
   average first frost against the plant's `frost_free_days_min` requirement.
   Perennials overwinter, so this factor is skipped for them.

Missing data is treated as "unknown", not zero: a missing data point means that
factor is simply not assessed (no deduction), and the reasons list says so. The
caller should always report the score together with its reasons and note the
heuristic/limitations caveat.
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, Dict, List, Optional

# Degrees (°F) of safety margin: a plant is only "fully safe" when the forecast
# low stays at least this far above the temperature it can withstand.
SAFETY_MARGIN_F = 5.0

# Frost at/below this damages tender, actively-growing tissue.
FROST_POINT_F = 32.0

# Plants whose survival minimum is this cold (or colder) are treated as
# frost-hardy: a 32°F frost doesn't hurt them, only deeper cold does.
HARDY_THRESHOLD_F = 20.0


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _season_factor(month: int, hemisphere: str) -> float:
    """0-1 relative goodness of a calendar month for planting."""
    if hemisphere == "south":
        month = ((month + 5) % 12) + 1  # shift seasons by 6 months
    if month in (4, 5, 6, 9, 10):
        return 1.0  # spring / fall — ideal
    if month in (7, 8):
        return 0.7  # midsummer — warm, transplant stress
    if month in (3, 11):
        return 0.5  # shoulder — frost still possible
    return 0.0  # deep winter (Dec, Jan, Feb) — frozen ground


def _season_reason(month: int, factor: float) -> str:
    if factor >= 1.0:
        return f"Month {month} is a good planting window (spring/fall)."
    if factor >= 0.7:
        return f"Month {month} is midsummer — plantable but transplants face heat stress."
    if factor >= 0.5:
        return f"Month {month} is a shoulder season — frost is still possible."
    return f"Month {month} is deep winter — not a planting season."


def _frost_threshold(plant_min: float) -> float:
    """The forecast-low temperature at/below which the plant is at risk."""
    if plant_min <= HARDY_THRESHOLD_F:
        # Frost-hardy: only deeper cold than its survival limit matters.
        return plant_min + SAFETY_MARGIN_F
    # Frost-tender: freezing temperatures damage it even above its survival min.
    return max(plant_min + SAFETY_MARGIN_F, FROST_POINT_F)


def _days_until_first_frost(locale: Dict[str, Any], today: _dt.date) -> Optional[int]:
    """Days until the locale's average first-frost date (negative = already past)."""
    raw = locale.get("average_first_frost_date")
    if not raw:
        return None
    try:
        month, day = (int(part) for part in str(raw).split("-")[:2])
        target = today.replace(month=month, day=day)
    except (TypeError, ValueError):
        return None
    return (target - today).days


def _label(score: Optional[int]) -> str:
    if score is None:
        return "Unknown"
    if score >= 80:
        return "Excellent"
    if score >= 60:
        return "Good"
    if score >= 40:
        return "Fair"
    if score >= 20:
        return "Poor"
    return "Not recommended"


def compute_planting_viability(
    data_points: Dict[str, Any],
    durations: Optional[List[str]],
    weather: Optional[Dict[str, Any]],
    locale: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Compute the `planting_viability` data point, or None if weather is absent."""
    if not weather:
        return None

    locale = locale or {}
    today = _dt.date.today()
    month = today.month
    hemisphere = "south" if (locale.get("latitude") or 0) < 0 else "north"

    plant_min = _to_float(data_points.get("temperature_min_f"))
    ffd = _to_float(data_points.get("frost_free_days_min"))
    durations = [str(d).lower() for d in (durations or [])]
    is_annual_like = any(d in durations for d in ("annual", "biennial"))

    forecast_low = weather.get("forecast_low_f")
    days_to_first_frost = _days_until_first_frost(locale, today)

    current = weather.get("current") or {}

    reasons: List[str] = []

    # ---- 1) Season window (dominant; deep winter = not plantable) ----
    season = _season_factor(month, hemisphere)
    reasons.append(_season_reason(month, season))
    if season <= 0.0:
        return {
            "score": 0,
            "label": _label(0),
            "computed_at": today.isoformat(),
            "reasons": reasons,
            "weather": {
                "current_temp_f": current.get("temperature_f"),
                "forecast_low_f": forecast_low,
                "forecast_high_f": weather.get("forecast_high_f"),
            },
            "note": (
                "Heuristic estimate from current weather, not a guarantee. "
                "Microclimates, wind, and snow cover all matter."
            ),
        }

    # Base score scales with the season window: spring/fall = 100, midsummer
    # ~70, shoulder ~50. Frost risk and time-to-maturity then deduct from this.
    score = 100.0 * season

    # ---- 2) Frost / hardiness safety (deduct up to 40) ----
    if plant_min is None:
        reasons.append(
            "This plant's minimum temperature is not recorded, so frost safety "
            "was not assessed."
        )
    elif forecast_low is None:
        reasons.append("Forecast low is unavailable, so frost safety was not assessed.")
    else:
        threshold = _frost_threshold(plant_min)
        # 1.0 = forecast stays safely above threshold; 0.0 = at/below it.
        safety = _clamp((forecast_low - threshold) / SAFETY_MARGIN_F + 1.0, 0.0, 1.0)
        score -= 40.0 * (1.0 - safety)
        if safety >= 1.0:
            reasons.append(
                f"Forecast low ({forecast_low:.0f}°F) stays safely above this "
                f"plant's cold limit ({plant_min:.0f}°F)."
            )
        elif safety > 0.0:
            reasons.append(
                f"Forecast low ({forecast_low:.0f}°F) is near this plant's cold "
                f"limit ({plant_min:.0f}°F) — frost risk is marginal."
            )
        else:
            reasons.append(
                f"Forecast low ({forecast_low:.0f}°F) is at/below this plant's cold "
                f"limit ({plant_min:.0f}°F) — frost would damage it."
            )

    # ---- 3) Season remaining (deduct up to 30, annuals/biennials only) ----
    if not is_annual_like:
        reasons.append(
            "Perennial: it overwinters, so it does not need to mature before first frost."
        )
    elif ffd is None:
        reasons.append(
            "Frost-free-day requirement is not recorded, so time-to-maturity was not assessed."
        )
    elif days_to_first_frost is None:
        reasons.append(
            "Average first-frost date is not configured, so time-to-maturity was not assessed."
        )
    else:
        # 1.0 = enough time; 0.0 = no time left.
        maturity = _clamp(days_to_first_frost / ffd, 0.0, 1.0)
        score -= 30.0 * (1.0 - maturity)
        if maturity >= 1.0:
            reasons.append(
                f"About {days_to_first_frost} days until the average first frost vs "
                f"{ffd:.0f} needed — enough time to mature."
            )
        elif maturity > 0.0:
            reasons.append(
                f"Only about {days_to_first_frost} days until the average first frost vs "
                f"{ffd:.0f} needed — it may not mature in time."
            )
        else:
            reasons.append(
                f"The average first frost has already passed ({days_to_first_frost} days) — "
                f"too late to mature this year."
            )

    score = int(round(_clamp(score, 0.0, 100.0)))
    return {
        "score": score,
        "label": _label(score),
        "computed_at": today.isoformat(),
        "reasons": reasons,
        "weather": {
            "current_temp_f": current.get("temperature_f"),
            "forecast_low_f": forecast_low,
            "forecast_high_f": weather.get("forecast_high_f"),
            "forecast_precipitation_in": weather.get("forecast_precipitation_in"),
            "days_to_average_first_frost": days_to_first_frost,
        },
        "note": (
            "Heuristic estimate from current weather and this plant's USDA data. "
            "Not a guarantee — microclimates, wind, and snow cover all matter."
        ),
    }
