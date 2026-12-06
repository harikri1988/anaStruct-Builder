"""Transactional edit commands with snapshot-based undo and redo."""

from copy import deepcopy
from typing import Any

from .validation import SCHEMA, VALIDATOR, validate
from .units import convert_project_units

COLLECTIONS = frozenset({
    "nodes", "elements", "supports", "materials", "sections",
    "load_cases", "member_loads", "nodal_loads", "combinations",
})
ENTITY_TYPES = {
    "nodes": "node", "elements": "element", "supports": "support",
    "materials": "material", "sections": "section", "load_cases": "load_case",
    "member_loads": "member_load", "nodal_loads": "nodal_load",
    "combinations": "combination",
}


def _validate_item(collection: str, item: Any) -> None:
    schema = {"$defs": SCHEMA["$defs"], "$ref": f"#/$defs/{ENTITY_TYPES[collection]}"}
    errors = list(VALIDATOR.evolve(schema=schema).iter_errors(item))
    if errors:
        raise CommandError(f"Invalid {collection} item: {errors[0].message}")


class CommandError(ValueError):
    """An edit was invalid and has not been applied."""


class ProjectHistory:
    def __init__(self, project: dict[str, Any]):
        errors = validate(project)
        if errors:
            raise CommandError("; ".join(errors))
        self._project = deepcopy(project)
        self._undo: list[dict[str, Any]] = []
        self._redo: list[dict[str, Any]] = []

    @property
    def project(self) -> dict[str, Any]:
        return deepcopy(self._project)

    def execute(self, command: dict[str, Any]) -> None:
        candidate = deepcopy(self._project)
        self._apply(candidate, command)
        errors = validate(candidate)
        if errors:
            raise CommandError("; ".join(errors))
        self._undo.append(self._project)
        self._project = candidate
        self._redo.clear()

    @classmethod
    def _apply(cls, candidate: dict[str, Any], command: dict[str, Any]) -> None:
        if not isinstance(command, dict):
            raise CommandError("Command must be an object")
        kind = command.get("type")
        if not isinstance(kind, str):
            raise CommandError("Command type must be a string")
        if kind == "batch":
            commands = command.get("commands")
            if not isinstance(commands, list) or not commands:
                raise CommandError("batch requires a nonempty commands list")
            for child in commands:
                if isinstance(child, dict) and child.get("type") == "batch":
                    raise CommandError("Nested batches are not supported")
                cls._apply(candidate, child)
        elif kind == "set_name":
            candidate["name"] = command.get("name")
        elif kind == "renumber":
            collection = command.get("collection")
            item_id = command.get("id")
            new_id = command.get("new_id")
            if (not isinstance(collection, str)
                    or collection not in {"load_cases", "combinations"}):
                raise CommandError("Only load case and combination IDs can be renumbered")
            if (type(item_id) is not int or item_id < 1
                    or type(new_id) is not int or new_id < 1):
                raise CommandError("renumber requires positive integer IDs")
            items = candidate[collection]
            row = next((item for item in items if item["id"] == item_id), None)
            if row is None:
                raise CommandError(f"Unknown {collection} ID: {item_id!r}")
            if new_id == item_id:
                return
            other_collection = "combinations" if collection == "load_cases" else "load_cases"
            if any(item["id"] == new_id for item in items if item["id"] != item_id):
                raise CommandError(f"{collection} ID {new_id} already exists")
            if any(item["id"] == new_id for item in candidate[other_collection]):
                raise CommandError(f"ID {new_id} is already used by {other_collection}")
            row["id"] = new_id
            if collection == "load_cases":
                for load in candidate["member_loads"] + candidate["nodal_loads"]:
                    if load["case_id"] == item_id:
                        load["case_id"] = new_id
                for combination in candidate["combinations"]:
                    for factor in combination["factors"]:
                        if factor["case_id"] == item_id:
                            factor["case_id"] = new_id
        elif kind in {"add", "replace", "delete"}:
            collection = command.get("collection")
            if not isinstance(collection, str) or collection not in COLLECTIONS:
                raise CommandError(f"Unknown collection: {collection!r}")
            items = candidate[collection]
            if kind == "add":
                if (not isinstance(command.get("item"), dict)
                        or type(command["item"].get("id")) is not int
                        or command["item"]["id"] < 1):
                    raise CommandError("add requires an item with a positive integer ID")
                _validate_item(collection, command["item"])
                items.append(deepcopy(command["item"]))
            else:
                item_id = command.get("id")
                if type(item_id) is not int or item_id < 1:
                    raise CommandError("id must be a positive integer")
                matches = [index for index, item in enumerate(items) if item["id"] == item_id]
                if len(matches) != 1:
                    raise CommandError(f"Unknown {collection} ID: {item_id!r}")
                if kind == "delete":
                    del items[matches[0]]
                else:
                    item = command.get("item")
                    if not isinstance(item, dict) or item.get("id") != item_id:
                        raise CommandError("replacement must retain the original ID")
                    _validate_item(collection, item)
                    items[matches[0]] = deepcopy(item)
        elif kind == "move_nodes":
            node_ids = command.get("ids")
            dx, dy = command.get("dx"), command.get("dy")
            if (not isinstance(node_ids, list) or not node_ids
                    or any(type(value) is not int for value in node_ids)
                    or len(node_ids) != len(set(node_ids))
                    or type(dx) not in (int, float) or type(dy) not in (int, float)):
                raise CommandError("move_nodes requires distinct IDs and numeric dx, dy")
            nodes = {node["id"]: node for node in candidate["nodes"]}
            if any(node_id not in nodes for node_id in node_ids):
                raise CommandError("move_nodes references an unknown node")
            for node_id in node_ids:
                nodes[node_id]["x"] += dx
                nodes[node_id]["y"] += dy
        elif kind == "renumber_nodes":
            cls._renumber_nodes(candidate)
        elif kind == "renumber_elements":
            cls._renumber_elements(candidate)
        elif kind == "split_element":
            cls._split_element(candidate, command)
        elif kind == "merge_nodes":
            cls._merge_nodes(candidate, command)
        elif kind == "set_units":
            units = command.get("units")
            if not isinstance(units, dict):
                raise CommandError("set_units requires a units object")
            try:
                updated = convert_project_units(
                    candidate, units.get("length"), units.get("force")
                )
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            candidate.clear()
            candidate.update(updated)
        elif kind == "replicate":
            cls._replicate(candidate, command)
        else:
            raise CommandError(f"Unknown command: {kind!r}")

    @staticmethod
    def _renumber_nodes(project: dict[str, Any]) -> None:
        """Number nodes by first appearance in element-table order."""
        node_order = []
        seen = set()
        for element in project["elements"]:
            for key in ("node_i", "node_j"):
                node_id = element[key]
                if node_id not in seen:
                    seen.add(node_id)
                    node_order.append(node_id)
        node_order.extend(node["id"] for node in project["nodes"] if node["id"] not in seen)
        mapping = {old: index for index, old in enumerate(node_order, 1)}
        project["nodes"] = [
            dict(next(node for node in project["nodes"] if node["id"] == old), id=mapping[old])
            for old in node_order
        ]
        for element in project["elements"]:
            element["node_i"] = mapping[element["node_i"]]
            element["node_j"] = mapping[element["node_j"]]
        for support in project["supports"]:
            support["node_id"] = mapping[support["node_id"]]
        for load in project["nodal_loads"]:
            load["node_id"] = mapping[load["node_id"]]

    @staticmethod
    def _renumber_elements(project: dict[str, Any]) -> None:
        mapping = {element["id"]: index
                   for index, element in enumerate(project["elements"], 1)}
        for element in project["elements"]:
            element["id"] = mapping[element["id"]]
        for load in project["member_loads"]:
            load["element_id"] = mapping[load["element_id"]]

    @classmethod
    def _split_element(cls, project: dict[str, Any], command: dict[str, Any]) -> None:
        element_id, fraction = command.get("id"), command.get("fraction")
        element = next((e for e in project["elements"] if e["id"] == element_id), None)
        if (type(element_id) is not int or element is None
                or type(fraction) not in (int, float) or not 0 < fraction < 1):
            raise CommandError("split_element requires an existing element and an interior fraction")
        nodes = {node["id"]: node for node in project["nodes"]}
        a, b = nodes[element["node_i"]], nodes[element["node_j"]]
        node_id = max(nodes, default=0) + 1
        project["nodes"].append({
            "id": node_id, "x": a["x"] + fraction * (b["x"] - a["x"]),
            "y": a["y"] + fraction * (b["y"] - a["y"]),
        })
        new_id = max((e["id"] for e in project["elements"]), default=0) + 1
        second = dict(element, id=new_id, node_i=node_id, release_i=False)
        element["node_j"] = node_id
        element["release_j"] = False
        project["elements"].insert(project["elements"].index(element) + 1, second)
        next_load = max((load["id"] for load in project["member_loads"]), default=0) + 1
        for load in list(project["member_loads"]):
            if load["element_id"] == element_id:
                project["member_loads"].append(dict(load, id=next_load, element_id=new_id))
                next_load += 1
        cls._renumber_elements(project)
        cls._renumber_nodes(project)

    @classmethod
    def _merge_nodes(cls, project: dict[str, Any], command: dict[str, Any]) -> None:
        target, source = command.get("target_id"), command.get("source_id")
        nodes = {node["id"]: node for node in project["nodes"]}
        if (type(target) is not int or type(source) is not int or target == source
                or target not in nodes or source not in nodes):
            raise CommandError("merge_nodes requires two distinct existing node IDs")
        target_support = next((s for s in project["supports"] if s["node_id"] == target), None)
        source_support = next((s for s in project["supports"] if s["node_id"] == source), None)
        if target_support and source_support:
            target_definition = {key: value for key, value in target_support.items() if key != "id"}
            source_definition = {key: value for key, value in source_support.items() if key != "id"}
            if target_definition != source_definition:
                raise CommandError("Merged nodes have different supports; edit them to match first")
            project["supports"].remove(source_support)
        for element in project["elements"]:
            element["node_i"] = target if element["node_i"] == source else element["node_i"]
            element["node_j"] = target if element["node_j"] == source else element["node_j"]
        zero_elements = {e["id"] for e in project["elements"] if e["node_i"] == e["node_j"]}
        project["elements"] = [e for e in project["elements"] if e["id"] not in zero_elements]
        project["member_loads"] = [
            load for load in project["member_loads"] if load["element_id"] not in zero_elements
        ]
        if source_support:
            source_support["node_id"] = target
        for load in project["nodal_loads"]:
            if load["node_id"] == source:
                load["node_id"] = target
        project["nodes"] = [node for node in project["nodes"] if node["id"] != source]
        cls._renumber_nodes(project)

    @staticmethod
    def _replicate(project: dict[str, Any], command: dict[str, Any]) -> None:
        ids = command.get("ids")
        dx, dy, copies = command.get("dx"), command.get("dy"), command.get("copies")
        options = [command.get(key) for key in ("include_elements", "copy_supports", "copy_loads")]
        if (not isinstance(ids, list) or not ids or any(type(i) is not int for i in ids)
                or len(set(ids)) != len(ids) or type(dx) not in (int, float)
                or type(dy) not in (int, float) or type(copies) is not int or copies < 1
                or any(type(option) is not bool for option in options)):
            raise CommandError("replicate requires distinct IDs, offsets, positive copies, and boolean options")
        nodes = {item["id"]: item for item in project["nodes"]}
        if any(node_id not in nodes for node_id in ids):
            raise CommandError("replicate references an unknown node")
        selected = set(ids)
        originals = {name: list(project[name]) for name in COLLECTIONS}
        next_ids = {name: max((item["id"] for item in items), default=0) + 1
                    for name, items in originals.items()}

        def append(collection: str, item: dict[str, Any]) -> int:
            new_item = deepcopy(item)
            new_item["id"] = next_ids[collection]
            next_ids[collection] += 1
            project[collection].append(new_item)
            return new_item["id"]

        for copy_number in range(1, copies + 1):
            node_map = {}
            for node_id in sorted(selected):
                node = dict(nodes[node_id], x=nodes[node_id]["x"] + dx * copy_number,
                            y=nodes[node_id]["y"] + dy * copy_number)
                node_map[node_id] = append("nodes", node)
            element_map = {}
            if options[0]:
                for element in sorted(originals["elements"], key=lambda item: item["id"]):
                    if element["node_i"] in selected and element["node_j"] in selected:
                        new_element = dict(element, node_i=node_map[element["node_i"]],
                                           node_j=node_map[element["node_j"]])
                        element_map[element["id"]] = append("elements", new_element)
            if options[1]:
                for support in sorted(originals["supports"], key=lambda item: item["id"]):
                    if support["node_id"] in selected:
                        append("supports", dict(support, node_id=node_map[support["node_id"]]))
            if options[2]:
                for load in sorted(originals["nodal_loads"], key=lambda item: item["id"]):
                    if load["node_id"] in selected:
                        append("nodal_loads", dict(load, node_id=node_map[load["node_id"]]))
                for load in sorted(originals["member_loads"], key=lambda item: item["id"]):
                    if load["element_id"] in element_map:
                        append("member_loads", dict(load, element_id=element_map[load["element_id"]]))

    def undo(self) -> None:
        if not self._undo:
            raise CommandError("Nothing to undo")
        self._redo.append(self._project)
        self._project = self._undo.pop()

    def redo(self) -> None:
        if not self._redo:
            raise CommandError("Nothing to redo")
        self._undo.append(self._project)
        self._project = self._redo.pop()
