"""Project schema and referential-integrity validation."""

import json
import math
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = json.loads((Path(__file__).resolve().parent / "contracts" / "project.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)


def validate(project: dict) -> list[str]:
    """Return all schema and reference errors; an empty list means valid."""
    errors = [f"{'/'.join(map(str, e.absolute_path)) or '$'}: {e.message}"
              for e in VALIDATOR.iter_errors(project)]
    if errors:
        return sorted(errors)
    collections = ("nodes", "elements", "supports", "materials", "sections",
                   "load_cases", "member_loads", "nodal_loads", "combinations")
    ids = {}
    for collection in collections:
        values = [item["id"] for item in project[collection]]
        ids[collection] = set(values)
        if len(values) != len(ids[collection]):
            errors.append(f"{collection}: duplicate IDs")
    for collection, fields in {
        "elements": {"node_i": "nodes", "node_j": "nodes", "section_id": "sections"},
        "supports": {"node_id": "nodes"},
        "sections": {"material_id": "materials"},
        "member_loads": {"case_id": "load_cases", "element_id": "elements"},
        "nodal_loads": {"case_id": "load_cases", "node_id": "nodes"},
    }.items():
        for item in project[collection]:
            for field, target in fields.items():
                if collection == "elements" and field == "section_id" and item[field] is None:
                    continue
                if item[field] not in ids[target]:
                    errors.append(f"{collection}/{item['id']}/{field}: unknown {target} ID {item[field]}")
    node_coords = {item["id"]: (item["x"], item["y"]) for item in project["nodes"]}
    if len(set(node_coords.values())) != len(node_coords):
        errors.append("nodes: duplicate coordinates")
    for element in project["elements"]:
        a, b = element["node_i"], element["node_j"]
        if a in node_coords and b in node_coords and node_coords[a] == node_coords[b]:
            errors.append(f"elements/{element['id']}: zero-length element")
    support_nodes = [item["node_id"] for item in project["supports"]]
    if len(set(support_nodes)) != len(support_nodes):
        errors.append("supports: duplicate node")
    for combination in project["combinations"]:
        case_ids = [factor["case_id"] for factor in combination["factors"]]
        if len(set(case_ids)) != len(case_ids):
            errors.append(f"combinations/{combination['id']}: duplicate case")
        for case_id in case_ids:
            if case_id not in ids["load_cases"]:
                errors.append(f"combinations/{combination['id']}: unknown load_cases ID {case_id}")

    def check_finite(value, path):
        if isinstance(value, float) and not math.isfinite(value):
            errors.append(f"{path}: non-finite number")
        elif isinstance(value, dict):
            for key, child in value.items():
                check_finite(child, f"{path}/{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                check_finite(child, f"{path}/{index}")

    check_finite(project, "$")
    return sorted(errors)
