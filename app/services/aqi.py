"""Convert particulate concentrations (ug/m3) to the US EPA air quality index."""

from __future__ import annotations

# (concentration low, concentration high, index low, index high)
PM25_TABLE = (
    (0.0, 12.0, 0, 50),
    (12.1, 35.4, 51, 100),
    (35.5, 55.4, 101, 150),
    (55.5, 150.4, 151, 200),
    (150.5, 250.4, 201, 300),
    (250.5, 500.4, 301, 500),
)

PM10_TABLE = (
    (0, 54, 0, 50),
    (55, 154, 51, 100),
    (155, 254, 101, 150),
    (255, 354, 151, 200),
    (355, 424, 201, 300),
    (425, 604, 301, 500),
)

PM_VALUE_TYPES = frozenset({"P0", "P1", "P2"})


def concentration_to_aqi(value_type: str, concentration: float | None) -> float | None:
    """Linear interpolation inside the EPA breakpoint band.

    PM2.5 (P2) and PM1 (P1) use the fine particle table, PM10 (P0) the coarse table.
    Values above the last band are capped at 500.
    """
    if concentration is None:
        return None
    table = PM10_TABLE if value_type == "P0" else PM25_TABLE
    value = max(float(concentration), 0.0)
    for low, high, index_low, index_high in table:
        if value <= high:
            value = max(value, low)
            position = (value - low) / (high - low)
            return index_low + position * (index_high - index_low)
    return 500.0
