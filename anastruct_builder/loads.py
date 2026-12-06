"""Phase 5 load cases, load entry and combination helpers."""

from __future__ import annotations

import math
import re
from copy import deepcopy
from typing import Any, Iterable

from .commands import CommandError, ProjectHistory
from .validation import validate


class ElementListError(ValueError):
    """An element-list expression could not be parsed."""


def parse_element_list(text: str) -> list[int]:
    """Expand an element list such as ``2 3 4`` or ``2-7, 9``."""
    if not isinstance(text, str):
        raise ElementListError("Element list must be text")
    text = text.strip()
    if not text:
        raise ElementListError("Element list is empty")
    if ",," in text or re.search(r",\s*,", text):
        raise ElementListError("Empty element-list entry")

    # Commas and whitespace separate entries; ranges use a single hyphen.
    entries = re.findall(r"[^\s,]+", text)
    if "".join(entries) != re.sub(r"[,\s]", "", text):
        raise ElementListError("Invalid element list")

    result: list[int] = []
    seen: set[int] = set()
    for entry in entries:
        if re.fullmatch(r"\d+", entry):
            value = int(entry)
            if value < 1:
                raise ElementListError("Element IDs must be positive")
            values = [value]
        elif re.fullmatch(r"\d+-\d+", entry):
            start_text, end_text = entry.split("-", 1)
            start, end = int(start_text), int(end_text)
            if start < 1 or end < 1:
                raise ElementListError("Element IDs must be positive")
            if end < start:
                raise ElementListError("Element range must ascend")
            values = list(range(start, end + 1))
        else:
            raise ElementListError(f"Invalid element-list entry: {entry}")
        for value in values:
            if value not in seen:
                seen.add(value)
                result.append(value)
    if not result:
        raise ElementListError("Element list is empty")
    return result


parse_element_ids = parse_element_list
expand_element_list = parse_element_list
parse_element_selection = parse_element_list
ParseElementListError = ElementListError


def validate_load_references(project: dict[str, Any]) -> list[str]:
    """Return row-addressed load and combination reference errors."""
    base_errors = validate(project)
    return [
        error for error in base_errors
        if error.startswith(("member_loads/", "nodal_loads/", "combinations/"))
    ]


def load_row_errors(project: dict[str, Any], collection: str, item_id: int) -> list[str]:
    prefix = f"{collection}/{item_id}/"
    return [
        error for error in validate_load_references(project)
        if error.startswith(prefix)
        or (error.startswith(collection + ":") and "duplicate" in error)
    ]


validate_load_row_errors = load_row_errors


def get_loads_for_case(project: dict[str, Any], case_id: int) -> dict[str, list[dict[str, Any]]]:
    """Return nodal and member loads belonging to one load case."""
    return {
        "member_loads": [
            deepcopy(load) for load in project["member_loads"]
            if load["case_id"] == case_id
        ],
        "nodal_loads": [
            deepcopy(load) for load in project["nodal_loads"]
            if load["case_id"] == case_id
        ],
    }


def combined_loads(project: dict[str, Any], factors: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Resolve factored loads into resultant global components for display."""
    scales = {factor["case_id"]: factor["factor"] for factor in factors}
    nodes = {node["id"]: node for node in project["nodes"]}
    elements = {element["id"]: element for element in project["elements"]}
    nodal = {}
    for load in project["nodal_loads"]:
        scale = scales.get(load["case_id"], 0)
        if not scale:
            continue
        total = nodal.setdefault(load["node_id"], [0.0, 0.0, 0.0])
        for index, field in enumerate(("fx", "fy", "mz")):
            total[index] += scale * load[field]
    member = {}
    for load in project["member_loads"]:
        scale = scales.get(load["case_id"], 0)
        if not scale:
            continue
        element = elements[load["element_id"]]
        a, b = nodes[element["node_i"]], nodes[element["node_j"]]
        if b["x"] < a["x"]:
            a, b = b, a
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        length = math.hypot(dx, dy)
        if not length:
            raise ValueError(f"Element {element['id']} has zero length")
        ux, uy = {
            "global_x": (1.0, 0.0),
            "global_y": (0.0, 1.0),
            "local_y": (-dy / length, dx / length),
        }[load["direction"]]
        total = member.setdefault(element["id"], [0.0, 0.0])
        total[0] += scale * load["value"] * ux
        total[1] += scale * load["value"] * uy
    return {
        "nodal_loads": [
            {"node_id": node_id, "fx": values[0], "fy": values[1], "mz": values[2]}
            for node_id, values in nodal.items() if any(values)],
        "member_loads": [
            {"element_id": element_id, "qx": values[0], "qy": values[1]}
            for element_id, values in member.items() if any(values)],
    }


class LoadManager:
    """Apply Phase 5 edits through C4 project history."""

    def __init__(self, history: ProjectHistory | dict[str, Any]):
        self.history = history if isinstance(history, ProjectHistory) else ProjectHistory(history)

    @property
    def project(self) -> dict[str, Any]:
        return self.history.project

    def _next_id(self, collection: str) -> int:
        if collection == "load_cases":
            other = "combinations"
            candidate = max((item["id"] for item in self.project[collection]), default=0) + 1
        elif collection == "combinations":
            other = "load_cases"
            candidate = max(100, max(
                (item["id"] for item in self.project[collection]), default=100
            )) + 1
        else:
            return max((item["id"] for item in self.project[collection]), default=0) + 1
        used = ({item["id"] for item in self.project[collection]}
                | {item["id"] for item in self.project[other]})
        while candidate in used:
            candidate += 1
        return candidate

    def add_load_case(self, name: str) -> dict[str, Any]:
        item = {"id": self._next_id("load_cases"), "name": name}
        self.history.execute({"type": "add", "collection": "load_cases", "item": item})
        return deepcopy(item)

    def add_member_load(
        self,
        case_id: int,
        element_id: int,
        direction: str,
        value: float,
    ) -> dict[str, Any]:
        item = {
            "id": self._next_id("member_loads"),
            "case_id": case_id,
            "element_id": element_id,
            "direction": direction,
            "value": value,
        }
        self.history.execute({"type": "add", "collection": "member_loads", "item": item})
        return deepcopy(item)

    def add_nodal_load(
        self,
        case_id: int,
        node_id: int,
        fx: float = 0,
        fy: float = 0,
        mz: float = 0,
    ) -> dict[str, Any]:
        item = {
            "id": self._next_id("nodal_loads"),
            "case_id": case_id,
            "node_id": node_id,
            "fx": fx,
            "fy": fy,
            "mz": mz,
        }
        self.history.execute({"type": "add", "collection": "nodal_loads", "item": item})
        return deepcopy(item)

    def add_member_loads_for_elements(
        self,
        element_text: str,
        case_id: int,
        direction: str,
        value: float,
    ) -> list[dict[str, Any]]:
        element_ids = parse_element_list(element_text)
        commands = []
        next_id = self._next_id("member_loads")
        for element_id in element_ids:
            commands.append({
                "type": "add",
                "collection": "member_loads",
                "item": {
                    "id": next_id,
                    "case_id": case_id,
                    "element_id": element_id,
                    "direction": direction,
                    "value": value,
                },
            })
            next_id += 1
        self.history.execute({"type": "batch", "commands": commands})
        return [
            deepcopy(command["item"])
            for command in commands
        ]

    def add_combination(
        self,
        name: str,
        factors: Iterable[dict[str, Any] | tuple[int, float]],
        run: bool = True,
    ) -> dict[str, Any]:
        factor_rows = []
        for factor in factors:
            if isinstance(factor, dict):
                factor_rows.append({"case_id": factor["case_id"], "factor": factor["factor"]})
            else:
                case_id, multiplier = factor
                factor_rows.append({"case_id": case_id, "factor": multiplier})
        item = {
            "id": self._next_id("combinations"),
            "name": name,
            "run": bool(run),
            "factors": factor_rows,
        }
        self.history.execute({"type": "add", "collection": "combinations", "item": item})
        return deepcopy(item)

    def set_combination_run(self, combination_id: int, run: bool) -> dict[str, Any]:
        item = next(
            (row for row in self.project["combinations"] if row["id"] == combination_id),
            None,
        )
        if item is None:
            raise CommandError(f"Unknown combinations ID: {combination_id}")
        replacement = deepcopy(item)
        replacement["run"] = bool(run)
        self.history.execute({
            "type": "replace",
            "collection": "combinations",
            "id": combination_id,
            "item": replacement,
        })
        return deepcopy(replacement)


LoadsManager = LoadManager
ElementLoadManager = LoadManager
