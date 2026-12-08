"""Graphical editing model and Tkinter canvas for Phase 4.

The Tk widgets are deliberately thin: all project changes are expressed as
C4 commands and all geometry calculations live in the testable classes below.
"""

from __future__ import annotations

import math
import tkinter as tk
from copy import deepcopy
from dataclasses import dataclass
from typing import Iterable


def snap_coordinate(value: float, grid: float = 0.25) -> float:
    """Snap a world coordinate to a grid, retaining the requested precision."""
    if grid <= 0:
        raise ValueError("grid must be positive")
    return round(round(value / grid) * grid, 12)


def snap_point(x: float, y: float, grid: float = 0.25) -> tuple[float, float]:
    return snap_coordinate(x, grid), snap_coordinate(y, grid)


def snap_direction(start: tuple[float, float], end: tuple[float, float], *,
                   horizontal_tolerance: float = 0,
                   vertical_tolerance: float = 0) -> tuple[float, float]:
    """Snap a drawn segment to five-degree directions, preserving its length."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if not length:
        return end
    degrees = math.degrees(math.atan2(dy, dx))
    horizontal_distance = abs((degrees + 90) % 180 - 90)
    vertical_distance = abs(abs(degrees) - 90)
    if horizontal_distance <= horizontal_tolerance + 1e-10:
        return start[0] + math.copysign(length, dx), start[1]
    if vertical_distance <= vertical_tolerance + 1e-10:
        return start[0], start[1] + math.copysign(length, dy)
    angle = math.radians(round(degrees / 5) * 5)
    x = start[0] + length * math.cos(angle)
    y = start[1] + length * math.sin(angle)
    return (start[0] if abs(x - start[0]) < 1e-12 else x,
            start[1] if abs(y - start[1]) < 1e-12 else y)


def simplify_stroke(points: list[tuple[float, float]], tolerance: float = 8.0) -> list[tuple[float, float]]:
    """Reduce a screen-space stroke to straight segments."""
    if len(points) < 3:
        return points[:]
    start, end = points[0], points[-1]
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_sq = dx * dx + dy * dy
    def distance(point):
        if not length_sq:
            return math.hypot(point[0] - start[0], point[1] - start[1])
        t = max(0, min(1, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_sq))
        return math.hypot(point[0] - start[0] - t * dx, point[1] - start[1] - t * dy)
    index = max(range(1, len(points) - 1), key=lambda i: distance(points[i]))
    if distance(points[index]) <= tolerance:
        return [start, end]
    return simplify_stroke(points[:index + 1], tolerance)[:-1] + simplify_stroke(points[index:], tolerance)


def ordered_endpoints(
    start: tuple[float, float], end: tuple[float, float]
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Order near-vertical members upward and other members left to right."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    angle = math.degrees(math.atan2(abs(dy), abs(dx)))
    key = (lambda point: (point[1], point[0])) if angle >= 60 - 1e-10 else (
        lambda point: (point[0], point[1]))
    return (start, end) if key(start) <= key(end) else (end, start)


def support_radial_direction(project: dict, node_id: int) -> tuple[float, float]:
    """Return the unit vector from a support node toward its attached members' centroid."""
    nodes = {node["id"]: node for node in project["nodes"]}
    node = nodes[node_id]
    attached = []
    weighted_x = 0.0
    weighted_y = 0.0
    total_length = 0.0
    for element in sorted(project["elements"], key=lambda row: row["id"]):
        if node_id not in (element["node_i"], element["node_j"]):
            continue
        start = nodes[element["node_i"]]
        end = nodes[element["node_j"]]
        dx = end["x"] - start["x"]
        dy = end["y"] - start["y"]
        length = math.hypot(dx, dy)
        if length == 0:
            continue
        other = end if element["node_i"] == node_id else start
        attached.append((other["x"] - node["x"], other["y"] - node["y"]))
        weighted_x += (start["x"] + end["x"]) * 0.5 * length
        weighted_y += (start["y"] + end["y"]) * 0.5 * length
        total_length += length

    if total_length:
        dx = weighted_x / total_length - node["x"]
        dy = weighted_y / total_length - node["y"]
    else:
        dx, dy = 0.0, 0.0
    length = math.hypot(dx, dy)
    if length <= 1e-12 and attached:
        dx, dy = attached[0]
        length = math.hypot(dx, dy)
    if length <= 1e-12:
        return 0.0, 1.0
    return dx / length, dy / length


@dataclass
class Viewport:
    """World-to-screen transform, with world Y positive upward."""

    scale: float = 40.0
    offset_x: float = 0.0
    offset_y: float = 0.0

    def world_to_screen(self, x: float, y: float) -> tuple[float, float]:
        return self.offset_x + x * self.scale, self.offset_y - y * self.scale

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        return (sx - self.offset_x) / self.scale, (self.offset_y - sy) / self.scale

    def pan(self, dx: float, dy: float) -> None:
        self.offset_x += dx
        self.offset_y += dy

    def zoom(self, factor: float, anchor_x: float = 0.0, anchor_y: float = 0.0) -> None:
        if factor <= 0:
            raise ValueError("zoom factor must be positive")
        world_x, world_y = self.screen_to_world(anchor_x, anchor_y)
        self.scale *= factor
        self.scale = max(0.1, min(self.scale, 1_000_000.0))
        sx, sy = self.world_to_screen(world_x, world_y)
        self.offset_x += anchor_x - sx
        self.offset_y += anchor_y - sy


# Common, discoverable aliases for integrations that use different names.
CanvasTransform = Viewport


class SelectionManager:
    def __init__(self) -> None:
        self.nodes: set[int] = set()
        self.elements: set[int] = set()

    def clear(self) -> None:
        self.nodes.clear()
        self.elements.clear()

    def select_node(self, node_id: int, add: bool = False) -> None:
        if not add:
            self.clear()
        self.nodes.add(node_id)

    def select_element(self, element_id: int, add: bool = False) -> None:
        if not add:
            self.clear()
        self.elements.add(element_id)

    def toggle_node(self, node_id: int) -> None:
        if node_id in self.nodes:
            self.nodes.remove(node_id)
        else:
            self.nodes.add(node_id)

    def select_nodes(self, node_ids: Iterable[int], add: bool = False) -> set[int]:
        if not add:
            self.nodes.clear()
            self.elements.clear()
        self.nodes.update(node_ids)
        return set(self.nodes)

    def clear_selection(self) -> None:
        self.clear()

    def box_select(
        self,
        project: dict,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        add: bool = False,
    ) -> set[int]:
        return self.select_nodes_in_box(project, x1, y1, x2, y2, add=add)

    def select_nodes_in_box(
        self,
        project: dict,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        add: bool = False,
    ) -> set[int]:
        if not add:
            self.nodes.clear()
            self.elements.clear()
        left, right = sorted((x1, x2))
        bottom, top = sorted((y1, y2))
        selected = {
            node["id"] for node in project["nodes"]
            if left <= node["x"] <= right and bottom <= node["y"] <= top
        }
        self.nodes.update(selected)
        return selected

    @property
    def selected_nodes(self) -> set[int]:
        return set(self.nodes)

    @property
    def selected_elements(self) -> set[int]:
        return set(self.elements)


CanvasSelection = SelectionManager


class ReplicatePreview:
    """A non-mutating replicate preview suitable for ghost drawing."""

    def __init__(self, project: dict, ids: Iterable[int], dx: float, dy: float,
                 copies: int = 1, include_elements: bool = True,
                 copy_supports: bool = False, copy_loads: bool = False) -> None:
        self.project = deepcopy(project)
        self.command = {
            "type": "replicate",
            "ids": list(sorted(set(ids))),
            "dx": dx,
            "dy": dy,
            "copies": copies,
            "include_elements": include_elements,
            "copy_supports": copy_supports,
            "copy_loads": copy_loads,
        }

    def ghost_nodes(self) -> list[dict]:
        selected = set(self.command["ids"])
        originals = {node["id"]: node for node in self.project["nodes"]}
        result = []
        for copy_number in range(1, self.command["copies"] + 1):
            for node_id in sorted(selected):
                node = originals[node_id]
                result.append({
                    "id": node_id,
                    "copy": copy_number,
                    "x": node["x"] + self.command["dx"] * copy_number,
                    "y": node["y"] + self.command["dy"] * copy_number,
                })
        return result


class GraphicalCanvas:
    """Tkinter canvas controller backed by C4 ProjectHistory operations."""

    def __init__(self, master=None, history=None, project=None,
                 grid: float = 0.25, width: int = 900, height: int = 600):
        self.history = history
        self.project = deepcopy(project) if project is not None else (
            history.project if history is not None else None
        )
        self.viewport = Viewport()
        self.selection = SelectionManager()
        self.grid = grid
        self.snap_enabled = grid > 0
        self._gesture_start = None
        self._box_start = None
        self._pending_element_node = None
        self.widget = None
        self.load_case_id: int | None = None
        self.result = None
        self.result_field = "Structure"
        self.result_analysis = ""
        self.result_loads = None
        self.result_filled = False
        self.show_local_axes = False

        if master is not None:
            self.widget = tk.Canvas(master, width=width, height=height,
                                    background="#ffffff", highlightthickness=1)
            self.widget.bind("<ButtonPress-1>", self._left_press)
            self.widget.bind("<B1-Motion>", self._left_drag)
            self.widget.bind("<ButtonRelease-1>", self._left_release)
            self.widget.bind("<ButtonPress-3>", self._pan_press)
            self.widget.bind("<B3-Motion>", self._pan_drag)
            self.widget.bind("<ButtonPress-2>", self._pan_press)
            self.widget.bind("<B2-Motion>", self._pan_drag)
            self.widget.bind("<MouseWheel>", self._mouse_wheel)
            self.widget.bind("<Control-MouseWheel>", self._mouse_wheel)
            self.widget.bind("<Configure>", lambda _event: self.refresh())

    def set_project(self, project: dict) -> None:
        self.project = deepcopy(project)
        self.refresh()

    def set_load_case(self, case_id: int | None) -> None:
        """Choose the load case shown in the canvas overlay."""
        if case_id is not None:
            if not isinstance(case_id, int):
                raise ValueError("load case ID must be an integer")
            if not any(case["id"] == case_id for case in (self.project or {}).get("load_cases", [])):
                raise ValueError(f"Unknown load case ID: {case_id}")
        self.load_case_id = case_id
        self.refresh()

    def show_load_case(self, case_id: int | None) -> None:
        self.set_load_case(case_id)

    def overlay_load_case(self, case_id: int | None) -> None:
        self.set_load_case(case_id)

    @property
    def canvas(self):
        return self.widget

    def clear_selection(self) -> None:
        self.selection.clear()
        self.refresh()

    def fit_project(self, padding: float = 40.0) -> None:
        if not self.project or not self.project["nodes"]:
            return
        if self.widget is not None:
            width = max(self.widget.winfo_width(), 1)
            height = max(self.widget.winfo_height(), 1)
        else:
            width, height = 900, 600
        xs = [node["x"] for node in self.project["nodes"]]
        ys = [node["y"] for node in self.project["nodes"]]
        span_x = max(xs) - min(xs)
        span_y = max(ys) - min(ys)
        if span_x == 0:
            span_x = 1.0
        if span_y == 0:
            span_y = 1.0
        self.viewport.scale = min(
            (width - 2 * padding) / span_x,
            (height - 2 * padding) / span_y,
        )
        self.viewport.scale = max(0.1, self.viewport.scale)
        cx = (min(xs) + max(xs)) / 2
        cy = (min(ys) + max(ys)) / 2
        sx, sy = width / 2, height / 2
        self.viewport.offset_x = sx - cx * self.viewport.scale
        self.viewport.offset_y = sy + cy * self.viewport.scale
        self.refresh()

    def set_grid(self, grid: float) -> None:
        if grid <= 0:
            raise ValueError("grid must be positive")
        self.grid = grid
        self.refresh()

    def set_snap_enabled(self, enabled: bool) -> None:
        self.snap_enabled = bool(enabled)
        self.refresh()

    def pan(self, dx: float, dy: float) -> None:
        self.viewport.pan(dx, dy)
        self.refresh()

    def zoom(self, factor: float, anchor_x: float = 0.0,
             anchor_y: float = 0.0) -> None:
        self.viewport.zoom(factor, anchor_x, anchor_y)
        self.refresh()

    def screen_to_world(self, sx: float, sy: float,
                        snap: bool | None = None) -> tuple[float, float]:
        x, y = self.viewport.screen_to_world(sx, sy)
        if (self.snap_enabled if snap is None else snap):
            return snap_point(x, y, self.grid)
        return x, y

    def world_to_screen(self, x: float, y: float) -> tuple[float, float]:
        return self.viewport.world_to_screen(x, y)

    def hit_node(self, sx: float, sy: float, tolerance: float = 12.0) -> int | None:
        if not self.project:
            return None
        for node in self.project["nodes"]:
            nx, ny = self.world_to_screen(node["x"], node["y"])
            if math.hypot(nx - sx, ny - sy) <= tolerance:
                return node["id"]
        return None

    def hit_element(self, sx: float, sy: float, tolerance: float = 8.0) -> int | None:
        if not self.project:
            return None
        node_map = {node["id"]: node for node in self.project["nodes"]}
        for element in self.project["elements"]:
            a = node_map[element["node_i"]]
            b = node_map[element["node_j"]]
            ax, ay = self.world_to_screen(a["x"], a["y"])
            bx, by = self.world_to_screen(b["x"], b["y"])
            vx, vy = bx - ax, by - ay
            length_sq = vx * vx + vy * vy
            if length_sq == 0:
                continue
            t = max(0.0, min(1.0, ((sx - ax) * vx + (sy - ay) * vy) / length_sq))
            px, py = ax + t * vx, ay + t * vy
            if math.hypot(sx - px, sy - py) <= tolerance:
                return element["id"]
        return None

    def hit_element_label(self, sx: float, sy: float, tolerance: float = 24.0) -> int | None:
        if not self.project:
            return None
        for element in self.project["elements"]:
            for item in self.widget.find_withtag(f"element_label_{element['id']}"):
                bounds = self.widget.bbox(item)
                x, y = self.widget.coords(item)
                if (bounds and bounds[0] <= sx <= bounds[2] and bounds[1] <= sy <= bounds[3]
                        or math.hypot(x - sx, y - sy) <= tolerance):
                    return element["id"]
        return None

    def select_at(self, sx: float, sy: float, add: bool = False) -> bool:
        node_id = self.hit_node(sx, sy)
        if node_id is not None:
            self.selection.select_node(node_id, add=add)
            self.refresh()
            return True
        element_id = self.hit_element(sx, sy)
        if element_id is not None:
            self.selection.select_element(element_id, add=add)
            self.refresh()
            return True
        if not add:
            self.selection.clear()
        self.refresh()
        return False

    def select_box(self, sx1: float, sy1: float, sx2: float, sy2: float,
                   add: bool = False) -> set[int]:
        x1, y1 = self.viewport.screen_to_world(sx1, sy1)
        x2, y2 = self.viewport.screen_to_world(sx2, sy2)
        selected = self.selection.select_nodes_in_box(
            self.project or {"nodes": []}, x1, y1, x2, y2, add=add
        )
        self.refresh()
        return selected

    def draw_node(self, x: float, y: float, item: dict | None = None) -> dict:
        """Add a node by snapping unless item supplies a complete node record."""
        if item is not None:
            if not isinstance(item, dict):
                raise ValueError("item must be a node object")
            node = deepcopy(item)
        else:
            if self.project is None:
                raise ValueError("A project is required")
            if self.history is None:
                raise ValueError("ProjectHistory is required to add nodes")
            if not self.project["nodes"]:
                x, y = 0, 0
            else:
                sx, sy = self.world_to_screen(x, y)
                if self.hit_node(sx, sy) is not None:
                    raise ValueError("A node already exists near this point.")
                element_id = self.hit_element(sx, sy)
                if element_id is not None:
                    element = next(e for e in self.project["elements"] if e["id"] == element_id)
                    nodes = {n["id"]: n for n in self.project["nodes"]}
                    a, b = nodes[element["node_i"]], nodes[element["node_j"]]
                    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                    fraction = ((x - a["x"]) * dx + (y - a["y"]) * dy) / (dx * dx + dy * dy)
                    if 0 < fraction < 1:
                        px, py = a["x"] + fraction * dx, a["y"] + fraction * dy
                        self.history.execute({"type": "split_element", "id": element_id,
                                              "fraction": fraction})
                        self.project = self.history.project
                        self.selection.clear()
                        self.refresh()
                        return deepcopy(next(n for n in self.project["nodes"]
                                             if n["x"] == px and n["y"] == py))
            max_id = max((n["id"] for n in self.project["nodes"]), default=0)
            if self.snap_enabled:
                x, y = snap_point(x, y, self.grid)
            node = {"id": max_id + 1, "x": x, "y": y}
        if self.history is None:
            raise ValueError("ProjectHistory is required to add nodes")
        self.history.execute({"type": "add", "collection": "nodes", "item": node})
        self.project = self.history.project
        self.refresh()
        return deepcopy(node)

    def draw_element(self, node_i: int, node_j: int, section_id: int | None,
                     beta_deg: float = 0.0, release_i: bool = False,
                     release_j: bool = False) -> dict:
        if self.project is None:
            raise ValueError("A project is required")
        max_id = max((e["id"] for e in self.project["elements"]), default=0)
        element = {
            "id": max_id + 1,
            "node_i": node_i,
            "node_j": node_j,
            "section_id": section_id,
            "beta_deg": beta_deg,
            "release_i": release_i,
            "release_j": release_j,
        }
        if self.history is None:
            raise ValueError("ProjectHistory is required to add elements")
        self.history.execute({"type": "batch", "commands": [
            {"type": "add", "collection": "elements", "item": element},
            {"type": "renumber_nodes"},
        ]})
        self.project = self.history.project
        self.selection.clear()
        self.refresh()
        return deepcopy(element)

    def stroke_crossings(
        self, points: list[tuple[float, float]]
    ) -> list[list[tuple[float, tuple[float, float]]]]:
        if self.project is None:
            raise ValueError("A project is required")
        crossings = [[] for _ in range(max(0, len(points) - 1))]
        nodes = {node["id"]: node for node in self.project["nodes"]}
        for element in self.project["elements"]:
            a, b = nodes[element["node_i"]], nodes[element["node_j"]]
            sx, sy = b["x"] - a["x"], b["y"] - a["y"]
            for index, (p, q) in enumerate(zip(points, points[1:])):
                rx, ry = q[0] - p[0], q[1] - p[1]
                denominator = rx * sy - ry * sx
                if abs(denominator) < 1e-12:
                    continue
                t = ((a["x"] - p[0]) * sy - (a["y"] - p[1]) * sx) / denominator
                u = ((a["x"] - p[0]) * ry - (a["y"] - p[1]) * rx) / denominator
                if 1e-8 < t < 1 - 1e-8 and 1e-8 < u < 1 - 1e-8:
                    crossings[index].append((t, (p[0] + t * rx, p[1] + t * ry)))
        return crossings

    def draw_polyline(self, points: list[tuple[float, float]], snap: bool = True,
                      connect_crossings: bool = True, ordered: bool = False,
                      rebase_from: tuple[float, float] | None = None) -> list[int]:
        """Create a polyline as one undoable edit, reusing coincident nodes."""
        if self.project is None or self.history is None:
            raise ValueError("A project and history are required")
        if len(points) < 2:
            raise ValueError("At least two points are required")
        coordinates = {(n["x"], n["y"]): n["id"] for n in self.project["nodes"]}
        next_node = max((n["id"] for n in self.project["nodes"]), default=0) + 1
        next_element = max((e["id"] for e in self.project["elements"]), default=0) + 1
        section_id = next((s["id"] for s in self.project["sections"]), None)
        commands, ids = [], []
        path_points = [
            snap_point(x, y, self.grid) if snap and self.snap_enabled else (x, y)
            for x, y in points
        ]
        crossings = self.stroke_crossings(path_points) if connect_crossings else [
            [] for _ in path_points[:-1]]
        world_points = []
        for index, point in enumerate(path_points[:-1]):
            world_points.append(point)
            world_points.extend(crossing for _, crossing in sorted(crossings[index]))
        if path_points:
            world_points.append(path_points[-1])
        split_points = {}
        aliases = {}
        tolerance = 7 / max(self.viewport.scale, 1)
        node_map = {node["id"]: node for node in self.project["nodes"]}
        for element in self.project["elements"]:
            start, end = node_map[element["node_i"]], node_map[element["node_j"]]
            vx, vy = end["x"] - start["x"], end["y"] - start["y"]
            length_sq = vx * vx + vy * vy
            if not length_sq:
                continue
            for x, y in world_points:
                t = ((x - start["x"]) * vx + (y - start["y"]) * vy) / length_sq
                if not 1e-8 < t < 1 - 1e-8:
                    continue
                px, py = start["x"] + t * vx, start["y"] + t * vy
                if math.hypot(x - px, y - py) > tolerance:
                    continue
                point = (px, py)
                if point in coordinates:
                    node_id = coordinates[point]
                else:
                    node_id = next_node
                    next_node += 1
                    coordinates[point] = node_id
                    commands.append({"type": "add", "collection": "nodes",
                                     "item": {"id": node_id, "x": point[0], "y": point[1]}})
                aliases[(x, y)] = point
                split_points.setdefault(element["id"], []).append((t, node_id))
        if split_points:
            for element in self.project["elements"]:
                splits = sorted(set(split_points.get(element["id"], [])))
                if not splits:
                    continue
                node_ids = [element["node_i"]] + [node_id for _, node_id in splits] + [element["node_j"]]
                element_ids = [element["id"]] + list(range(next_element, next_element + len(node_ids) - 2))
                next_element += len(node_ids) - 2
                for index, (node_i, node_j, element_id) in enumerate(
                    zip(node_ids, node_ids[1:], element_ids)
                ):
                    member = dict(
                        element, id=element_id, node_i=node_i, node_j=node_j,
                        release_i=element["release_i"] if index == 0 else False,
                        release_j=element["release_j"] if index == len(node_ids) - 2 else False,
                    )
                    command = {"type": "replace" if index == 0 else "add",
                               "collection": "elements", "item": member}
                    if index == 0:
                        command["id"] = element["id"]
                    commands.append(command)
                for load in [l for l in self.project["member_loads"]
                             if l["element_id"] == element["id"]]:
                    for segment_id in element_ids[1:]:
                        commands.append({"type": "add", "collection": "member_loads",
                                         "item": dict(load, id=max(
                                             (item["id"] for item in self.project["member_loads"]),
                                             default=0) + 1 + len([
                                                 c for c in commands
                                                 if c.get("collection") == "member_loads"]),
                                             element_id=segment_id)})
        for x, y in world_points:
            point = aliases.get((x, y), (x, y))
            if point not in coordinates:
                coordinates[point] = next_node
                commands.append({"type": "add", "collection": "nodes",
                                 "item": {"id": next_node, "x": point[0], "y": point[1]}})
                next_node += 1
            node_id = coordinates[point]
            if ids and ids[-1] == node_id:
                continue
            if ids:
                node_i, node_j = ids[-1], node_id
                if ordered:
                    positions = {value: point for point, value in coordinates.items()}
                    first, _ = ordered_endpoints(positions[node_i], positions[node_j])
                    if first == positions[node_j]:
                        node_i, node_j = node_j, node_i
                commands.append({"type": "add", "collection": "elements", "item": {
                    "id": next_element, "node_i": node_i, "node_j": node_j,
                    "section_id": section_id, "beta_deg": 0,
                    "release_i": False, "release_j": False}})
                next_element += 1
            ids.append(node_id)
        if len(ids) < 2:
            raise ValueError("The stroke must span at least two distinct points.")
        origin = (0.0, 0.0)
        if rebase_from is not None:
            origin = min(coordinates, key=lambda point: (
                math.dist(point, rebase_from), coordinates[point]))
            if origin != (0, 0):
                commands.append({"type": "move_nodes", "ids": list(coordinates.values()),
                                 "dx": -origin[0], "dy": -origin[1]})
        commands.extend(({"type": "renumber_elements"}, {"type": "renumber_nodes"}))
        self.history.execute({"type": "batch", "commands": commands})
        self.project = self.history.project
        self.selection.clear()
        if rebase_from is not None:
            self.viewport.offset_x += origin[0] * self.viewport.scale
            self.viewport.offset_y -= origin[1] * self.viewport.scale
        self.refresh()
        final_ids = {(n["x"], n["y"]): n["id"] for n in self.project["nodes"]}
        return [final_ids[(aliases.get(point, point)[0] - origin[0],
                           aliases.get(point, point)[1] - origin[1])]
                for point in world_points]

    def move_selected(self, dx: float, dy: float) -> dict:
        command = {
            "type": "move_nodes",
            "ids": sorted(self.selection.nodes),
            "dx": dx,
            "dy": dy,
        }
        if self.history is None:
            raise ValueError("ProjectHistory is required")
        self.history.execute(command)
        self.project = self.history.project
        self.refresh()
        return command

    def replicate_selected(self, dx: float, dy: float, copies: int,
                           include_elements: bool = True,
                           copy_supports: bool = False,
                           copy_loads: bool = False) -> dict:
        command = {
            "type": "replicate",
            "ids": sorted(self.selection.nodes),
            "dx": dx,
            "dy": dy,
            "copies": copies,
            "include_elements": include_elements,
            "copy_supports": copy_supports,
            "copy_loads": copy_loads,
        }
        if self.history is None:
            raise ValueError("ProjectHistory is required")
        self.history.execute({"type": "batch", "commands": [
            command, {"type": "renumber_nodes"}]})
        self.project = self.history.project
        self.selection.clear()
        self.refresh()
        return command

    def preview_replicate(self, dx: float, dy: float, copies: int,
                          include_elements: bool = True,
                          copy_supports: bool = False,
                          copy_loads: bool = False) -> ReplicatePreview:
        if not self.project:
            raise ValueError("A project is required")
        return ReplicatePreview(
            self.project, self.selection.nodes, dx, dy, copies,
            include_elements, copy_supports, copy_loads,
        )

    def refresh(self, _event=None) -> None:
        if self.widget is None or self.project is None:
            return
        canvas = self.widget
        canvas.delete("all")
        width = max(canvas.winfo_width(), 1)
        height = max(canvas.winfo_height(), 1)

        if self.grid > 0:
            x_world, y_world = self.viewport.screen_to_world(0, 0)
            x_world_end, y_world_end = self.viewport.screen_to_world(width, height)
            step = self.grid
            while step * self.viewport.scale < 8:
                step *= 2
            start_x = math.floor(min(x_world, x_world_end) / step) * step
            end_x = math.ceil(max(x_world, x_world_end) / step) * step
            start_y = math.floor(min(y_world, y_world_end) / step) * step
            end_y = math.ceil(max(y_world, y_world_end) / step) * step
            x = start_x
            while x <= end_x:
                sx, _ = self.world_to_screen(x, 0)
                canvas.create_line(sx, 0, sx, height, fill="#edf1f5")
                x += step
            y = start_y
            while y <= end_y:
                _, sy = self.world_to_screen(0, y)
                canvas.create_line(0, sy, width, sy, fill="#edf1f5")
                y += step

        node_map = {node["id"]: node for node in self.project["nodes"]}
        section_map = {section["id"]: section["name"] for section in self.project["sections"]}
        for element in self.project["elements"]:
            a = node_map[element["node_i"]]
            b = node_map[element["node_j"]]
            ax, ay = self.world_to_screen(a["x"], a["y"])
            bx, by = self.world_to_screen(b["x"], b["y"])
            selected = element["id"] in self.selection.elements
            canvas.create_line(ax, ay, bx, by, width=5 if selected else 3,
                               fill="#2563eb" if selected else "#475569",
                               tags=("element", f"element_{element['id']}"))
            screen_length = math.hypot(bx - ax, by - ay)
            if screen_length:
                ux, uy = (bx - ax) / screen_length, (by - ay) / screen_length
                for end, released, ex, ey, direction in (
                    ("i", element["release_i"], ax, ay, 1),
                    ("j", element["release_j"], bx, by, -1),
                ):
                    if released:
                        inset = min(12, screen_length * 0.4)
                        cx = ex + ux * inset * direction
                        cy = ey + uy * inset * direction
                        canvas.create_oval(
                            cx - 5, cy - 5, cx + 5, cy + 5,
                            outline="#9a4a06", fill="#ffffff", width=2,
                            tags=("element_release", f"element_release_{element['id']}_{end}"),
                        )
            mx, my = (ax + bx) / 2, (ay + by) / 2
            length = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
            section = section_map.get(element["section_id"], "Unassigned")
            angle = math.degrees(math.atan2(ay - by, bx - ax))
            if angle > 90:
                angle -= 180
            elif angle < -90:
                angle += 180
            radians = math.radians(angle)
            canvas.create_text(mx - 10 * math.sin(radians), my - 10 * math.cos(radians),
                               text=f"{element['id']}  |  {section}",
                               fill="#9a3412", font=("TkDefaultFont", 9, "bold"), angle=angle,
                               tags=("element_label", f"element_label_{element['id']}"))
            if screen_length:
                if self.show_local_axes:
                    ux, uy = (bx - ax) / screen_length, (by - ay) / screen_length
                    for label, vx, vy, color in (
                        ("x", ux, uy, "#dc2626"), ("y", uy, -ux, "#16a34a")
                    ):
                        canvas.create_line(mx, my, mx + vx * 30, my + vy * 30,
                                           arrow="last", fill=color, width=2,
                                           tags=("local_axes", f"local_{label}_{element['id']}"))
                        canvas.create_text(mx + vx * 40, my + vy * 40, text=label,
                                           fill=color, tags=("local_axes",))
                nx, ny = -(by - ay) / screen_length, (bx - ax) / screen_length
                x1, y1 = ax + nx * 25, ay + ny * 25
                x2, y2 = bx + nx * 25, by + ny * 25
                canvas.create_line(ax + nx * 17, ay + ny * 17, ax + nx * 31, ay + ny * 31, fill="#94a3b8")
                canvas.create_line(bx + nx * 17, by + ny * 17, bx + nx * 31, by + ny * 31, fill="#94a3b8")
                canvas.create_line(x1, y1, x2, y2, fill="#94a3b8", arrow="both", arrowshape=(5, 6, 2))
                dimension = f"{length:.2f} {self.project['units']['length']}"
                dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                if dx and dy:
                    slope = math.degrees(math.atan2(dy, dx))
                    dimension += f"  |  {slope:.6g}\N{DEGREE SIGN}"
                canvas.create_text((x1 + x2) / 2 + nx * 9, (y1 + y2) / 2 + ny * 9,
                                   text=dimension, angle=angle,
                                   fill="#64748b", tags=("dimension",))

        support_map = {support["node_id"]: support for support in self.project["supports"]}
        for node in self.project["nodes"]:
            sx, sy = self.world_to_screen(node["x"], node["y"])
            selected = node["id"] in self.selection.nodes
            canvas.create_oval(sx - 7, sy - 7, sx + 7, sy + 7,
                               fill="#2563eb" if selected else "#ffffff",
                               outline="#2563eb" if selected else "#172033", width=2,
                               tags=("node", f"node_{node['id']}"))
            canvas.create_text(sx + 10, sy - 10, anchor="sw",
                               text=str(node["id"]), fill="#1d4ed8",
                               tags=("node_label", f"node_label_{node['id']}"))
            support = support_map.get(node["id"])
            if support:
                if support["rotation"] == "fixed":
                    radial_x, radial_y = support_radial_direction(self.project, node["id"])
                    radial_x, radial_y = radial_x, -radial_y
                    tangent_x, tangent_y = -radial_y, radial_x
                    outward_x, outward_y = -radial_x, -radial_y
                    center_x = sx + outward_x * 14
                    center_y = sy + outward_y * 14
                    canvas.create_line(
                        center_x - tangent_x * 6, center_y - tangent_y * 6,
                        center_x + tangent_x * 6, center_y + tangent_y * 6,
                        fill="#334155", width=2,
                        tags=("support_fixed", f"support_fixed_{support['id']}"))
                    for offset in (-8, -3, 2, 7):
                        x = center_x + tangent_x * offset
                        y = center_y + tangent_y * offset
                        canvas.create_line(
                            x, y, x + outward_x * 8 + tangent_x * 3,
                            y + outward_y * 8 + tangent_y * 3,
                            fill="#334155", width=1,
                            tags=("support_fixed_hatch", f"support_fixed_{support['id']}"))
                elif support["x"] == "free" or support["y"] == "free":
                    if (support["x"] == "free"
                            and (support["y"] != "free" or support["rotation"] != "spring")):
                        canvas.create_line(sx - 9, sy + 2, sx + 9, sy + 2,
                                           fill="#334155", width=2, tags=("support_translation",))
                        canvas.create_oval(sx - 7, sy + 4, sx - 1, sy + 10,
                                           outline="#334155", fill="white", tags=("support_translation",))
                        canvas.create_oval(sx + 1, sy + 4, sx + 7, sy + 10,
                                           outline="#334155", fill="white", tags=("support_translation",))
                        canvas.create_line(sx - 12, sy + 12, sx + 12, sy + 12,
                                           fill="#334155", width=2, tags=("support_translation",))
                    elif support["y"] == "free" and support["x"] != "free":
                        canvas.create_line(sx - 2, sy - 9, sx - 2, sy + 9,
                                           fill="#334155", width=2, tags=("support_translation",))
                        canvas.create_oval(sx - 10, sy - 7, sx - 4, sy - 1,
                                           outline="#334155", fill="white", tags=("support_translation",))
                        canvas.create_oval(sx - 10, sy + 1, sx - 4, sy + 7,
                                           outline="#334155", fill="white", tags=("support_translation",))
                        canvas.create_line(sx - 12, sy - 12, sx - 12, sy + 12,
                                           fill="#334155", width=2, tags=("support_translation",))
                else:
                    canvas.create_polygon(sx - 12, sy + 9, sx + 12, sy + 9,
                                          sx, sy - 7, fill="#44506a", tags=("support_translation",))
                    canvas.create_line(sx - 13, sy + 12, sx + 13, sy + 12,
                                       fill="#334155", width=2, tags=("support_translation",))
                if support["rotation"] == "spring":
                    radial_x, radial_y = support_radial_direction(self.project, node["id"])
                    outward_x, outward_y = -radial_x, radial_y
                    tangent_x, tangent_y = -outward_y, outward_x
                    points = []
                    for index in range(11):
                        theta = math.radians(-50 + index * 10)
                        radius = 26 if index in (0, 10) else 23 if index % 2 else 29
                        along, across = radius * math.cos(theta), radius * math.sin(theta)
                        points.extend((sx + outward_x * along + tangent_x * across,
                                       sy + outward_y * along + tangent_y * across))
                    canvas.create_line(*points, fill="#9a3412", width=2,
                                       tags=("support_spring", f"support_spring_{support['id']}"))
                    canvas.create_text(sx + outward_x * 42, sy + outward_y * 42,
                                       text="k\N{GREEK SMALL LETTER THETA}", fill="#9a3412",
                                       tags=("support_spring", f"support_spring_{support['id']}"))

        if self.result is not None:
            self._draw_result(node_map)
            return

        self._draw_loads(node_map)

    def _draw_loads(self, node_map, loads=None):
        canvas = self.widget

        def load_label(x, y, nx, ny, text, tag):
            item = canvas.create_text(x, y, text=text, fill="#b91c1c", tags=(tag,))
            x1, y1, x2, y2 = canvas.bbox(item)
            # Clear the load boundary by the projected half-size of the text.
            distance = abs(nx) * (x2 - x1) / 2 + abs(ny) * (y2 - y1) / 2 + 5
            canvas.move(item, nx * distance, ny * distance)

        nodal_loads = self.project["nodal_loads"] if loads is None else loads["nodal_loads"]
        if self.load_case_id is not None:
            if loads is None:
                nodal_loads = [load for load in nodal_loads if load["case_id"] == self.load_case_id]
        for load in nodal_loads:
            node = node_map[load["node_id"]]
            sx, sy = self.world_to_screen(node["x"], node["y"])
            magnitude = math.hypot(load["fx"], load["fy"])
            if magnitude:
                length = max(15, min(45, magnitude * 3))
                ux, uy = load["fx"] / magnitude, -load["fy"] / magnitude
                canvas.create_line(sx - ux * length, sy - uy * length, sx, sy,
                                   fill="#dc2626", width=2, arrow="last", tags=("nodal_load",))
                label = ", ".join(f"{name} {load[key]:g}"
                                  for name, key in (("Fx", "fx"), ("Fy", "fy")) if load[key])
                load_label(sx - ux * length, sy - uy * length, -ux, -uy,
                           f"{label} {self.project['units']['force']}", "nodal_load")
            if load["mz"]:
                canvas.create_arc(sx + 8, sy - 22, sx + 38, sy + 8,
                                  start=30, extent=280 if load["mz"] > 0 else -280,
                                  style="arc", outline="#dc2626", width=2, tags=("nodal_load",))
                canvas.create_text(sx + 18, sy + 15, anchor="n",
                                   text=f"Mz {load['mz']:g} {self.project['units']['force']} {self.project['units']['length']}",
                                   fill="#b91c1c", tags=("nodal_load",))

        member_loads = self.project["member_loads"] if loads is None else loads["member_loads"]
        if self.load_case_id is not None and loads is None:
            member_loads = [
                load for load in member_loads
                if load["case_id"] == self.load_case_id
            ]
        for load in member_loads:
            element = next(
                (item for item in self.project["elements"] if item["id"] == load["element_id"]),
                None,
            )
            if element is None:
                continue
            a = node_map[element["node_i"]]
            b = node_map[element["node_j"]]
            mx, my = (a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2
            sx, sy = self.world_to_screen(mx, my)
            dx = b["x"] - a["x"]
            dy = b["y"] - a["y"]
            length = math.hypot(dx, dy)
            if length == 0:
                continue
            ax, ay = self.world_to_screen(a["x"], a["y"])
            bx, by = self.world_to_screen(b["x"], b["y"])
            screen_length = math.hypot(bx - ax, by - ay)
            if loads is not None:
                qx, qy = load["qx"], load["qy"]
                magnitude = math.hypot(qx, qy)
                if not magnitude:
                    continue
                if dx and dy:
                    tx, ty = dx / length, dy / length
                    if b["x"] < a["x"]:
                        tx, ty = -tx, -ty
                    normal = -qx * ty + qy * tx
                    axial = qx * tx + qy * ty
                    tolerance = magnitude * 1e-12
                    normal = 0.0 if abs(normal) <= tolerance else normal
                    axial = 0.0 if abs(axial) <= tolerance else axial
                    if axial:
                        # Place the axial arrows on the opposite side of the
                        # member from the normal load arrows.
                        side = -1 if normal < 0 else 1
                        ox, oy = -ty * side, -tx * side
                        sign = 1 if axial > 0 else -1
                        count = max(1, min(12, int(screen_length / 35)))
                        arrow_length = min(24, screen_length / count * 0.6)
                        for index in range(count):
                            t = (index + 0.5) / count
                            x, y = ax + t * (bx - ax) + ox * 22, ay + t * (by - ay) + oy * 22
                            vx, vy = tx * sign * arrow_length / 2, -ty * sign * arrow_length / 2
                            canvas.create_line(x - vx, y - vy, x + vx, y + vy,
                                               fill="#dc2626", width=2, arrow="last",
                                               tags=("member_load", "member_load_axial"))
                        load_label(sx + ox * 22, sy + oy * 22, ox, oy,
                                   f"axial {axial:.3g} {self.project['units']['force']}/{self.project['units']['length']}",
                                   "member_load")
                    if not normal:
                        continue
                    sign = 1 if normal > 0 else -1
                    ux, uy = -ty * sign, tx * sign
                    label = f"normal {normal:.3g}"
                else:
                    ux, uy = qx / magnitude, qy / magnitude
                    label = ", ".join(f"{name} {value:.3g}"
                                      for name, value in (("qx", qx), ("qy", qy)) if value)
            elif load["direction"] == "global_x":
                ux, uy = (1.0 if load["value"] >= 0 else -1.0), 0.0
            elif load["direction"] == "global_y":
                ux, uy = 0.0, (1.0 if load["value"] >= 0 else -1.0)
            else:
                ux, uy = -dy / length, dx / length
                if b["x"] < a["x"]:
                    ux, uy = -ux, -uy
                if load["value"] < 0:
                    ux, uy = -ux, -uy
            if loads is None and not load["value"]:
                continue
            if loads is None:
                label = f"{load['value']:g}"
            arrow_length = 30
            tails = []
            count = max(2, min(12, int(screen_length / 35) + 1))
            for index in range(count):
                t = index / (count - 1)
                x, y = ax + t * (bx - ax), ay + t * (by - ay)
                tail = (x - ux * arrow_length, y + uy * arrow_length)
                tails.append(tail)
                canvas.create_line(*tail, x, y, fill="#dc2626", width=2,
                                   arrow="last", tags=("member_load",))
            canvas.create_line(*tails[0], *tails[-1], fill="#dc2626", tags=("member_load",))
            nx, ny = -(by - ay) / screen_length, (bx - ax) / screen_length
            if nx * -ux + ny * uy < 0:
                nx, ny = -nx, -ny
            load_label(sx - ux * arrow_length, sy + uy * arrow_length, nx, ny,
                       f"{label} {self.project['units']['force']}/{self.project['units']['length']}",
                       "member_load")

    def set_result(self, result, field="Structure", analysis="", loads=None, filled=False):
        self.result = result
        self.result_field = field
        self.result_analysis = analysis
        self.result_loads = loads
        self.result_filled = filled
        self.refresh()

    def _draw_result(self, node_map):
        canvas = self.widget
        field = self.result_field
        units = self.project["units"]
        unit = {
            "Structure": units["length"],
            "Loads": f"{units['force']}, {units['force']}/{units['length']}, {units['force']} {units['length']}",
            "Reactions": f"{units['force']}, {units['force']} {units['length']}",
            "Displacements": "mm",
            "Axial force": units["force"],
            "Shear force": units["force"],
            "Bending moment": f"{units['force']} {units['length']}",
        }[field]
        canvas.create_text(12, 12, anchor="nw",
                           text=f"{self.result_analysis}\n{field} ({unit})",
                           fill="#1d4ed8", tags=("result_title",))
        if field == "Structure":
            return
        if field == "Loads":
            self._draw_loads(node_map, self.result_loads)
            return
        if field == "Reactions":
            for row in self.result["reactions"]:
                node = node_map[row["node_id"]]
                x, y = self.world_to_screen(node["x"], node["y"])
                magnitude = math.hypot(row["fx"], row["fy"])
                if magnitude:
                    ux, uy = row["fx"] / magnitude, -row["fy"] / magnitude
                    canvas.create_line(x, y, x + ux * 40, y + uy * 40,
                                       fill="#16a34a", width=2, arrow="last", tags=("result",))
                canvas.create_text(x + 10, y + 25, anchor="nw", fill="#15803d",
                                   text=f"Fx {row['fx']:.3g}, Fy {row['fy']:.3g} {units['force']}\nMz {row['mz']:.3g} {units['force']} {units['length']}",
                                   tags=("result",))
            return
        key = {"Axial force": "axial", "Shear force": "shear",
               "Bending moment": "moment", "Displacements": "deflection"}[field]
        members = {row["element_id"]: row for row in self.result["members"]}
        maximum = max((abs(station[key]) for member in members.values()
                       for station in member["stations"]), default=0)
        displacements = {row["node_id"]: row for row in self.result["displacements"]}
        if field == "Displacements":
            maximum = max(maximum, max((math.hypot(row["ux"], row["uy"])
                                        for row in displacements.values()), default=0))
        if maximum == 0:
            canvas.create_text(12, 42, anchor="nw", text=f"{field}: zero ({unit})",
                               fill="#2563eb", tags=("result",))
            return
        scale = 60 / maximum
        for element in self.project["elements"]:
            member = members.get(element["id"])
            if not member or not member["length"]:
                continue
            a, b = node_map[element["node_i"]], node_map[element["node_j"]]
            # anaStruct orders non-vertical members from left to right.
            if b["x"] < a["x"]:
                a, b = b, a
            ax, ay = self.world_to_screen(a["x"], a["y"])
            bx, by = self.world_to_screen(b["x"], b["y"])
            length = math.hypot(bx - ax, by - ay)
            if not length:
                continue
            nx, ny = -(by - ay) / length, (bx - ax) / length
            points = []
            start_displacement = displacements.get(a["id"], {"ux": 0, "uy": 0})
            end_displacement = displacements.get(b["id"], {"ux": 0, "uy": 0})
            first = member["stations"][0][key]
            last = member["stations"][-1][key]
            for station in member["stations"]:
                t = station["x"] / member["length"]
                value = station[key]
                diagram_value = -value if field == "Bending moment" else value
                dx = dy = 0
                if field == "Displacements":
                    value -= first * (1 - t) + last * t
                    dx = (start_displacement["ux"] * (1 - t) + end_displacement["ux"] * t) * scale
                    dy = -(start_displacement["uy"] * (1 - t) + end_displacement["uy"] * t) * scale
                    diagram_value = value
                points.extend((ax + t * (bx - ax) + dx + nx * diagram_value * scale,
                               ay + t * (by - ay) + dy + ny * diagram_value * scale))
            if len(points) >= 4:
                if self.result_filled and field != "Displacements":
                    fill = canvas.create_polygon(ax, ay, *points, bx, by, fill="#bfdbfe",
                                                 outline="", tags=("result", "result_fill"))
                    canvas.tag_lower(fill, "element")
                canvas.create_line(*points, fill="#2563eb", width=2, tags=("result",))
                if field != "Displacements":
                    canvas.create_line(ax, ay, *points[:2], fill="#60a5fa", tags=("result",))
                    canvas.create_line(bx, by, *points[-2:], fill="#60a5fa", tags=("result",))
            extreme = max(member["stations"], key=lambda station: abs(station[key]))
            t = extreme["x"] / member["length"]
            label_value = (extreme[key] * (1000 if units["length"] == "m" else 1)
                           if field == "Displacements" else extreme[key])
            diagram_extreme = (-extreme[key] if field == "Bending moment" else extreme[key])
            canvas.create_text(ax + t * (bx - ax) + nx * diagram_extreme * scale,
                               ay + t * (by - ay) + ny * diagram_extreme * scale,
                               text=f"{label_value:.3g}", anchor="sw", fill="#1d4ed8", tags=("result",))

    def _left_press(self, event):
        self._box_start = (event.x, event.y)
        self._gesture_start = (event.x, event.y)

    def _left_drag(self, event):
        if self._box_start:
            if hasattr(self.widget, "delete"):
                self.widget.delete("box")
            sx1, sy1 = self._box_start
            self.widget.create_rectangle(sx1, sy1, event.x, event.y,
                                         outline="#9a4a06", dash=(4, 2), tag="box")

    def _left_release(self, event):
        if self._box_start:
            sx1, sy1 = self._box_start
            if math.hypot(event.x - sx1, event.y - sy1) > 4:
                self.select_box(sx1, sy1, event.x, event.y,
                                add=bool(event.state & 0x0005))
            else:
                self.select_at(event.x, event.y, add=bool(event.state & 0x0005))
        self._box_start = None

    def _pan_press(self, event):
        self._gesture_start = (event.x, event.y)

    def _pan_drag(self, event):
        if self._gesture_start:
            old_x, old_y = self._gesture_start
            self.pan(event.x - old_x, event.y - old_y)
            self._gesture_start = (event.x, event.y)

    def _mouse_wheel(self, event):
        factor = 1.1 if getattr(event, "delta", 0) > 0 else 1 / 1.1
        self.zoom(factor, event.x, event.y)


# Short aliases for direct use.
CanvasViewport = Viewport
CanvasController = GraphicalCanvas
CanvasView = GraphicalCanvas
