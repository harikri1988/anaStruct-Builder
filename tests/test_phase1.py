import json

import pytest

from anastruct_builder.formula import FormulaError, evaluate_formula
from anastruct_builder.project_io import ProjectFileError, open_project, save_project
from anastruct_builder.project_shell import ProjectShell


@pytest.mark.parametrize("text, expected", [
    ("6000+770", 6770),
    ("=6000+770", 6770),
    ("(6000+770)/10", 677),
    ("12 * (3 + 2)", 60),
    ("12--3", 15),
    ("--12", 12),
    ("1.5+2.25", 3.75),
    ("  20 / 4 / 2  ", 2.5),
])
def test_formula_success(text, expected):
    assert evaluate_formula(text) == expected


@pytest.mark.parametrize("text", [
    "", "1**2", "2^3", "math.sqrt(4)", "1/0", "(1+2", "1+",
    "__import__('os')", "nan", "1e309",
])
def test_formula_rejects_unsafe_or_invalid_input(text):
    with pytest.raises(FormulaError):
        evaluate_formula(text)


def test_project_save_open_round_trip(project, tmp_path):
    path = tmp_path / "project.json"
    save_project(project, path)
    assert open_project(path) == project
    assert json.loads(path.read_text(encoding="utf-8")) == project


def test_project_file_rejects_invalid_project(project, tmp_path):
    project["nodes"].clear()
    project["nodes"].append({"id": 1, "x": 0, "y": 0})
    project["nodes"].append({"id": 2, "x": 0, "y": 0})
    path = tmp_path / "invalid.json"
    with pytest.raises(ProjectFileError):
        save_project(project, path)


def test_phase1_shell_formula_edit_and_history(project):
    shell = ProjectShell(project)
    shell.set_cell("nodes", 2, "x", "=6000+770")
    assert shell.project["nodes"][1]["x"] == 6770
    shell.undo()
    assert shell.project == project
    shell.redo()
    assert shell.project["nodes"][1]["x"] == 6770
