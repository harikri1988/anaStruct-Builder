from pathlib import Path
import json

import pytest

from anastruct_builder.integration import BuilderWorkflow, IntegrationError
from anastruct_builder.results import ResultsProcessor
from anastruct_builder.solver import validate_results


FIXTURES = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures"


def test_builder_workflow_solves_and_exports(tmp_path):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    workflow = BuilderWorkflow(project)

    results = workflow.solve()
    assert results["combinations"][0]["combination_id"] == 1
    csv_files = workflow.export_csv(tmp_path / "csv")
    assert csv_files
    report = workflow.export_report(tmp_path / "report.html")
    assert report.exists()
    assert "Combination 1" in report.read_text(encoding="utf-8")
    pdf_report = workflow.export_report(tmp_path / "report.pdf")
    assert pdf_report.read_bytes().startswith(b"%PDF-")


def test_builder_workflow_requires_solve_before_export(tmp_path):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    workflow = BuilderWorkflow(project)
    with pytest.raises(IntegrationError):
        workflow.export_csv(tmp_path)


def test_primary_load_cases_are_solved_independently():
    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    results = BuilderWorkflow(project).solve()
    assert validate_results(project, results) == []
    cases = results["load_cases"]
    assert {row["case_id"] for row in cases} == {case["id"] for case in project["load_cases"]}
    processor = ResultsProcessor(results)
    first, second = [processor.get_load_case(row["case_id"]) for row in cases]
    assert first["reactions"] != second["reactions"]
    assert processor.get_load_case(first["case_id"]) == first
    broken = dict(results, load_cases=cases[:-1])
    assert "results load cases do not match project load cases" in validate_results(project, broken)


def test_unloaded_case_has_zero_results_and_can_be_in_a_combination(tmp_path):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    project["load_cases"].append({"id": 2, "name": "Empty"})
    project["combinations"][0]["factors"].append({"case_id": 2, "factor": 1})
    workflow = BuilderWorkflow(project)
    results = workflow.solve()
    empty = ResultsProcessor(results).get_load_case(2)
    assert all(row["fy"] == pytest.approx(0, abs=1e-10) for row in empty["reactions"])
    assert results["combinations"][0]["reactions"][0]["fy"] == pytest.approx(30)
    workflow.export_csv(tmp_path)
    workflow.export_report(tmp_path / "report.html")
    assert (tmp_path / "case_2_reactions.csv").exists()
    assert "Load case 2" in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_project_units_convert_all_values_and_solver_results():
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    workflow = BuilderWorkflow(project)
    baseline = workflow.solve()
    workflow.execute({"type": "set_units", "units": {"length": "mm", "force": "N"}})
    converted = workflow.project
    assert converted["nodes"][1]["x"] == 6000
    assert converted["member_loads"][0]["value"] == -10
    assert converted["sections"][0]["area"] == pytest.approx(10000)
    assert converted["materials"][0]["elastic_modulus"] == pytest.approx(200000)
    new_results = workflow.solve()
    assert new_results["project_sha256"] != baseline["project_sha256"]
    assert new_results["combinations"][0]["reactions"][0]["fy"] == pytest.approx(30000)
    assert new_results["combinations"][0]["members"][0]["length"] == pytest.approx(6000)
    assert new_results["combinations"][0]["members"][0]["extrema"]["moment"]["min"]["value"] == pytest.approx(
        baseline["combinations"][0]["members"][0]["extrema"]["moment"]["min"]["value"] * 1e6)
