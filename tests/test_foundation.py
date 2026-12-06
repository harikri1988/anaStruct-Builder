from copy import deepcopy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from anastruct_builder.commands import CommandError, ProjectHistory
from anastruct_builder.validation import SCHEMA, validate


def test_schema_and_references(project):
    Draft202012Validator.check_schema(SCHEMA)
    assert validate(project) == []
    project["elements"][0]["node_j"] = 99
    assert any("unknown nodes" in error for error in validate(project))


def test_extracted_f1_validates():
    path = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures" / "f1.project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    assert validate(project) == []
    assert len(project["nodes"]) == 9
    assert len(project["elements"]) == 8
    assert len(project["combinations"]) == 4
    assert project["supports"][1]["x"] == "free"
    assert project["supports"][1]["y"] == "fixed"
    assert project["supports"][1]["rotation"] == "spring"


def test_invalid_numbers_and_spring(project):
    project["nodes"][0]["x"] = float("nan")
    project["supports"].append({"id": 1, "node_id": 1, "x": "fixed", "y": "fixed",
                                "rotation": "spring", "rotation_stiffness": None})
    assert validate(project)


@pytest.mark.parametrize("command", [
    {"type": "add", "collection": "nodes", "item": {"id": 3, "x": 3, "y": 0}},
    {"type": "replace", "collection": "nodes", "id": 2, "item": {"id": 2, "x": 4, "y": 0}},
    {"type": "delete", "collection": "elements", "id": 1},
    {"type": "move_nodes", "ids": [2], "dx": 1.5, "dy": 1},
])
def test_commands_undo_redo(project, command):
    history = ProjectHistory(project)
    history.execute(command)
    changed = history.project
    assert changed != project
    history.undo()
    assert history.project == project
    history.redo()
    assert history.project == changed


def test_failed_edits_are_atomic_and_new_edit_discards_redo(project):
    history = ProjectHistory(project)
    with pytest.raises(CommandError):
        history.execute({"type": "delete", "collection": "nodes", "id": 1})
    assert history.project == project
    history.execute({"type": "move_nodes", "ids": [2], "dx": 1, "dy": 0})
    history.undo()
    history.execute({"type": "move_nodes", "ids": [2], "dx": 2, "dy": 0})
    with pytest.raises(CommandError):
        history.redo()
    copy = deepcopy(history.project)
    copy["nodes"].clear()
    assert len(history.project["nodes"]) == 2
