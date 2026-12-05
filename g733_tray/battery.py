"""Battery level and remaining time of the G733 from its battery voltage.

The table is a discharge curve of the G733 battery in 25 mV steps: remaining energy in mWh at a
given resting voltage (headset not charging). The level is the share of the energy that is left.
headsetcontrol's own estimate reads about 8 points higher in the upper range.
"""

# (millivolts, remaining energy in mWh), descending voltage
_CURVE = (
    (4175, 5731), (4150, 5602), (4125, 5434), (4100, 5262), (4075, 5084), (4050, 4834),
    (4025, 4694), (4000, 4578), (3975, 4406), (3950, 4065), (3925, 3824), (3900, 3605),
    (3875, 3437), (3850, 3251), (3825, 2978), (3800, 2582), (3775, 2100), (3750, 1535),
    (3725, 1145), (3700, 903), (3675, 584), (3650, 324), (3625, 280), (3600, 244),
    (3575, 217), (3550, 184), (3525, 153), (3500, 124), (3475, 99), (3450, 75),
    (3425, 55), (3400, 37), (3375, 20), (3350, 5), (3341, 0),
)
FULL_MWH = _CURVE[0][1]

# Typical power draw in mW (nominal 3.78 V).
MCU_MW = 169.3
VOLUME_MW = 32.6       # assumed medium volume (0 % = 0, 50 % = 32.6, 100 % = 46.7)
LIGHT_ZONE_MW = 44.0   # per zone, colour cycle (the firmware default effect); 2 zones
LIGHT_ZONES = 2


def remaining_mwh(voltage_mv):
    """Remaining energy for a resting voltage, linear between the curve points."""
    if voltage_mv >= _CURVE[0][0]:
        return float(FULL_MWH)
    for (v_hi, e_hi), (v_lo, e_lo) in zip(_CURVE, _CURVE[1:]):
        if v_lo <= voltage_mv <= v_hi:
            return e_lo + (e_hi - e_lo) * (voltage_mv - v_lo) / (v_hi - v_lo)
    return 0.0


def level_from_voltage(voltage_mv):
    """Battery level 0-100, or None without a voltage."""
    if not voltage_mv:
        return None
    return round(100 * remaining_mwh(voltage_mv) / FULL_MWH)


def power_mw(light_on):
    return MCU_MW + VOLUME_MW + (LIGHT_ZONE_MW * LIGHT_ZONES if light_on else 0.0)


def minutes_left(voltage_mv, light_on):
    """Estimated runtime in minutes, or None without a voltage."""
    if not voltage_mv:
        return None
    return round(remaining_mwh(voltage_mv) / power_mw(light_on) * 60)
