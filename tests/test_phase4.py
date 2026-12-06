import math

import pytest

from anastruct_builder.canvas import (
    GraphicalCanvas,
    ReplicatePreview,
    SelectionManager,
    Viewport,
    snap_point,
    snap_direction,
    simplify_stroke,
    ordered_endpoints,
    support_radial_direction,
)
from anastruct_builder.commands import ProjectHistory
from anastruct_builder.solver import SolverError, solve


def test_viewport_pan_zoom_and_world_coordinates():
    viewport = Viewport(scale=40, offset_x=100, offset_y=300)
    assert viewport.world_to_screen(2, 3) == (180, 180)
    assert viewport.screen_to_world(180, 180) == pytest.approx((2, 3))
    viewport.zoom(2, anchor_x=180, anchor_y=180)
    assert viewport.screen_to_world(180, 180) == pytest.approx((2, 3))
    viewport.pan(25, -10)
    assert viewport.world_to_screen(2, 3)[0] == pytest.approx(
        viewport.offset_x + 2 * viewport.scale
    )


def test_grid_snapping_and_selection_box():
    assert snap_point(0.24, -0.26) == (0.25, -0.25)
    project = {
        "nodes": [
            {"id": 1, "x": 0, "y": 0},
            {"id": 2, "x": 1.5, "y": 0},
            {"id": 3, "x": 3, "y": 2},
        ]
    }
    selection = SelectionManager()
    selected = selection.select_nodes_in_box(project, -0.1, -0.1, 1.6, 0.1)
    assert selected == {1, 2}
    selection.toggle_node(3)
    assert selection.nodes == {1, 2, 3}
    selection.clear_selection()
    assert not selection.nodes


def test_replicate_preview_is_a_ghost_and_does_not_mutate(project):
    canvas = GraphicalCanvas(history=ProjectHistory(project), project=project)
    canvas.selection.nodes = {1, 2}
    preview = canvas.preview_replicate(1.5, 0, 3)
    assert isinstance(preview, ReplicatePreview)
    assert preview.ghost_nodes() == [
        {"id": 1, "copy": 1, "x": 1.5, "y": 0},
        {"id": 2, "copy": 1, "x": 3.5, "y": 0},
        {"id": 1, "copy": 2, "x": 3.0, "y": 0},
        {"id": 2, "copy": 2, "x": 5.0, "y": 0},
        {"id": 1, "copy": 3, "x": 4.5, "y": 0},
        {"id": 2, "copy": 3, "x": 6.5, "y": 0},
    ]
    assert canvas.project == project


def test_canvas_replication_executes_one_c4_command(project):
    history = ProjectHistory(project)
    canvas = GraphicalCanvas(history=history)
    canvas.selection.nodes = {2}
    command = canvas.replicate_selected(
        1.5, 0, 1, include_elements=True,
        copy_supports=False, copy_loads=False,
    )
    assert command["copies"] == 1
    assert canvas.project["nodes"][-1] == {"id": 3, "x": 3.5, "y": 0}
    history.undo()
    assert history.project == project


def test_sketch_creates_unassigned_elements_as_one_undoable_edit(project):
    project["elements"] = []
    project["sections"] = []
    history = ProjectHistory(project)
    canvas = GraphicalCanvas(history=history, grid=0.5)
    stroke = [(0, 0), (20, 1), (40, 0), (40, -40)]
    assert simplify_stroke(stroke) == [(0, 0), (40, 0), (40, -40)]
    assert canvas.draw_polyline([(0, 0), (2, 0), (2, 2)]) == [1, 2, 3]
    assert [row["section_id"] for row in history.project["elements"]] == [None, None]
    with pytest.raises(SolverError, match="Assign sections"):
        solve(history.project)
    history.undo()
    assert history.project == project


def test_freehand_crossing_splits_existing_member_and_copies_member_load(project):
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    project["member_loads"] = [{
        "id": 1, "case_id": 1, "element_id": 1, "direction": "global_y", "value": -2,
    }]
    history = ProjectHistory(project)
    canvas = GraphicalCanvas(history=history, project=project)
    canvas.draw_polyline([(1, 1), (1, -1)])
    result = history.project
    crossing = next(node for node in result["nodes"]
                    if node["x"] == 1 and node["y"] == 0)
    assert sum(crossing["id"] in (e["node_i"], e["node_j"])
               for e in result["elements"]) == 4
    assert len(result["member_loads"]) == 2
    assert [load["value"] for load in result["member_loads"]] == [-2, -2]


def test_node_tool_splits_loaded_member_and_renumbers_references(project):
    project["elements"][0].update(release_i=True, release_j=True)
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    project["member_loads"] = [
        {"id": 1, "case_id": 1, "element_id": 1, "direction": "local_y", "value": -2}
    ]
    project["supports"] = [
        {"id": 1, "node_id": 2, "x": "fixed", "y": "fixed",
         "rotation": "free", "rotation_stiffness": None}
    ]
    history = ProjectHistory(project)
    canvas = GraphicalCanvas(history=history)
    node = canvas.draw_node(1, 0.1)
    result = history.project
    assert node == {"id": 2, "x": 1, "y": 0}
    assert [(e["id"], e["node_i"], e["node_j"], e["release_i"], e["release_j"])
            for e in result["elements"]] == [
                (1, 1, 2, True, False), (2, 2, 3, False, True)]
    assert [load["element_id"] for load in result["member_loads"]] == [1, 2]
    assert result["supports"][0]["node_id"] == 3
    history.undo()
    assert history.project == project


def test_released_member_ends_draw_hinge_symbols_inside_member(project):
    class RecordingCanvas:
        def __init__(self):
            self.ovals = []

        def delete(self, *_):
            pass

        def winfo_width(self):
            return 500

        def winfo_height(self):
            return 300

        def create_line(self, *_args, **_kwargs):
            pass

        def create_text(self, *_args, **_kwargs):
            pass

        def create_oval(self, *args, **kwargs):
            self.ovals.append((args, kwargs))

    project["elements"][0].update(release_i=True, release_j=True)
    canvas = GraphicalCanvas(project=project, grid=0)
    canvas.widget = RecordingCanvas()
    canvas.refresh()

    markers = [(coords, options) for coords, options in canvas.widget.ovals
               if "element_release" in options.get("tags", ())]
    assert [options["tags"][-1] for _, options in markers] == [
        "element_release_1_i", "element_release_1_j",
    ]
    assert [((coords[0] + coords[2]) / 2, (coords[1] + coords[3]) / 2)
            for coords, _ in markers] == [(12, 0), (68, 0)]


def test_first_drawn_node_uses_origin_and_directions_snap(project):
    project["nodes"] = []
    project["elements"] = []
    canvas = GraphicalCanvas(history=ProjectHistory(project))
    assert canvas.draw_node(8, 4) == {"id": 1, "x": 0, "y": 0}
    assert snap_direction((0, 0), (10, 0.1))[1] == 0
    end = snap_direction((0, 0), (10, 1))
    assert math.degrees(math.atan2(end[1], end[0])) == pytest.approx(5)


@pytest.mark.parametrize("angle, expected", [
    (5, 0), (5.01, 5), (13, 15), (74.99, 75), (75, 90),
    (105, 90), (105.01, 105), (175, 180), (-5, 0),
    (-75, -90), (-105, -90), (-175, 180),
])
def test_freehand_direction_snap_thresholds_and_length(angle, expected):
    start = (3, -2)
    radians = math.radians(angle)
    end = (start[0] + 10 * math.cos(radians), start[1] + 10 * math.sin(radians))
    snapped = snap_direction(start, end, horizontal_tolerance=5, vertical_tolerance=15)
    dx, dy = snapped[0] - start[0], snapped[1] - start[1]
    assert math.hypot(dx, dy) == pytest.approx(10)
    assert math.degrees(math.atan2(dy, dx)) == pytest.approx(expected)


def test_stroke_crossing_preserves_off_grid_intersection(project):
    history = ProjectHistory(project)
    canvas = GraphicalCanvas(history=history, grid=0.5)
    canvas.draw_polyline([(0.5, 1), (1, -1)])
    result = history.project
    crossing = next(n for n in result["nodes"] if n["x"] == pytest.approx(0.75) and n["y"] == 0)
    assert sum(crossing["id"] in (e["node_i"], e["node_j"])
               for e in result["elements"]) == 4


@pytest.mark.parametrize("angle, reverse", [
    (0, False), (30, False), (30.01, False), (59.99, False),
    (60, True), (60.01, True), (90, True),
])
def test_draw_order_thresholds_preserve_endpoint_coordinates(angle, reverse):
    import math
    left = (0, 2)
    right = (math.cos(math.radians(angle)), 2 - math.sin(math.radians(angle)))
    expected = (right, left) if reverse else (left, right)
    assert ordered_endpoints(left, right) == expected
    assert ordered_endpoints(right, left) == expected


def test_fixed_support_axis_uses_length_weighted_member_centroid(project):
    project["nodes"].append({"id": 3, "x": 0, "y": 1})
    project["elements"].append({
        "id": 2, "node_i": 1, "node_j": 3, "section_id": 1,
        "beta_deg": 0, "release_i": False, "release_j": False,
    })
    dx, dy = support_radial_direction(project, 1)
    assert dx == pytest.approx(4 / math.sqrt(17))
    assert dy == pytest.approx(1 / math.sqrt(17))


def test_fixed_support_axis_has_stable_fallback_for_symmetric_members(project):
    project["nodes"].append({"id": 3, "x": -2, "y": 0})
    project["elements"].append({
        "id": 2, "node_i": 1, "node_j": 3, "section_id": 1,
        "beta_deg": 0, "release_i": False, "release_j": False,
    })
    assert support_radial_direction(project, 1) == pytest.approx((1, 0))


def test_ignored_crossing_adds_only_endpoints_and_keeps_existing_member(project):
    history = ProjectHistory(project)
    canvas = GraphicalCanvas(history=history)
    assert any(canvas.stroke_crossings([(1, 1), (1, -1)]))
    canvas.draw_polyline([(1, 1), (1, -1)], connect_crossings=False, ordered=True)
    result = history.project
    assert len(result["nodes"]) == 4
    assert len(result["elements"]) == 2
    nodes = {n["id"]: n for n in result["nodes"]}
    old, new = result["elements"]
    assert [(nodes[old[key]]["x"], nodes[old[key]]["y"]) for key in ("node_i", "node_j")] == [
        (0, 0), (2, 0)]
    assert nodes[new["node_i"]]["y"] == -1
    assert nodes[new["node_j"]]["y"] == 1
    history.undo()
    assert history.project == project
