import csv
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from anastruct_builder.python_export import generate_python_script
from anastruct_builder.units import convert_project_units


FIXTURES = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures"


@pytest.mark.parametrize(("length_unit", "force_unit", "expected_reaction", "script_name"), [
    ("m", "kN", 30, "frame (1).v2.py"),
    ("mm", "N", 30000, "standalone.py"),
])
def test_generated_analysis_script_runs_and_saves_reference_outputs(
        tmp_path, length_unit, force_unit, expected_reaction, script_name):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    project = convert_project_units(project, length_unit, force_unit)
    script_path = tmp_path / script_name
    script = generate_python_script(project)
    compile(script, str(script_path), "exec")
    assert "anastruct_builder" not in script
    assert "MESH" not in script
    script_path.write_text(script, encoding="utf-8")

    environment = os.environ.copy()
    environment["MPLBACKEND"] = "Agg"
    completed = subprocess.run(
        [sys.executable, str(script_path)],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    results = tmp_path / f"Results - {script_path.stem}"
    assert (results / "Geometry.png").is_file()
    assert (results / "Fx - LC 1.png").is_file()
    assert (results / "Fx - COMB 1.png").is_file()
    for file_name in ("Reactions.txt", "Displacements.txt", "Forces.txt", "MaxForces.txt"):
        with (results / file_name).open(encoding="utf-8", newline="") as output:
            rows = list(csv.reader(output, delimiter="\t"))
        assert len(rows) > 1
        assert len(rows[0]) > 1
        if file_name == "Reactions.txt":
            assert all(float(row[5]) == pytest.approx(expected_reaction) for row in rows[1:])


def test_exported_load_diagrams_show_factored_loads(tmp_path, monkeypatch):
    import matplotlib
    matplotlib.use("Agg")
    from anastruct import SystemElements

    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    project["load_cases"].extend([{"id": 2, "name": "Point"}, {"id": 3, "name": "Horizontal"}])
    project["member_loads"].extend([
        {"id": 2, "case_id": 2, "element_id": 1, "direction": "global_y", "value": -2},
        {"id": 3, "case_id": 3, "element_id": 1, "direction": "global_x", "value": 4},
    ])
    project["nodal_loads"] = [
        {"id": 1, "case_id": 2, "node_id": 2, "fx": 3, "fy": -4, "mz": 5},
    ]
    project["combinations"] = [
        {"id": 101, "name": "Factored", "run": True, "factors": [
            {"case_id": 1, "factor": 1.2}, {"case_id": 2, "factor": 1.5},
        ]},
        {"id": 102, "name": "Mixed", "run": True, "factors": [
            {"case_id": 1, "factor": 1}, {"case_id": 3, "factor": 1},
        ]},
        {"id": 103, "name": "Cancellation", "run": True, "factors": [
            {"case_id": 1, "factor": 1}, {"case_id": 2, "factor": -5},
        ]},
    ]
    script_path = tmp_path / "standalone.py"
    script_path.write_text(generate_python_script(project), encoding="utf-8")
    plots = []
    show_structure = SystemElements.show_structure

    def capture_structure(model, *args, **kwargs):
        fig = show_structure(model, *args, **kwargs)
        plots.append((
            dict(model.loads_q), dict(model.loads_point), dict(model.loads_moment),
            [text.get_text() for axis in fig.axes for text in axis.texts],
        ))
        return fig

    monkeypatch.setattr(SystemElements, "show_structure", capture_structure)
    script_globals = runpy.run_path(str(script_path))
    geometry, lc1, lc2, lc3, factored, mixed, cancellation = plots

    assert not geometry[0]
    assert lc1[0][1][0][0] == pytest.approx(-10)
    assert any(text.startswith("q=") for text in lc1[3])
    assert lc2[1][2] == pytest.approx((3, 4))
    assert lc2[2][2] == pytest.approx(5)
    assert any(text.startswith("F=") for text in lc2[3])
    assert any(text.startswith("T=") for text in lc2[3])
    assert lc3[0][1][0][1] == pytest.approx(-4)
    assert factored[0][1][0][0] == pytest.approx(-15)
    assert factored[1][2] == pytest.approx((4.5, 6))
    assert factored[2][2] == pytest.approx(7.5)
    assert any(text.startswith("q=") for text in factored[3])
    assert mixed[0][1][0] == pytest.approx((-10, -4))
    assert not cancellation[0]
    assert cancellation[1][2] == pytest.approx((-15, -20))
    assert cancellation[2][2] == pytest.approx(-25)
    results = tmp_path / f"Results - {script_path.stem}"
    assert all((results / f"Loads - {code}.png").is_file() for code in (
        "LC 1", "LC 2", "LC 3", "COMB 101", "COMB 102", "COMB 103",
    ))

    system = SystemElements()
    system.add_element([[0, 0], [3, 4]])
    local_case = SystemElements()
    local_case.add_element([[0, 0], [3, 4]])
    local_case.q_load(q=-5, element_id=1, direction="element")
    global_case = SystemElements()
    global_case.add_element([[0, 0], [3, 4]])
    global_case.q_load(q=-2, element_id=1, direction="y")
    plot_model = script_globals["LoadPlotModel"](
        system, {"local": local_case, "global": global_case, "combination": system}
    )
    assert plot_model.loads_q[1][0] == pytest.approx((-5, -4))


def test_exported_script_combines_loads_on_the_same_member_and_node(tmp_path):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    project["member_loads"].append(
        {"id": 2, "case_id": 1, "element_id": 1, "direction": "global_y", "value": -10})
    project["nodal_loads"] = [
        {"id": 1, "case_id": 1, "node_id": 1, "fx": 0, "fy": -5, "mz": 0},
        {"id": 2, "case_id": 1, "node_id": 1, "fx": 0, "fy": -5, "mz": 0},
    ]
    script_path = tmp_path / "combined.py"
    script_path.write_text(generate_python_script(project), encoding="utf-8")
    environment = os.environ.copy()
    environment["MPLBACKEND"] = "Agg"
    result = subprocess.run([sys.executable, str(script_path)], cwd=tmp_path,
                            env=environment, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    with (tmp_path / "Results - combined" / "Reactions.txt").open(
            encoding="utf-8", newline="") as output:
        rows = list(csv.reader(output, delimiter="\t"))
    assert sorted(float(row[5]) for row in rows[1:]) == pytest.approx([60, 60, 70, 70])


def test_exported_script_handles_cancelled_case_loads(tmp_path):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    project["member_loads"].append(
        {"id": 2, "case_id": 1, "element_id": 1, "direction": "global_y", "value": 10})
    script_path = tmp_path / "cancelled.py"
    script_path.write_text(generate_python_script(project), encoding="utf-8")
    environment = os.environ.copy()
    environment["MPLBACKEND"] = "Agg"
    result = subprocess.run([sys.executable, str(script_path)], cwd=tmp_path,
                            env=environment, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    with (tmp_path / "Results - cancelled" / "Reactions.txt").open(
            encoding="utf-8", newline="") as output:
        rows = list(csv.reader(output, delimiter="\t"))
    assert rows[1:] and all(float(row[5]) == 0 for row in rows[1:])
    assert (tmp_path / "Results - cancelled" / "Mz - LC 1.png").is_file()
