import json
from pathlib import Path

import pytest

from scripts.create_fixtures import projects, solve_sample
from anastruct_builder.solver import validate_results
from conftest import assert_results_close

FIXTURES = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures"


@pytest.mark.parametrize("name", ["f1", "f2", "f3", "f4"])
def test_pinned_engine_reproduces_stored_results(name):
    project = projects()[name]
    saved_project = json.loads((FIXTURES / f"{name}.project.json").read_text(encoding="utf-8"))
    saved_results = json.loads((FIXTURES / f"{name}.results.json").read_text(encoding="utf-8"))
    assert project == saved_project
    actual = solve_sample(project)
    assert validate_results(project, actual) == []
    assert validate_results(project, saved_results) == []
    assert actual.pop("engine") == "anaStruct 1.6.2; mesh=201"
    assert saved_results.pop("engine") == "anaStruct 1.6.2; mesh=201"
    assert_results_close(actual, saved_results)
