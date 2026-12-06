import pytest

from anastruct_builder.commands import CommandError, ProjectHistory
from anastruct_builder.loads import (
    ElementListError,
    LoadManager,
    combined_loads,
    get_loads_for_case,
    load_row_errors,
    parse_element_list,
)


def test_combined_loads_resolve_directions_factors_and_cancellation(project):
    project["nodes"] = [{"id": 1, "x": 0, "y": 0}, {"id": 2, "x": 3, "y": 4}]
    project["elements"] = [{"id": 1, "node_i": 2, "node_j": 1}]
    project["member_loads"] = [
        {"case_id": 1, "element_id": 1, "direction": "local_y", "value": 10},
        {"case_id": 2, "element_id": 1, "direction": "global_x", "value": 4},
        {"case_id": 2, "element_id": 1, "direction": "global_y", "value": 3},
    ]
    project["nodal_loads"] = [
        {"case_id": 1, "node_id": 1, "fx": 4, "fy": -2, "mz": 3},
        {"case_id": 2, "node_id": 1, "fx": 8, "fy": 1, "mz": 6},
    ]
    result = combined_loads(project, [{"case_id": 1, "factor": 2},
                                      {"case_id": 2, "factor": -1}])
    assert result["member_loads"][0]["qx"] == pytest.approx(-20)
    assert result["member_loads"][0]["qy"] == pytest.approx(9)
    assert result["nodal_loads"] == [{"node_id": 1, "fx": 0, "fy": -5, "mz": 0}]
    assert combined_loads(project, [{"case_id": 1, "factor": 0}]) == {
        "member_loads": [], "nodal_loads": []}


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2 3 4", [2, 3, 4]),
        ("2-7", [2, 3, 4, 5, 6, 7]),
        ("2, 4-6 9", [2, 4, 5, 6, 9]),
    ],
)
def test_element_list_parser(text, expected):
    assert parse_element_list(text) == expected


@pytest.mark.parametrize("text", ["", "x", "2-", "-3", "7-2", "0", "1.5", "2--4"])
def test_element_list_parser_rejects_bad_input(text):
    with pytest.raises(ElementListError):
        parse_element_list(text)


def test_load_manager_adds_loads_and_combinations_with_undo(project):
    manager = LoadManager(project)
    case = manager.add_load_case("Dead")
    manager.add_member_load(case["id"], 1, "global_y", -10)
    manager.add_nodal_load(case["id"], 1, fy=-5)
    combination = manager.add_combination("ULS", [(case["id"], 1.35)], run=True)
    assert combination["id"] == 101
    assert manager.project["combinations"] == [combination]
    manager.history.undo()
    assert manager.project["combinations"] == []
    manager.history.redo()
    assert manager.project["combinations"][0]["name"] == "ULS"


def test_load_case_renumber_updates_load_and_combination_references(project):
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    project["member_loads"] = [
        {"id": 1, "case_id": 1, "element_id": 1, "direction": "global_y", "value": -10}
    ]
    project["nodal_loads"] = [
        {"id": 1, "case_id": 1, "node_id": 1, "fx": 0, "fy": -5, "mz": 0}
    ]
    project["combinations"] = [
        {"id": 101, "name": "ULS", "run": True,
         "factors": [{"case_id": 1, "factor": 1.5}]}
    ]
    history = ProjectHistory(project)
    history.execute({"type": "renumber", "collection": "load_cases", "id": 1, "new_id": 2})
    assert history.project["load_cases"][0]["id"] == 2
    assert history.project["member_loads"][0]["case_id"] == 2
    assert history.project["nodal_loads"][0]["case_id"] == 2
    assert history.project["combinations"][0]["factors"][0]["case_id"] == 2
    with pytest.raises(CommandError, match="already used by load_cases"):
        history.execute({
            "type": "renumber", "collection": "combinations", "id": 101, "new_id": 2})
    assert history.project["combinations"][0]["id"] == 101


def test_loads_for_case_and_row_reference_errors(project):
    project["load_cases"] = [{"id": 1, "name": "Case"}]
    project["member_loads"] = [
        {"id": 1, "case_id": 1, "element_id": 1, "direction": "global_y", "value": -10},
        {"id": 2, "case_id": 99, "element_id": 99, "direction": "local_y", "value": 2},
    ]
    project["nodal_loads"] = [
        {"id": 1, "case_id": 1, "node_id": 1, "fx": 0, "fy": -3, "mz": 0}
    ]
    project["combinations"] = [
        {"id": 1, "name": "Combo", "run": True, "factors": [{"case_id": 99, "factor": 1}]}
    ]
    assert len(get_loads_for_case(project, 1)["member_loads"]) == 1
    errors = load_row_errors(project, "member_loads", 2)
    assert any("unknown load_cases ID 99" in error for error in errors)
    assert any("unknown elements ID 99" in error for error in errors)


def test_combination_run_flag_is_undoable(project):
    project["load_cases"] = [{"id": 1, "name": "Case"}]
    project["combinations"] = [
        {"id": 1, "name": "Combo", "run": False,
         "factors": [{"case_id": 1, "factor": 1}]}
    ]
    manager = LoadManager(ProjectHistory(project))
    manager.set_combination_run(1, True)
    assert manager.project["combinations"][0]["run"] is True
    manager.history.undo()
    assert manager.project["combinations"][0]["run"] is False
