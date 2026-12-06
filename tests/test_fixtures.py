import json
import math
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from anastruct_builder.solver import RESULTS_SCHEMA, SolverError, generate_script, solve, validate_results
from anastruct_builder import solver
from anastruct_builder.validation import validate
from conftest import assert_results_close

FIXTURES = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures"


def read_fixture(name, kind):
    return json.loads((FIXTURES / f"{name}.{kind}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["f1", "f2", "f3", "f4"])
def test_fixtures_and_solver(name):
    project = read_fixture(name, "project")
    expected = read_fixture(name, "results")
    Draft202012Validator.check_schema(RESULTS_SCHEMA)
    assert validate(project) == []
    assert validate_results(project, expected) == []
    actual = solve(project)
    assert actual["engine"] == "anaStruct 1.6.2; mesh=201"
    assert_results_close(actual["combinations"], expected["combinations"])
    assert validate_results(project, actual) == []


def test_modified_project_is_solved_and_invalid_project_is_rejected():
    project = read_fixture("f2", "project")
    project["nodes"][1]["x"] = 6.0
    assert_results_close(solve(project)["combinations"], read_fixture("f2", "results")["combinations"])
    project["nodes"][1]["x"] = 7
    result = solve(project)
    assert result["combinations"][0]["members"][0]["length"] == 7
    project["nodes"][1]["x"] = 0
    with pytest.raises(SolverError, match="Invalid project"):
        solve(project)


def test_results_detect_staleness_and_invalid_extrema():
    project = read_fixture("f2", "project")
    results = read_fixture("f2", "results")
    results["project_sha256"] = "0" * 64
    results["combinations"][0]["members"][0]["extrema"]["moment"]["min"]["value"] = 0
    results["combinations"][0]["members"][0]["length"] = 7
    errors = validate_results(project, results)
    assert any("hash" in error for error in errors)
    assert any("moment min" in error for error in errors)
    assert any("length does not match" in error for error in errors)


def test_solver_rejects_an_unsupported_engine(monkeypatch):
    monkeypatch.setattr(solver, "version", lambda _name: "1.6.1")
    with pytest.raises(SolverError, match=r"1\.6\.2 is required; found 1\.6\.1"):
        solver._solve_project(read_fixture("f2", "project"))


def test_generated_script_solves_project(tmp_path):
    project = read_fixture("f2", "project")
    script = generate_script(project)
    path = tmp_path / "replay.py"
    path.write_text(script, encoding="utf-8")
    process = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, check=True)
    assert json.loads(process.stdout) == solve(project)
    assert "does not analyze" in script
    assert "anastruct_builder" not in script


def test_generated_script_runs_outside_project_with_converted_units(tmp_path):
    from anastruct_builder.units import convert_project_units

    project = convert_project_units(read_fixture("f3", "project"), "mm", "N")
    path = tmp_path / "standalone.py"
    path.write_text(generate_script(project), encoding="utf-8")
    process = subprocess.run([sys.executable, str(path)], cwd=tmp_path,
                             capture_output=True, text=True, check=True)
    assert_results_close(json.loads(process.stdout), solve(project))


def test_f2_uniform_beam_hand_calculation():
    result = solve(read_fixture("f2", "project"))["combinations"][0]
    member = result["members"][0]
    length, load_intensity, ei = 6, 10, 20000
    assert result["reactions"][0]["fy"] == pytest.approx(load_intensity * length / 2, rel=0.001)
    assert result["reactions"][1]["fy"] == pytest.approx(load_intensity * length / 2, rel=0.001)
    assert member["extrema"]["moment"]["min"]["value"] == pytest.approx(-load_intensity * length**2 / 8, rel=0.001)
    assert member["extrema"]["deflection"]["max"]["value"] == pytest.approx(
        5 * load_intensity * length**4 / (384 * ei), rel=0.001)


def test_same_case_member_loads_are_combined_and_generated_solver_matches(tmp_path):
    project = read_fixture("f2", "project")
    project["member_loads"].extend([
        {"id": 2, "case_id": 1, "element_id": 1, "direction": "global_y", "value": -5},
        {"id": 3, "case_id": 1, "element_id": 1, "direction": "global_x", "value": 4},
    ])
    results = solve(project)
    reactions = results["load_cases"][0]["reactions"]
    assert [row["fy"] for row in reactions] == pytest.approx([45, 45])
    assert sum(row["fx"] for row in reactions) == pytest.approx(-24)
    path = tmp_path / "combined.py"
    path.write_text(generate_script(project), encoding="utf-8")
    process = subprocess.run([sys.executable, str(path)], cwd=tmp_path,
                             capture_output=True, text=True, check=True)
    assert_results_close(json.loads(process.stdout), results)

    project["member_loads"] = [
        {"id": 1, "case_id": 1, "element_id": 1, "direction": "global_y", "value": -10},
        {"id": 2, "case_id": 1, "element_id": 1, "direction": "global_y", "value": 10},
    ]
    reactions = solve(project)["load_cases"][0]["reactions"]
    assert all(row["fy"] == 0 for row in reactions)


def test_f3_spring_cantilever_hand_calculation():
    result = solve(read_fixture("f3", "project"))["combinations"][0]
    load_value, length, ei, stiffness = 10, 4, 20000, 10000
    assert result["reactions"][0]["fy"] == pytest.approx(load_value, rel=0.001)
    assert result["reactions"][0]["mz"] == pytest.approx(load_value * length, rel=0.001)
    assert result["displacements"][0]["rotation"] == pytest.approx(load_value * length / stiffness, rel=0.001)
    tip = load_value * length**3 / (3 * ei) + load_value * length**2 / stiffness
    assert result["displacements"][1]["uy"] == pytest.approx(-tip, rel=0.001)


def test_f4_run_flags_and_factored_reactions():
    result = solve(read_fixture("f4", "project"))
    assert [row["combination_id"] for row in result["combinations"]] == [1, 3]
    assert [row["fy"] for row in result["combinations"][0]["reactions"]] == pytest.approx([45, 45])
    assert [row["fy"] for row in result["combinations"][1]["reactions"]] == pytest.approx([30, 30])


@pytest.mark.parametrize("name", ["f1", "f2", "f3", "f4"])
def test_force_and_moment_equilibrium(name):
    project = read_fixture(name, "project")
    nodes = {node["id"]: node for node in project["nodes"]}
    elements = {element["id"]: element for element in project["elements"]}
    for result in solve(project)["combinations"]:
        combination = next(c for c in project["combinations"] if c["id"] == result["combination_id"])
        factors = {factor["case_id"]: factor["factor"] for factor in combination["factors"]}
        fx = fy = moment = 0.0
        for load in project["member_loads"]:
            element = elements[load["element_id"]]
            start, end = nodes[element["node_i"]], nodes[element["node_j"]]
            dx, dy = end["x"] - start["x"], end["y"] - start["y"]
            length = math.hypot(dx, dy)
            magnitude = load["value"] * length * factors.get(load["case_id"], 0)
            x = magnitude if load["direction"] == "global_x" else -magnitude * dy / length if load["direction"] == "local_y" else 0
            y = magnitude if load["direction"] == "global_y" else magnitude * dx / length if load["direction"] == "local_y" else 0
            fx += x
            fy += y
            moment += (start["x"] + end["x"]) * y / 2 - (start["y"] + end["y"]) * x / 2
        for load in project["nodal_loads"]:
            node, factor = nodes[load["node_id"]], factors.get(load["case_id"], 0)
            fx += load["fx"] * factor
            fy += load["fy"] * factor
            moment += (node["x"] * load["fy"] - node["y"] * load["fx"] + load["mz"]) * factor
        for reaction in result["reactions"]:
            node = nodes[reaction["node_id"]]
            fx += reaction["fx"]
            fy += reaction["fy"]
            moment += node["x"] * reaction["fy"] - node["y"] * reaction["fx"] + reaction["mz"]
        assert fx == pytest.approx(0, abs=1e-4)
        assert fy == pytest.approx(0, abs=1e-4)
        assert moment == pytest.approx(0, abs=1e-4)
