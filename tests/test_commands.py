from copy import deepcopy

import pytest

from anastruct_builder.commands import CommandError, ProjectHistory


def assert_round_trip(history, command):
    before = history.project
    history.execute(command)
    after = history.project
    assert before != after
    history.undo()
    assert history.project == before
    history.redo()
    assert history.project == after
    return after


def test_set_name_and_atomic_batch(project):
    history = ProjectHistory(project)
    assert_round_trip(history, {"type": "set_name", "name": "Renamed"})
    after = assert_round_trip(history, {"type": "batch", "commands": [
        {"type": "delete", "collection": "nodes", "id": 1},
        {"type": "delete", "collection": "elements", "id": 1},
    ]})
    assert len(after["nodes"]) == 1
    assert not after["elements"]
    before = history.project
    with pytest.raises(CommandError):
        history.execute({"type": "batch", "commands": [
            {"type": "set_name", "name": "not applied"},
            {"type": "delete", "collection": "nodes", "id": 99},
        ]})
    assert history.project == before


def test_replicate_connected_elements_supports_and_loads(project):
    project["supports"] = [{"id": 1, "node_id": 1, "x": "fixed", "y": "fixed",
                            "rotation": "free", "rotation_stiffness": None}]
    project["load_cases"] = [{"id": 1, "name": "case"}]
    project["nodal_loads"] = [{"id": 1, "node_id": 1, "case_id": 1, "fx": 0, "fy": -2, "mz": 0}]
    project["member_loads"] = [{"id": 1, "element_id": 1, "case_id": 1,
                                "direction": "global_y", "value": -1}]
    command = {"type": "replicate", "ids": [2, 1], "dx": 0, "dy": 3, "copies": 3,
               "include_elements": True, "copy_supports": True, "copy_loads": True}
    after = assert_round_trip(ProjectHistory(project), command)
    assert [(n["id"], n["x"], n["y"]) for n in after["nodes"][2:]] == [
        (3, 0, 3), (4, 2, 3), (5, 0, 6), (6, 2, 6), (7, 0, 9), (8, 2, 9)]
    assert [(e["node_i"], e["node_j"]) for e in after["elements"][1:]] == [(3, 4), (5, 6), (7, 8)]
    assert [s["node_id"] for s in after["supports"]] == [1, 3, 5, 7]
    assert [n["node_id"] for n in after["nodal_loads"]] == [1, 3, 5, 7]
    assert [m["element_id"] for m in after["member_loads"]] == [1, 2, 3, 4]


def test_replicate_one_node_without_related_objects(project):
    command = {"type": "replicate", "ids": [2], "dx": 1.5, "dy": 0, "copies": 1,
               "include_elements": True, "copy_supports": False, "copy_loads": False}
    history = ProjectHistory(project)
    after = assert_round_trip(history, command)
    assert after["nodes"][-1] == {"id": 3, "x": 3.5, "y": 0}
    assert len(after["elements"]) == 1
    before = deepcopy(history.project)
    command["dx"] = 0
    with pytest.raises(CommandError):
        history.execute(command)
    assert history.project == before


def test_merge_nodes_removes_zero_length_members_and_renumbers(project):
    project["nodes"].append({"id": 3, "x": 4, "y": 0})
    project["elements"].append({
        "id": 2, "node_i": 2, "node_j": 3, "section_id": 1,
        "beta_deg": 0, "release_i": False, "release_j": False,
    })
    project["supports"] = [{
        "id": 1, "node_id": 2, "x": "fixed", "y": "fixed",
        "rotation": "free", "rotation_stiffness": None,
    }]
    history = ProjectHistory(project)
    merged = assert_round_trip(history, {
        "type": "merge_nodes", "target_id": 1, "source_id": 2,
    })
    assert [node["id"] for node in merged["nodes"]] == [1, 2]
    assert merged["elements"] == [{
        "id": 2, "node_i": 1, "node_j": 2, "section_id": 1,
        "beta_deg": 0, "release_i": False, "release_j": False,
    }]
    assert merged["supports"][0]["node_id"] == 1


def test_set_units_is_undoable_and_converts_project_values(project):
    history = ProjectHistory(project)
    converted = assert_round_trip(history, {
        "type": "set_units", "units": {"length": "mm", "force": "N"},
    })
    assert converted["nodes"][1]["x"] == 2000
    assert converted["sections"][0]["area"] == 10000
    assert converted["materials"][0]["elastic_modulus"] == 200000


def test_one_hundred_undo_redo_steps(project):
    history = ProjectHistory(project)
    for _ in range(100):
        history.execute({"type": "move_nodes", "ids": [2], "dx": 0.1, "dy": 0})
    changed = history.project
    for _ in range(100):
        history.undo()
    assert history.project == project
    for _ in range(100):
        history.redo()
    assert history.project == changed


@pytest.mark.parametrize("command", [
    {"type": "replicate", "ids": [1], "dx": 1, "dy": 0, "copies": 0,
     "include_elements": True, "copy_supports": False, "copy_loads": False},
    {"type": "replicate", "ids": [99], "dx": 1, "dy": 0, "copies": 1,
     "include_elements": True, "copy_supports": False, "copy_loads": False},
    {"type": "batch", "commands": [{"type": "batch", "commands": []}]},
    {"type": "add", "collection": "nodes", "item": []},
    {"type": "delete", "collection": "nodes", "id": True},
    {"type": "batch", "commands": [
        {"type": "add", "collection": "nodes", "item": {"id": 3}},
        {"type": "move_nodes", "ids": [3], "dx": 1, "dy": 0},
    ]},
])
def test_bad_commands_do_not_change_history(project, command):
    history = ProjectHistory(project)
    with pytest.raises(CommandError):
        history.execute(command)
    assert history.project == project
    with pytest.raises(CommandError):
        history.undo()
