"""Canonical project identity for matching fixture inputs and results."""

import hashlib
import json
import math


def project_hash(project: dict) -> str:
    def normalize(value):
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("Non-finite numbers are not valid project data")
            return int(value) if value.is_integer() else value
        if isinstance(value, dict):
            return {key: normalize(child) for key, child in value.items()}
        if isinstance(value, list):
            return [normalize(child) for child in value]
        return value

    encoded = json.dumps(normalize(project), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
