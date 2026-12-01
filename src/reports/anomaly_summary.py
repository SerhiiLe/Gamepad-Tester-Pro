"""
Shared Helpers for Stick Anomaly Descriptions, Zero-Drift Zone Summaries,
and Snapback Tolerance Grading across Text and PDF Reports.
"""

import math
from typing import Dict, Any, List


def format_zero_zone(stick: Dict[str, Any], is_en: bool) -> str:
    """Formats stable resting zero-drift zone coordinates and spread radius."""
    if not stick.get("center_tested", False):
        return "not measured" if is_en else "не замерялась"

    drift = stick.get("center_drift_pct", 0.0)
    mx = stick.get("center_mean_x_pct", 0.0)
    my = stick.get("center_mean_y_pct", 0.0)
    rad = stick.get("center_zone_radius_pct", 0.0)
    min_x = stick.get("center_min_x_pct", mx)
    max_x = stick.get("center_max_x_pct", mx)
    min_y = stick.get("center_min_y_pct", my)
    max_y = stick.get("center_max_y_pct", my)

    if stick.get("anomaly_exact_zero", False):
        return (
            f"{drift:.1f}% (exact 0.0 — software deadzone)"
            if is_en
            else f"{drift:.1f}% (точный 0.0 — программная мёртвая зона)"
        )

    dir_x = ("R" if mx >= 0 else "L") if is_en else ("право" if mx >= 0 else "лево")
    dir_y = ("U" if my >= 0 else "D") if is_en else ("верх" if my >= 0 else "низ")

    if abs(mx) < 0.05 and abs(my) < 0.05 and rad < 0.05:
        return f"{drift:.1f}%"

    if is_en:
        return (
            f"{drift:.1f}% (zone center X:{mx:+.1f}% [{dir_x}], Y:{my:+.1f}% [{dir_y}], "
            f"spread ±{rad:.1f}%, range X:[{min_x:+.1f}..{max_x:+.1f}]% Y:[{min_y:+.1f}..{max_y:+.1f}]%)"
        )
    return (
        f"{drift:.1f}% (зона X:{mx:+.1f}% [{dir_x}], Y:{my:+.1f}% [{dir_y}], "
        f"разброс ±{rad:.1f}%, диапазон X:[{min_x:+.1f}..{max_x:+.1f}]% Y:[{min_y:+.1f}..{max_y:+.1f}]%)"
    )


def describe_stick_anomalies(stick: Dict[str, Any], label: str, is_en: bool) -> List[str]:
    """Builds concise anomaly descriptions for a single stick."""
    out: List[str] = []

    if stick.get("anomaly_exact_zero", False):
        out.append(
            f"{label}: Exact zero (0.0%) — firmware rounding / software deadzone detected"
            if is_en
            else f"{label}: Точный ноль (0.0%) — выявлено программное округление / мёртвая зона (deadzone)"
        )

    if stick.get("anomaly_exact_circle", False):
        circ = stick.get("circularity_error_pct", 0.0)
        out.append(
            f"{label}: Exact circle ({circ:.2f}% error) — software bezel clamping detected"
            if is_en
            else f"{label}: Точный круг (ошибка {circ:.2f}%) — программная имитация безеля"
        )

    max_reach = stick.get("max_reach", 0.0)
    gate_l = str(stick.get("gate_shape", "")).lower()
    is_sq = bool(
        stick.get("anomaly_square_gate", False)
        or max_reach >= 1.25
        or "квадрат" in gate_l
        or "square" in gate_l
    )
    if is_sq:
        reach_disp = max_reach if max_reach >= 1.20 else math.sqrt(2.0)
        out.append(
            f"{label}: Diagonal reach ~1.4 ({reach_disp:.2f} ≈ √2) — no physical circular bezel (square gate)"
            if is_en
            else f"{label}: Отклонение близко к 1.4 ({reach_disp:.2f} ≈ √2) — нет круглого ограничителя (квадратное окно)"
        )

    if stick.get("center_tested", False) and not stick.get("anomaly_exact_zero", False):
        drift = stick.get("center_drift_pct", 0.0)
        mx = stick.get("center_mean_x_pct", 0.0)
        my = stick.get("center_mean_y_pct", 0.0)
        rad = stick.get("center_zone_radius_pct", 0.0)
        if drift > 5.0 or (abs(mx) >= 1.5 or abs(my) >= 1.5):
            tag = (
                f"drift {drift:.1f}%"
                if is_en
                else f"уход нуля {drift:.1f}%"
            )
            out.append(
                f"{label}: Stable zero zone ({tag}, center X:{mx:+.1f}% Y:{my:+.1f}%, radius ±{rad:.1f}%)"
                if is_en
                else f"{label}: Устойчивая зона ухода нуля ({tag}, центр X:{mx:+.1f}% Y:{my:+.1f}%, радиус ±{rad:.1f}%)"
            )

    return out


def stick_status_tier(stick: Dict[str, Any]) -> str:
    """
    Returns normalized 3-level tier: 'PASS', 'ACCEPTABLE', or 'DEFECT'.
    Snapback <= 6% -> PASS, <= 18% -> ACCEPTABLE, > 18% -> DEFECT.
    Square bezel-less gate (~1.4) is treated as geometric characteristic, not defect.
    """
    st = str(stick.get("status", "PASS")).upper()
    max_snap = max(
        stick.get("max_snapback_overshoot_pct", 0.0),
        stick.get("max_snapback_x_pct", 0.0),
        stick.get("max_snapback_y_pct", 0.0),
    )
    is_sq = bool(
        stick.get("anomaly_square_gate", False)
        or stick.get("max_reach", 0.0) >= 1.25
        or "квадрат" in str(stick.get("gate_shape", "")).lower()
        or "square" in str(stick.get("gate_shape", "")).lower()
    )
    bad_circ = stick.get("circularity_error_pct", 0.0) > 12.0 and not is_sq
    bad_drift = stick.get("center_drift_pct", 0.0) > 5.0
    bad_noise = stick.get("peak_jitter_pct", 0.0) > 2.0

    if st.startswith("FAIL") or max_snap > 18.0 or bad_circ or bad_drift or bad_noise:
        return "DEFECT"
    if st in ("ACCEPTABLE", "WARNING") or max_snap > 6.0 or stick.get("circularity_error_pct", 0.0) > 8.0 and not is_sq:
        return "ACCEPTABLE"
    return "PASS"
