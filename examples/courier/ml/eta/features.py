"""Features for the delivery-time model."""

import math

import numpy as np

FEATURES = ("km", "stops", "hour_sin", "hour_cos", "weekday", "rain", "restaurant_prep_min")


def featurize(row: dict) -> np.ndarray:
    """One delivery as a feature vector; the hour is cyclic so 23:00 sits next to 00:00."""
    angle = 2 * math.pi * row["hour"] / 24
    return np.array([row["km"], row["stops"], math.sin(angle), math.cos(angle), row["weekday"],
                     float(row.get("rain", 0)), row.get("restaurant_prep_min", 12)], dtype=np.float32)
