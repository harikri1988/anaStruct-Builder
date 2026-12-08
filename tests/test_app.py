import json
import math
import tkinter as tk
from copy import deepcopy
from tkinter import ttk
from pathlib import Path
from types import SimpleNamespace

import pytest

from anastruct_builder.app import Phase1App
from anastruct_builder.project_shell import ProjectShell


FIXTURES = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures"


@pytest.fixture(scope="module")
def window():
    try:
        window = Phase1App()
    except tk.TclError as exc:
        if "display" not in str(exc).lower():
            raise
        pytest.skip(f"Tk display unavailable: {exc}")
    window.update()
    yield window
    window.destroy()


@pytest.fixture
def app(window):
    window.new_project()
    window.section_search.set("")
    window.section_family.set("All")
    window._refresh_section_list()
    window.update()
    return window


def click_canvas(app, x, y):
    sx, sy = app.graphical_canvas.world_to_screen(x, y)
    app.graphical_canvas._box_start = (sx, sy)
    app._canvas_release(SimpleNamespace(x=sx, y=sy))


def analysis_label(app, kind, analysis_id):
    field = "case_id" if kind == "Load case" else "combination_id"
    return next(label for label, item_kind, row in app._result_analyses
                if item_kind == kind and row[field] == analysis_id)


def test_model_tools_update_shared_geometry_and_history(app):
    app.section_table.selection_set(app.section_table.get_children()[0])
    app._add_selected_section()
    app.set_mode("Node")
    click_canvas(app, 0, 0)
    click_canvas(app, 2, 0)
    app.set_mode("Element")
    click_canvas(app, 0, 0)
    click_canvas(app, 2, 0)
    assert len(app.shell.project["elements"]) == 1
    assert len(app.node_table.get_children()) == 2
    assert len(app.element_table.get_children()) == 1

    app.graphical_canvas.selection.select_node(2)
    app.set_mode("Copy")
    app.dx.set("=2+1")
    app.apply_modify()
    assert app.shell.project["nodes"][-1]["x"] == 5
    app.undo()
    assert len(app.shell.project["nodes"]) == 2
    app.redo()
    assert len(app.shell.project["nodes"]) == 3


def test_results_view_and_stale_result_invalidation(app):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f2.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.show_view("Results")
    assert app.views["Results"].winfo_manager() == "pack"
    assert len(app.key_table.get_children()) == 6
    assert len(app.result_tables["Reactions"].get_children()) == 2
    app.shell.set_cell("nodes", 2, "x", 7)
    app.refresh()
    assert app._last_results is None
    assert not app.key_table.get_children()
    assert not app.result_combination.get()


def test_solve_and_export_from_results_view(app, tmp_path, monkeypatch):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app.refresh()
    app.solve()
    assert app._last_results["engine"] == "anaStruct 1.6.2; mesh=201"
    assert app.views["Results"].winfo_manager() == "pack"
    monkeypatch.setattr("anastruct_builder.app.filedialog.askdirectory", lambda **_: str(tmp_path))
    monkeypatch.setattr("anastruct_builder.app.filedialog.asksaveasfilename",
                        lambda **_: str(tmp_path / "report.pdf"))
    app.export_csv()
    app.export_report()
    assert (tmp_path / "member_stations_1.csv").is_file()
    assert (tmp_path / "report.pdf").read_bytes().startswith(b"%PDF-")
    assert app.views["Results"].winfo_manager() == "pack"


def test_section_filters_update_catalogue(app):
    app.section_family.set("UC")
    app._refresh_section_list()
    names = [app.section_table.item(row, "values")[0]
             for row in app.section_table.get_children()]
    assert names and all("UC" in name for name in names)
    app.section_search.set("310UC158")
    assert len(app.section_table.get_children()) == 1


def test_catalogue_section_uses_steel_material(app):
    app.shell.execute({"type": "add", "collection": "materials", "item": {
        "id": 5, "name": "Concrete", "elastic_modulus": 30000000}})
    app.section_table.selection_set(app.section_table.get_children()[0])
    app._add_selected_section()
    project = app.shell.project
    steel = next(material for material in project["materials"] if material["name"] == "Steel")
    assert project["sections"][0]["material_id"] == steel["id"]
    app.undo()
    assert not app.shell.project["sections"]
    assert [material["name"] for material in app.shell.project["materials"]] == ["Concrete"]


def test_combined_draw_tool_uses_click_to_make_geometry_without_sections(app):
    app.set_mode("Draw")
    click_canvas(app, 0, 0)
    click_canvas(app, 2, 0)
    project = app.shell.project
    assert project["nodes"][-1]["x"] == 2
    assert project["elements"][0]["section_id"] is None
    assert len(app.model_tables["Elements"].get_children()) == 1
    app.undo()
    assert not app.shell.project["elements"]


def test_results_selector_can_query_primary_cases(app):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app.refresh()
    app.solve()
    app.result_combination.set(analysis_label(app, "Load case", 1))
    app._show_result_details()
    table = app.result_tables["Reactions"]
    assert {table.set(row, "Analysis") for row in table.get_children()} == {
        "1 - UDL (Combination)", "1 - UDL (Load case)"}
    assert app.result_canvas.result["case_id"] == 1
    assert "1 - UDL (Load case)" in app.combination_picker["values"]


def test_table_selection_updates_preview_and_case_filter(app, monkeypatch):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app.refresh()
    app.show_view("Loads")
    app.update()
    table = app.member_load_table
    table.selection_set(table.get_children()[0])
    monkeypatch.setattr(app, "focus_get", lambda: table)
    app._select_table_rows(table, "member_loads")
    assert app.graphical_canvas.selection.elements == {project["member_loads"][0]["element_id"]}
    assert app.graphical_canvas.load_case_id == project["member_loads"][0]["case_id"]
    preview = app.preview_canvases[-1]
    assert preview.selection.elements == app.graphical_canvas.selection.elements
    assert preview.load_case_id == app.graphical_canvas.load_case_id
    assert preview.widget.find_withtag("member_load")
    element = preview.widget.find_withtag("element_1")[0]
    assert preview.widget.itemcget(element, "fill") == "#2563eb"


def test_element_table_multiselect_delete_requires_confirmation(app, monkeypatch):
    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app.refresh()
    table = app.element_table
    table.selection_set(*table.get_children())
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno", lambda *args, **kwargs: False)
    app._delete_selected(table, "elements")
    assert len(app.shell.project["elements"]) == 2
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno", lambda *args, **kwargs: True)
    app._delete_selected(table, "elements")
    assert not app.shell.project["elements"]


def test_results_diagrams_update_for_case_and_field(app):
    from anastruct_builder.solver import solve

    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    results = solve(project)
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.show_view("Results")
    app.update()
    assert app.result_canvas.widget.find_withtag("result")
    app.result_combination.set(analysis_label(app, "Load case", 1))
    app.result_field.set("Reactions")
    app._show_result_details()
    assert app.result_canvas.result["case_id"] == 1
    assert app.result_canvas.widget.find_withtag("result")
    app.shell.set_cell("nodes", 2, "x", 7)
    app.refresh()
    assert app.result_canvas.result is None


def test_reversed_member_diagram_uses_solver_station_direction(app):
    from anastruct_builder.solver import solve

    project = json.loads((FIXTURES / "f3.project.json").read_text(encoding="utf-8"))
    element = project["elements"][0]
    element["node_i"], element["node_j"] = element["node_j"], element["node_i"]
    app.shell = ProjectShell(project)
    app._last_results = solve(project)
    app.result_field.set("Bending moment")
    app.refresh()
    app.show_view("Results")
    app.update()
    canvas = app.result_canvas.widget
    line = next(item for item in canvas.find_withtag("result") if canvas.type(item) == "line")
    coords = canvas.coords(line)
    left = min(node["x"] for node in project["nodes"])
    right = max(node["x"] for node in project["nodes"])
    assert coords[0] == pytest.approx(app.result_canvas.world_to_screen(left, 0)[0])
    assert coords[-2] == pytest.approx(app.result_canvas.world_to_screen(right, 0)[0])


def test_save_writes_standalone_script_and_json_even_for_incomplete_model(
        app, tmp_path, monkeypatch, capsys):
    path = tmp_path / "model.py"
    monkeypatch.setattr("anastruct_builder.app.filedialog.asksaveasfilename",
                        lambda **_: str(path))
    app.save_project()
    assert path.is_file()
    assert path.with_suffix(".json").is_file()
    script = path.read_text(encoding="utf-8")
    assert "MESH" not in script
    assert "anastruct_builder" not in script
    assert "LoadCases =" in script and "Combinations =" in script
    monkeypatch.setenv("MPLBACKEND", "Agg")
    namespace = {"__file__": str(path)}
    exec(script, namespace)
    results_dir = tmp_path / f"Results - {path.stem}"
    assert (results_dir / "Geometry.png").is_file()
    assert (results_dir / "Reactions.txt").is_file()
    assert "Analysis skipped" in capsys.readouterr().out


def test_support_defaults_to_pinned_for_multiple_selected_nodes(app):
    app.set_mode("Node")
    click_canvas(app, 0, 0)
    click_canvas(app, 2, 0)
    app._assign_supports([1, 2], {
        "id": 0, "x": "fixed", "y": "fixed",
        "rotation": "free", "rotation_stiffness": None,
    })
    supports = app.shell.project["supports"]
    assert [row["node_id"] for row in supports] == [1, 2]
    assert all((row["x"], row["y"], row["rotation"]) == ("fixed", "fixed", "free")
               for row in supports)


def test_fixed_support_symbol_is_member_normal_and_callout_omits_length(app, project):
    project["supports"] = [{
        "id": 1, "node_id": 1, "x": "fixed", "y": "fixed",
        "rotation": "fixed", "rotation_stiffness": None,
    }]
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    label = canvas.find_withtag("element_label_1")[0]
    assert canvas.itemcget(label, "text") == "1  |  section"
    dimensions = [canvas.itemcget(item, "text") for item in canvas.find_withtag("dimension")]
    assert "2.00 m" in dimensions
    support_line = canvas.find_withtag("support_fixed_1")[0]
    x1, y1, x2, y2 = canvas.coords(support_line)
    assert x1 == pytest.approx(x2)
    assert y1 != pytest.approx(y2)


@pytest.mark.parametrize("x,y,translation_items", [
    ("fixed", "fixed", 2),
    ("free", "fixed", 4),
    ("fixed", "free", 4),
    ("free", "free", 0),
])
def test_rotational_spring_symbol_preserves_translation_restraints(app, project, x, y,
                                                                  translation_items):
    project["supports"] = [{"id": 1, "node_id": 1, "x": x, "y": y,
                            "rotation": "spring", "rotation_stiffness": 1000}]
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    symbol = canvas.find_withtag("support_spring_1")
    assert [canvas.type(item) for item in symbol] == ["line", "text"]
    assert canvas.itemcget(symbol[1], "text") == "k\N{GREEK SMALL LETTER THETA}"
    assert len(canvas.coords(symbol[0])) > 4
    assert len(canvas.find_withtag("support_translation")) == translation_items
    for preview in [*app.preview_canvases, app.result_canvas]:
        assert len(preview.widget.find_withtag("support_spring_1")) == 2
    viewport = deepcopy(app.graphical_canvas.viewport)
    try:
        app.graphical_canvas.zoom(1.5)
        assert len(canvas.find_withtag("support_spring_1")) == 2
    finally:
        app.graphical_canvas.viewport = viewport
        app.graphical_canvas.refresh()


def test_pin_support_does_not_show_rotational_spring(app, project):
    project["supports"] = [{"id": 1, "node_id": 1, "x": "fixed", "y": "fixed",
                            "rotation": "free", "rotation_stiffness": None}]
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    assert not canvas.find_withtag("support_spring")
    assert len(canvas.find_withtag("support_translation")) == 2


def test_rotational_spring_symbol_is_exported_to_svg(app, project, tmp_path):
    from anastruct_builder.canvas_export import export_canvas

    project["supports"] = [{"id": 1, "node_id": 1, "x": "fixed", "y": "fixed",
                            "rotation": "spring", "rotation_stiffness": 1000}]
    app.shell = ProjectShell(project)
    app.refresh()
    app.show_view("Results")
    app.update()
    image = tmp_path / "spring.svg"
    export_canvas(app.result_canvas.widget, image, "svg")
    assert "k\N{GREEK SMALL LETTER THETA}" in image.read_text(encoding="utf-8")


@pytest.mark.parametrize("end,expected", [
    ((2, 0), "2.00 m"),
    ((0, 2), "2.00 m"),
    ((2, 2), "2.83 m  |  45\N{DEGREE SIGN}"),
    ((2, -2), "2.83 m  |  -45\N{DEGREE SIGN}"),
    ((-2, 2), "2.83 m  |  135\N{DEGREE SIGN}"),
])
def test_member_dimension_shows_slope_only_when_inclined(app, project, end, expected):
    project["nodes"][1].update(x=end[0], y=end[1])
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    labels = [canvas.itemcget(item, "text") for item in canvas.find_withtag("dimension")]
    assert labels == [expected]


@pytest.mark.parametrize("end,angle", [((2, 0), 0), ((0, 2), 90),
                                       ((2, 2), 45), ((2, -2), -45),
                                       ((-2, -2), 45)])
def test_dimension_line_and_text_are_parallel_to_member(app, project, end, angle):
    project["nodes"][1].update(x=end[0], y=end[1])
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    label = canvas.find_withtag("dimension")[0]
    assert float(canvas.itemcget(label, "angle")) == pytest.approx(angle % 360)
    element = canvas.coords(canvas.find_withtag("element_1")[0])
    lines = [item for item in canvas.find_all()
             if canvas.type(item) == "line" and canvas.itemcget(item, "arrow") == "both"]
    assert len(lines) == 1
    line = canvas.coords(lines[0])
    assert ((element[2] - element[0]) * (line[3] - line[1])
            - (element[3] - element[1]) * (line[2] - line[0])) == pytest.approx(0, abs=1e-8)


@pytest.mark.parametrize("fx,fy,expected", [
    (0, -3, "Fy -3 kN"),
    (2, 0, "Fx 2 kN"),
    (2, -3, "Fx 2, Fy -3 kN"),
    (0, 0, None),
])
def test_nodal_load_labels_omit_zero_components(app, project, fx, fy, expected):
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    project["nodal_loads"] = [{"id": 1, "case_id": 1, "node_id": 1,
                               "fx": fx, "fy": fy, "mz": 0}]
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    labels = [canvas.itemcget(item, "text") for item in canvas.find_withtag("nodal_load")
              if canvas.type(item) == "text"]
    assert labels == ([] if expected is None else [expected])


@pytest.mark.parametrize("fx,fy", [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)])
def test_nodal_load_label_clears_its_arrow(app, project, fx, fy):
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    project["nodal_loads"] = [{"id": 1, "case_id": 1, "node_id": 1,
                               "fx": fx, "fy": fy, "mz": 0}]
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    items = canvas.find_withtag("nodal_load")
    arrow = next(item for item in items if canvas.type(item) == "line")
    label = next(item for item in items if canvas.type(item) == "text")
    assert arrow not in canvas.find_overlapping(*canvas.bbox(label))


def test_moment_load_label_clears_its_arc(app, project):
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    project["nodal_loads"] = [{"id": 1, "case_id": 1, "node_id": 1,
                               "fx": 0, "fy": 0, "mz": 5}]
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    items = canvas.find_withtag("nodal_load")
    arc = next(item for item in items if canvas.type(item) == "arc")
    label = next(item for item in items if canvas.type(item) == "text")
    assert arc not in canvas.find_overlapping(*canvas.bbox(label))


@pytest.mark.parametrize("qx,qy,expected", [
    (0, -3, "qy -3 kN/m"),
    (2, 0, "qx 2 kN/m"),
    (2, -3, "qx 2, qy -3 kN/m"),
    (0, 0, None),
])
def test_combined_member_load_labels_omit_zero_components(app, project, qx, qy, expected):
    app.shell = ProjectShell(project)
    app.refresh()
    model_canvas = app.graphical_canvas
    model_canvas._draw_loads({n["id"]: n for n in model_canvas.project["nodes"]}, {
        "nodal_loads": [], "member_loads": [{"element_id": 1, "qx": qx, "qy": qy}],
    })
    canvas = model_canvas.widget
    labels = [canvas.itemcget(item, "text") for item in canvas.find_withtag("member_load")
              if canvas.type(item) == "text"]
    assert labels == ([] if expected is None else [expected])


@pytest.mark.parametrize("end,reverse,qx,qy,labels", [
    ((3, 4), False, -8, 6, {"normal 10 kN/m"}),
    ((3, 4), True, 8, -6, {"normal -10 kN/m"}),
    ((3, 4), False, 6, 8, {"axial 10 kN/m"}),
    ((-3, 4), False, -10, -5, {"normal -11 kN/m", "axial -2 kN/m"}),
    ((3, 4), False, 0, -10, {"normal -6 kN/m", "axial -8 kN/m"}),
    ((3, 4), False, 0, 0, set()),
])
def test_inclined_combined_loads_show_local_components(app, project, end, reverse, qx, qy, labels):
    project["nodes"][1].update(x=end[0], y=end[1])
    if reverse:
        project["elements"][0]["node_i"], project["elements"][0]["node_j"] = 2, 1
    app.shell = ProjectShell(project)
    app.refresh()
    model_canvas = app.graphical_canvas
    model_canvas._draw_loads({n["id"]: n for n in model_canvas.project["nodes"]}, {
        "nodal_loads": [], "member_loads": [{"element_id": 1, "qx": qx, "qy": qy}],
    })
    canvas = model_canvas.widget
    items = canvas.find_withtag("member_load")
    assert {canvas.itemcget(item, "text") for item in items
            if canvas.type(item) == "text"} == labels
    element = canvas.coords(canvas.find_withtag("element_1")[0])
    ex, ey = element[2] - element[0], element[3] - element[1]
    tx, ty = end[0] / math.hypot(*end), end[1] / math.hypot(*end)
    if end[0] < 0:
        tx, ty = -tx, -ty
    normal, axial = -qx * ty + qy * tx, qx * tx + qy * ty
    axial_items = set(canvas.find_withtag("member_load_axial"))
    for item in items:
        if canvas.type(item) != "line" or canvas.itemcget(item, "arrow") != "last":
            continue
        x1, y1, x2, y2 = canvas.coords(item)
        if item in axial_items:
            assert ex * (y2 - y1) - ey * (x2 - x1) == pytest.approx(0, abs=1e-8)
            assert ((x2 - x1) * tx - (y2 - y1) * ty) * axial > 0
        else:
            assert ex * (x2 - x1) + ey * (y2 - y1) == pytest.approx(0, abs=1e-8)
            assert (-(x2 - x1) * ty - (y2 - y1) * tx) * normal > 0
    for label in (item for item in items if canvas.type(item) == "text"):
        overlaps = set(canvas.find_overlapping(*canvas.bbox(label)))
        assert not overlaps.intersection(item for item in items if canvas.type(item) == "line")


@pytest.mark.parametrize("end,qx,qy", [
    ((2, 0), 1, 0), ((2, 0), 0, -1), ((0, 2), 1, 0),
    ((2, 2), 1, 1), ((2, 2), 1, -1), ((-2, 2), -1, 1),
])
def test_member_load_label_clears_arrows_and_tail_line(app, project, end, qx, qy):
    project["nodes"][1].update(x=end[0], y=end[1])
    app.shell = ProjectShell(project)
    app.refresh()
    model_canvas = app.graphical_canvas
    model_canvas._draw_loads({n["id"]: n for n in model_canvas.project["nodes"]}, {
        "nodal_loads": [], "member_loads": [{"element_id": 1, "qx": qx, "qy": qy}],
    })
    canvas = model_canvas.widget
    items = canvas.find_withtag("member_load")
    label = next(item for item in items if canvas.type(item) == "text")
    overlaps = set(canvas.find_overlapping(*canvas.bbox(label)))
    assert not overlaps.intersection(item for item in items if canvas.type(item) == "line")


def test_model_defaults_to_selection_and_has_resizable_inspector(app):
    assert "Select" not in app.tool_buttons
    assert len(app.model_layout.panes()) == 3
    app.set_mode("Node")
    app.set_mode("Select")
    assert app._mode == "Select"


def test_catalogue_section_is_converted_to_project_units(app):
    app.units_var.set("N, mm")
    app._change_units()
    app.section_table.selection_set(app.section_table.get_children()[0])
    source = app._section_rows[0]
    app._add_selected_section()
    project = app.shell.project
    assert project["sections"][0]["width"] == pytest.approx(source["width"] * 1000)
    assert project["sections"][0]["area"] == pytest.approx(source["area"] * 1e6)
    assert project["materials"][0]["elastic_modulus"] == pytest.approx(205000)


def test_input_forms_create_cases_combinations_and_supports(app):
    def submit(values):
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        for widget in dialog.winfo_children():
            if isinstance(widget, tk.Label):
                field = widget.cget("text")
                if field in values:
                    row = widget.grid_info()["row"]
                    entry = next(w for w in dialog.grid_slaves(row=row, column=1)
                                 if isinstance(w, (ttk.Entry, ttk.Combobox)))
                    if isinstance(entry, ttk.Combobox):
                        entry.set(values[field])
                    else:
                        entry.delete(0, "end")
                        entry.insert(0, values[field])
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(10, lambda: submit({"name": "Dead"}))
    app._edit_item("load_cases")
    app.after(10, lambda: submit({"name": "ULS", "factors (case:factor, ...)": "1:1.2"}))
    app._edit_item("combinations")
    app.set_mode("Node")
    click_canvas(app, 0, 0)
    app.after(10, lambda: submit({"rotation": "fixed"}))
    app._edit_item("supports", initial={"node_id": 1})
    assert app.shell.project["combinations"][0]["factors"] == [{"case_id": 1, "factor": 1.2}]
    assert app.shell.project["supports"][0]["rotation"] == "fixed"
    app.undo()
    assert not app.shell.project["supports"]


def test_delete_elements_renumbers_loads_and_clears_stale_selection(app):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    project["nodes"].append({"id": 3, "x": project["nodes"][1]["x"] + 2, "y": 0})
    project["elements"].append({**project["elements"][0], "id": 2, "node_i": 2, "node_j": 3})
    project["member_loads"][0]["element_id"] = 2
    app.shell = ProjectShell(project)
    app.refresh()
    app.graphical_canvas.selection.select_element(project["elements"][-1]["id"])
    app._delete_elements([project["elements"][0]["id"]])
    result = app.shell.project
    assert [element["id"] for element in result["elements"]] == list(range(1, len(result["elements"]) + 1))
    assert {load["element_id"] for load in result["member_loads"]} <= {
        element["id"] for element in result["elements"]}
    assert result["member_loads"][0]["element_id"] == 1
    assert not app.graphical_canvas.selection.elements
    assert [int(app.element_table.item(row, "values")[0]) for row in app.element_table.get_children()] == [
        element["id"] for element in result["elements"]]


def test_support_replacement_requires_confirmation(app, monkeypatch):
    app.set_mode("Node")
    click_canvas(app, 0, 0)
    pinned = {"x": "fixed", "y": "fixed", "rotation": "free", "rotation_stiffness": None}
    assert app._assign_supports([1], pinned)
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno", lambda *args, **kwargs: False)
    assert not app._assign_supports([1], {**pinned, "rotation": "fixed"})
    assert app.shell.project["supports"][0]["rotation"] == "free"
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno", lambda *args, **kwargs: True)
    assert app._assign_supports([1], {**pinned, "rotation": "fixed"})
    assert app.shell.project["supports"][0]["rotation"] == "fixed"
    app.undo()
    assert app.shell.project["supports"][0]["rotation"] == "free"


def test_inline_section_edit_applies_to_selected_elements(app):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    project["sections"].append({**project["sections"][0], "id": 99, "name": "Other"})
    project["nodes"].append({"id": 3, "x": project["nodes"][1]["x"] + 2, "y": 0})
    project["elements"].append({**project["elements"][0], "id": 2, "node_i": 2, "node_j": 3})
    app.shell = ProjectShell(project)
    app.refresh()
    app.show_view("Geometry")
    app.update()
    table = app.element_table
    rows = table.get_children()
    assert len(rows) >= 2
    table.selection_set(rows[:2])
    app.set_mode("Node")
    app._edit_cell(table, "elements", row=rows[0], column=3)
    editor = next(w for w in table.winfo_children() if isinstance(w, ttk.Combobox))
    editor.set("99: Other")
    editor.event_generate("<<ComboboxSelected>>")
    app.update()
    assert [e["section_id"] for e in app.shell.project["elements"][:2]] == [99, 99]
    assert app._mode == "Select"
    app.undo()
    assert app.shell.project["elements"] == project["elements"]


def test_selecting_canvas_node_activates_nodes_table(app):
    app.set_mode("Node")
    click_canvas(app, 0, 0)
    app.set_mode("Select")
    app.model_notebook.select(1)
    sx, sy = app.graphical_canvas.world_to_screen(0, 0)
    event = SimpleNamespace(x=sx, y=sy, state=0)
    app._canvas_press(event)
    app._canvas_release(event)
    assert app.model_notebook.index(app.model_notebook.select()) == 0


def test_element_midpoint_click_selects_instead_of_editing_length(app, monkeypatch):
    app.set_mode("Draw")
    click_canvas(app, 0, 0)
    click_canvas(app, 2, 0)
    app.set_mode("Select")
    monkeypatch.setattr(app, "_edit_element_length",
                        lambda _id: pytest.fail("Single click opened length editor"))
    sx, sy = app.graphical_canvas.world_to_screen(1, 0)
    event = SimpleNamespace(x=sx, y=sy, state=0)
    app._canvas_press(event)
    app._canvas_release(event)
    assert app.graphical_canvas.selection.elements == {1}
    assert app.model_notebook.index(app.model_notebook.select()) == 1


@pytest.mark.parametrize("fixed,constraint,slope", [
    ("I", "Member length", "1in2"),
    ("J", "Member length", "45"),
    ("I", "Moving node X", "45"),
    ("J", "Moving node X", "45"),
    ("I", "Moving node Y", "45"),
    ("J", "Moving node Y", "45"),
])
def test_edit_member_slope_constraints_and_undo(app, project, fixed, constraint, slope):
    project["nodes"][1]["y"] = 1
    app.shell = ProjectShell(project)
    app.refresh()
    before = deepcopy(app.shell.project["nodes"])
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        dialog_field(dialog, "Angle in degrees or 1 in X").delete(0, "end")
        dialog_field(dialog, "Angle in degrees or 1 in X").insert(0, slope)
        dialog_field(dialog, "Keep node").set(fixed)
        dialog_field(dialog, "Keep unchanged").set(constraint)
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(10, submit)
    app._edit_element_slope(1)
    nodes = app.shell.project["nodes"]
    dx, dy = nodes[1]["x"] - nodes[0]["x"], nodes[1]["y"] - nodes[0]["y"]
    assert dy / dx == pytest.approx(0.5 if slope == "1in2" else 1)
    fixed_index = 0 if fixed == "I" else 1
    moving_index = 1 - fixed_index
    assert nodes[fixed_index] == before[fixed_index]
    if constraint == "Member length":
        assert math.hypot(dx, dy) == pytest.approx(math.sqrt(5))
    else:
        coordinate = "x" if constraint == "Moving node X" else "y"
        assert nodes[moving_index][coordinate] == before[moving_index][coordinate]
    app.undo()
    assert app.shell.project["nodes"] == before


@pytest.mark.parametrize("slope", ["-45", "-45 deg", "-45 degrees", "-45\N{DEGREE SIGN}",
                                  "=-90/2 degree"])
def test_slope_accepts_degrees_formats(app, project, slope):
    app.shell = ProjectShell(project)
    app.refresh()
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        entry = dialog_field(dialog, "Angle in degrees or 1 in X")
        entry.delete(0, "end")
        entry.insert(0, slope)
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(10, submit)
    app._edit_element_slope(1)
    a, b = app.shell.project["nodes"]
    assert math.degrees(math.atan2(b["y"] - a["y"], b["x"] - a["x"])) == pytest.approx(-45)
    assert math.hypot(b["x"] - a["x"], b["y"] - a["y"]) == pytest.approx(2)


@pytest.mark.parametrize("slope,constraint", [
    ("90", "Moving node X"),
    ("0", "Moving node Y"),
    ("180", "Moving node X"),
    ("1in0", "Member length"),
])
def test_edit_member_slope_rejects_invalid_constraint(app, project, monkeypatch, slope, constraint):
    project["nodes"][1]["y"] = 1
    app.shell = ProjectShell(project)
    app.refresh()
    before = deepcopy(app.shell.project)
    errors = []
    monkeypatch.setattr("anastruct_builder.app.messagebox.showerror",
                        lambda *args, **kwargs: errors.append(args))
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        entry = dialog_field(dialog, "Angle in degrees or 1 in X")
        entry.delete(0, "end")
        entry.insert(0, slope)
        dialog_field(dialog, "Keep unchanged").set(constraint)
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
        dialog.destroy()
    app.after(10, submit)
    app._edit_element_slope(1)
    assert errors
    assert app.shell.project == before


def test_slope_warns_about_the_actual_moving_node(app, project, monkeypatch):
    project["nodes"].append({"id": 3, "x": -2, "y": 0})
    project["elements"].append({**project["elements"][0], "id": 2, "node_i": 3, "node_j": 1})
    app.shell = ProjectShell(project)
    app.refresh()
    before = deepcopy(app.shell.project)
    warnings = []
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno",
                        lambda *args, **kwargs: warnings.append(args) or False)
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        dialog_field(dialog, "Keep node").set("J")
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
        dialog.destroy()
    app.after(10, submit)
    app._edit_element_slope(1)
    assert warnings and "node 1" in warnings[0][1]
    assert app.shell.project == before


def test_slope_ratio_preserves_leftward_direction_with_fixed_x(app, project):
    project["nodes"][1].update(x=-2, y=-1)
    app.shell = ProjectShell(project)
    app.refresh()
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        entry = dialog_field(dialog, "Angle in degrees or 1 in X")
        entry.delete(0, "end")
        entry.insert(0, "1 in 1")
        dialog_field(dialog, "Keep unchanged").set("Moving node X")
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(10, submit)
    app._edit_element_slope(1)
    assert app.shell.project["nodes"][1]["x"] == -2
    assert app.shell.project["nodes"][1]["y"] == pytest.approx(-2)


@pytest.mark.parametrize("end,angle", [((2, 0), 0), ((2, 2), 45),
                                       ((0, 2), 90), ((-2, -2), 45)])
def test_element_labels_follow_member_and_differ_from_nodes(app, project, end, angle):
    project["nodes"][1].update(x=end[0], y=end[1])
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas.widget
    label = canvas.find_withtag("element_label_1")[0]
    node_label = canvas.find_withtag("node_label_1")[0]
    assert float(canvas.itemcget(label, "angle")) == pytest.approx(angle)
    assert canvas.itemcget(label, "fill") != canvas.itemcget(node_label, "fill")
    x, y = canvas.coords(label)
    assert app.graphical_canvas.hit_element_label(x, y) == 1
    if angle == 0:
        x1, y1, x2, y2 = canvas.bbox(label)
        assert x2 - x > 24
        assert app.graphical_canvas.hit_element_label(x2 - 1, (y1 + y2) / 2) == 1


def test_open_project_normalizes_geometry_ids(app, tmp_path, monkeypatch):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    node_ids = {1: 9, 2: 7}
    for node in project["nodes"]:
        node["id"] = node_ids[node["id"]]
    for element in project["elements"]:
        element["id"] = 5
        element["node_i"] = node_ids[element["node_i"]]
        element["node_j"] = node_ids[element["node_j"]]
    for row in project["supports"] + project["nodal_loads"]:
        row["node_id"] = node_ids[row["node_id"]]
    for row in project["member_loads"]:
        row["element_id"] = 5
    path = tmp_path / "project.json"
    path.write_text(json.dumps(project), encoding="utf-8")
    monkeypatch.setattr("anastruct_builder.app.filedialog.askopenfilename", lambda **kwargs: str(path))
    app.open_project()
    result = app.shell.project
    assert [n["id"] for n in result["nodes"]] == [1, 2]
    assert result["elements"][0]["id"] == 1
    assert result["member_loads"][0]["element_id"] == 1


def edit_inline(app, table, collection, row, column, value):
    table.see(row)
    app.update()
    app._edit_cell(table, collection, row=row, column=column)
    editor = next(w for w in table.winfo_children() if isinstance(w, (ttk.Entry, ttk.Combobox)))
    editor.focus_force()
    app.update()
    if isinstance(editor, ttk.Combobox):
        editor.set(value)
        editor.event_generate("<<ComboboxSelected>>")
    else:
        editor.delete(0, "end")
        editor.insert(0, value)
        editor.event_generate("<Return>")
    app.update()


def test_freehand_ignores_curves_and_snaps_direction(app):
    canvas = app.graphical_canvas
    points = [canvas.world_to_screen(x, y) for x, y in (
        (3, 4), (4, 8), (1, 2), (7.2, 4.3))]
    app._draw_sketch(points)
    result = app.shell.project
    assert len(result["nodes"]) == 2
    assert len(result["elements"]) == 1
    assert result["nodes"][0]["x"] == 0
    assert result["nodes"][1]["x"] == pytest.approx(4.21)
    assert result["nodes"][1]["y"] == 0
    app.undo()
    assert not app.shell.project["nodes"]


@pytest.mark.parametrize("start,end", [((0, 0), (0, -2)), ((0, 0), (0, 2))])
def test_vertical_freehand_node_numbers_match_canvas_and_tables(app, start, end):
    canvas = app.graphical_canvas
    canvas.viewport.offset_x = 60
    canvas.viewport.offset_y = canvas.widget.winfo_height() - 150
    points = [canvas.world_to_screen(*start), canvas.world_to_screen(*end)]
    app._draw_sketch(points)
    project = app.shell.project
    assert [node["id"] for node in sorted(project["nodes"], key=lambda n: n["y"])] == [1, 2]
    assert [(node["x"], node["y"]) for node in project["nodes"]] == [(0, 0), (0, 2)]
    assert sorted(canvas.world_to_screen(node["x"], node["y"])
                  for node in project["nodes"]) == pytest.approx(sorted(points))
    for table in (app.node_table, app.model_tables["Nodes"]):
        assert [(int(table.item(row, "values")[0]),
                 float(table.item(row, "values")[1]),
                 float(table.item(row, "values")[2]))
                for row in table.get_children()] == [
                    (node["id"], node["x"], node["y"]) for node in project["nodes"]]
    for node in project["nodes"]:
        label = canvas.widget.find_withtag(f"node_label_{node['id']}")[0]
        assert canvas.widget.itemcget(label, "text") == str(node["id"])
        sx, sy = canvas.world_to_screen(node["x"], node["y"])
        assert canvas.widget.coords(label) == pytest.approx((sx + 10, sy - 10))
    app.undo()
    assert not app.shell.project["nodes"]
    app.redo()
    assert app.shell.project == project


def test_downward_freehand_keeps_existing_node_references_consistent(app, project):
    project["elements"] = []
    project["supports"] = [{"id": 1, "node_id": 1, "x": "fixed", "y": "fixed",
                            "rotation": "free", "rotation_stiffness": None}]
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    project["nodal_loads"] = [{"id": 1, "case_id": 1, "node_id": 1,
                               "fx": 0, "fy": -1, "mz": 0}]
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas
    canvas.viewport.offset_x = 60
    canvas.viewport.offset_y = canvas.widget.winfo_height() - 100
    app._draw_sketch([canvas.world_to_screen(0, 0), canvas.world_to_screen(0, -2)])
    result = app.shell.project
    assert result["supports"][0]["node_id"] == 2
    assert result["nodal_loads"][0]["node_id"] == 2
    assert next(node for node in result["nodes"] if node["id"] == 2)["y"] == 2
    assert int(app.node_table.item(app.node_table.get_children()[0], "values")[0]) == 1
    assert canvas.widget.itemcget(canvas.widget.find_withtag("node_label_1")[0], "text") == "1"


def test_later_freehand_stroke_rebases_all_nodes_and_preserves_history(app):
    canvas = app.graphical_canvas
    canvas.viewport.offset_x = 60
    canvas.viewport.offset_y = canvas.widget.winfo_height() - 200
    app._draw_sketch([canvas.world_to_screen(0, 0), canvas.world_to_screen(0, 2)])
    app.shell.execute({"type": "add", "collection": "supports", "item": {
        "id": 1, "node_id": 2, "x": "fixed", "y": "fixed",
        "rotation": "free", "rotation_stiffness": None}})
    app.refresh()
    before = app.shell.project
    old_screens = {node["id"]: canvas.world_to_screen(node["x"], node["y"])
                   for node in before["nodes"]}
    stroke = [canvas.world_to_screen(-1, -2), canvas.world_to_screen(-1, -3)]
    app._draw_sketch(stroke)
    result = app.shell.project
    nodes = {node["id"]: node for node in result["nodes"]}
    assert (nodes[1]["x"], nodes[1]["y"]) == pytest.approx((1, 3))
    assert (nodes[2]["x"], nodes[2]["y"]) == pytest.approx((1, 5))
    assert any((node["x"], node["y"]) == (0, 0) for node in result["nodes"])
    assert result["supports"][0]["node_id"] == 2
    for node_id, screen in old_screens.items():
        assert canvas.world_to_screen(nodes[node_id]["x"], nodes[node_id]["y"]) == pytest.approx(screen)
    app.undo()
    assert app.shell.project == before
    app.redo()
    assert app.shell.project == result


def test_freehand_origin_uses_distance_to_canvas_corner_not_lowest_y(app):
    canvas = app.graphical_canvas
    canvas.viewport.offset_x = 50
    canvas.viewport.offset_y = canvas.widget.winfo_height() - 120
    app._draw_sketch([canvas.world_to_screen(0, 1), canvas.world_to_screen(4, 0)])
    nodes = app.shell.project["nodes"]
    assert (nodes[0]["x"], nodes[0]["y"]) == (0, 0)
    assert nodes[1]["x"] > 0
    assert nodes[1]["y"] < 0


def test_downward_click_draw_continues_from_renumbered_endpoint(app):
    app.set_mode("Draw")
    click_canvas(app, 0, 0)
    click_canvas(app, 0, -2)
    click_canvas(app, 2, -2)
    project = app.shell.project
    nodes = {node["id"]: (node["x"], node["y"]) for node in project["nodes"]}
    assert nodes == {1: (0, -2), 2: (0, 0), 3: (2, -2)}
    assert [(nodes[element["node_i"]], nodes[element["node_j"]])
            for element in project["elements"]] == [
                ((0, -2), (0, 0)), ((0, -2), (2, -2))]


@pytest.mark.parametrize("start,end,anchor", [
    ((1, 0.1), (3, 2), (1, 0)),
    ((1, 2), (1.2, 0.1), (1.2, 0)),
])
def test_freehand_snaps_relative_to_attached_member(app, project, start, end, anchor):
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas
    app._draw_sketch([canvas.world_to_screen(*start), canvas.world_to_screen(*end)])
    result = app.shell.project
    nodes = result["nodes"]
    attached = next(n for n in nodes if (n["x"], n["y"]) == pytest.approx(anchor))
    new_member = result["elements"][-1]
    other_id = new_member["node_j"] if new_member["node_i"] == attached["id"] else new_member["node_i"]
    other = next(n for n in nodes if n["id"] == other_id)
    angle = math.degrees(math.atan2(other["y"] - anchor[1], other["x"] - anchor[0]))
    assert angle == pytest.approx(45 if start[1] < end[1] else 90)
    raw_other = end if start[1] < end[1] else start
    assert math.hypot(other["x"] - anchor[0], other["y"] - anchor[1]) == pytest.approx(
        math.dist(anchor, raw_other), abs=0.005)


def test_freehand_keeps_both_attached_nodes(app, project):
    project["nodes"][1]["y"] = 1.3
    project["elements"] = []
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas
    app._draw_sketch([canvas.world_to_screen(0, 0), canvas.world_to_screen(2, 1.3)])
    assert len(app.shell.project["nodes"]) == 2
    assert len(app.shell.project["elements"]) == 1
    assert app.shell.project["nodes"][1]["y"] == 1.3


def test_freehand_snaps_relative_to_existing_end_node(app, project):
    project["elements"] = []
    app.shell = ProjectShell(project)
    app.refresh()
    canvas = app.graphical_canvas
    app._draw_sketch([canvas.world_to_screen(3, 2), canvas.world_to_screen(2, 0)])
    result = app.shell.project
    attached = next(n for n in result["nodes"] if (n["x"], n["y"]) == (2, 0))
    other = next(n for n in result["nodes"] if n["y"] > 0)
    angle = math.degrees(math.atan2(other["y"] - attached["y"], other["x"] - attached["x"]))
    assert angle == pytest.approx(65, abs=0.05)
    assert math.dist((other["x"], other["y"]), (2, 0)) == pytest.approx(
        math.sqrt(5), abs=0.005)


def test_freehand_crossing_uses_snapped_geometry(app, project, monkeypatch):
    app.shell = ProjectShell(project)
    app.refresh()
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno", lambda *args, **kwargs: True)
    canvas = app.graphical_canvas
    app._draw_sketch([canvas.world_to_screen(1, 1), canvas.world_to_screen(1.3, -1)])
    result = app.shell.project
    crossing = next(n for n in result["nodes"]
                    if sum(n["id"] in (e["node_i"], e["node_j"])
                           for e in result["elements"]) == 4)
    horizontal = [n for n in result["nodes"]
                  if n["id"] != crossing["id"] and n["y"] == pytest.approx(crossing["y"])]
    vertical = [n for n in result["nodes"] if n["y"] != pytest.approx(crossing["y"])]
    assert sorted(n["x"] - crossing["x"] for n in horizontal) == pytest.approx([-1, 1])
    assert len(vertical) == 2
    assert all(n["x"] == pytest.approx(crossing["x"]) for n in vertical)


@pytest.mark.parametrize("connect, expected_nodes, expected_elements", [(False, 4, 2), (True, 5, 4)])
def test_freehand_crossings_prompt_and_respect_answer(app, project, monkeypatch,
                                                    connect, expected_nodes, expected_elements):
    app.shell = ProjectShell(project)
    app.refresh()
    prompts = []
    def answer(*args, **kwargs):
        prompts.append(args[0])
        return connect
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno", answer)
    canvas = app.graphical_canvas
    app._draw_sketch([canvas.world_to_screen(x, y) for x, y in ((1, 1), (3, 2), (1, -1))])
    assert prompts == ["Crossing members"]
    assert len(app.shell.project["nodes"]) == expected_nodes
    assert len(app.shell.project["elements"]) == expected_elements
    nodes = {n["id"]: n for n in app.shell.project["nodes"]}
    for member in app.shell.project["elements"][2 if connect else 1:]:
        assert nodes[member["node_i"]]["y"] < nodes[member["node_j"]]["y"]


def test_ctrl_click_accumulates_nodes_and_elements_in_canvas_and_tables(app, project):
    app.shell = ProjectShell(project)
    app.refresh()
    for x, y, state in ((0, 0, 0), (2, 0, 4), (1, 0, 4)):
        sx, sy = app.graphical_canvas.world_to_screen(x, y)
        event = SimpleNamespace(x=sx, y=sy, state=state)
        app._canvas_press(event)
        app._canvas_release(event)
    assert app.graphical_canvas.selection.nodes == {1, 2}
    assert app.graphical_canvas.selection.elements == {1}
    assert len(app.node_table.selection()) == 2


def test_case_and_combination_tables_extend_inline_and_commit_complete_rows(app):
    app.show_view("Loads")
    app.update()
    edit_inline(app, app.load_case_table, "load_cases", "new", 1, "Dead")
    assert app.shell.project["load_cases"] == [{"id": 1, "name": "Dead"}]
    edit_inline(app, app.load_case_table, "load_cases",
                app.load_case_table.get_children()[0], 0, "2")
    assert app.shell.project["load_cases"] == [{"id": 2, "name": "Dead"}]
    edit_inline(app, app.load_case_table, "load_cases", "new", 1, "Wind")
    assert app.shell.project["load_cases"][-1] == {"id": 3, "name": "Wind"}
    assert app.load_case_table.get_children()[-1] == "new"
    edit_inline(app, app.combination_table, "combinations", "new", 1, "ULS")
    assert not app.shell.project["combinations"]
    rows = app.combination_table.get_children()
    assert len(rows) == 2 and rows[-1] == "new"
    edit_inline(app, app.combination_table, "combinations", rows[0], 3, "2")
    assert not app.shell.project["combinations"]
    edit_inline(app, app.combination_table, "combinations", rows[0], 4, "1.2")
    assert app.shell.project["combinations"] == [{
        "id": 101, "name": "ULS", "run": True, "factors": [{"case_id": 2, "factor": 1.2}]}]
    edit_inline(app, app.combination_table, "combinations",
                app.combination_table.get_children()[0], 5, "3")
    assert app.shell.project["combinations"][0]["factors"] == [
        {"case_id": 2, "factor": 1.2}]
    edit_inline(app, app.combination_table, "combinations",
                app.combination_table.get_children()[0], 6, "0.5")
    assert app.shell.project["combinations"][0]["factors"] == [
        {"case_id": 2, "factor": 1.2}, {"case_id": 3, "factor": 0.5}]
    edit_inline(app, app.combination_table, "combinations",
                app.combination_table.get_children()[0], 4, "1.5")
    assert app.shell.project["combinations"][0]["factors"][0]["factor"] == 1.5
    app.undo()
    assert app.shell.project["combinations"][0]["factors"][0]["factor"] == 1.2
    assert len(app.shell.project["combinations"][0]["factors"]) == 2
    edit_inline(app, app.combination_table, "combinations",
                app.combination_table.get_children()[0], 0, "102")
    assert app.shell.project["combinations"][0]["id"] == 102
    edit_inline(app, app.combination_table, "combinations", "new", 1, "Draft")
    app.new_project()
    assert app.combination_table.get_children() == ("new",)


def test_result_tables_show_all_stations_filter_sort_precision_and_mm(app):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f2.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.result_combination.set(analysis_label(app, "Combination", results["combinations"][0]["combination_id"]))
    app._show_result_details()

    stations = app.result_tables["Member results"]
    assert len(stations.get_children()) == len(results["combinations"][0]["members"][0]["stations"])
    assert stations.heading("Deflection (mm)", "text") == "Deflection (mm)  v"
    assert app.result_tables["Displacements"].heading("ux (mm)", "text") == "ux\n(mm)  v"
    assert all(len(str(stations.set(row, "Moment")).split(".")[-1]) == 3
               for row in stations.get_children()[:5])

    app._sort_result_table(stations, "x (m)")
    assert float(stations.set(stations.get_children()[0], "x (m)")) == 0
    app._sort_result_table(stations, "x (m)")
    assert float(stations.set(stations.get_children()[0], "x (m)")) > 0

    app.result_precision.set("2")
    app._refresh_results()
    assert len(stations.get_children()) == len(results["combinations"][0]["members"][0]["stations"])
    assert all(len(str(stations.set(row, "Moment")).split(".")[-1]) == 2
               for row in stations.get_children()[:5])
    app.result_filter.set("no matching result")
    app._apply_result_filters()
    assert not stations.get_children()
    app.result_filter.set("")
    app._apply_result_filters()
    assert len(stations.get_children()) == len(results["combinations"][0]["members"][0]["stations"])


def test_result_extrema_follow_active_table_filters_and_canvas_selection(app, monkeypatch):
    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f4.results.json").read_text(encoding="utf-8"))
    original = results["combinations"][0]
    case = deepcopy(original)
    case["case_id"] = original["combination_id"]
    case.pop("combination_id")
    case["reactions"][0]["fy"] = 999.12345
    case["displacements"][0]["uy"] = -0.12345
    case["members"][1]["stations"][0]["moment"] = -999.12345
    results["load_cases"] = [case]
    app.shell = ProjectShell(project)
    app._last_results = results
    app.result_precision.set("3")
    app.result_notebook.select(0)
    app.refresh()
    app.show_view("Results")
    app.update()

    reactions = app.result_tables["Reactions"]
    assert {reactions.set(row, "Analysis") for row in reactions.get_children()} == {
        "1 - 1.2 UDL + 1.5 point", "3 - UDL only", "1 - UDL"}
    key = {app.key_table.set(row, "Aspect"): app.key_table.item(row, "values")
           for row in app.key_table.get_children()}
    assert key["Fy max"][1:3] == ("1 - UDL", "1")
    assert key["Fy max"][4] == "999.123"

    app._result_column_filters[(str(reactions), "Analysis")] = {
        "1 - 1.2 UDL + 1.5 point", "3 - UDL only"}
    app._result_column_filters[(str(reactions), "Node")] = {"1", "2"}
    app._apply_result_filters()
    assert {reactions.set(row, "Analysis") for row in reactions.get_children()} == {
        "1 - 1.2 UDL + 1.5 point", "3 - UDL only"}
    assert {reactions.set(row, "Node") for row in reactions.get_children()} == {"1", "2"}
    assert "999.123" not in [app.key_table.set(row, "Value")
                             for row in app.key_table.get_children()]

    app.result_notebook.select(1)
    app._apply_result_filters()
    key = {app.key_table.set(row, "Aspect"): app.key_table.item(row, "values")
           for row in app.key_table.get_children()}
    assert key["uy (mm) min"][1:3] == ("1 - UDL", "1")
    assert key["uy (mm) min"][4] == "-123.450"

    app.result_notebook.select(2)
    app._apply_result_filters()
    key = {app.key_table.set(row, "Aspect"): app.key_table.item(row, "values")
           for row in app.key_table.get_children()}
    assert key["Moment min"][1:3] == ("1 - UDL", "2")
    assert key["Moment min"][4] == "-999.123"

    member = project["elements"][0]
    nodes = {node["id"]: node for node in project["nodes"]}
    a, b = nodes[member["node_i"]], nodes[member["node_j"]]
    x, y = app.result_canvas.world_to_screen((a["x"] + b["x"]) / 2,
                                              (a["y"] + b["y"]) / 2)
    app.result_canvas._box_start = (x, y)
    app._result_canvas_release(SimpleNamespace(x=x, y=y, state=0))
    table = app.result_tables["Member results"]
    assert {table.set(row, "Element") for row in table.get_children()} == {str(member["id"])}
    assert all(app.key_table.set(row, "Node / Element") == str(member["id"])
               for row in app.key_table.get_children())
    assert not reactions.get_children()
    app._clear_result_selection()
    assert {table.set(row, "Element") for row in table.get_children()} == {"1", "2"}
    for node_id, state in ((1, 0), (2, 4)):
        node = nodes[node_id]
        x, y = app.result_canvas.world_to_screen(node["x"], node["y"])
        app.result_canvas._box_start = (x, y)
        app._result_canvas_release(SimpleNamespace(x=x, y=y, state=state))
    assert app._result_selected_nodes == {1, 2}
    assert {reactions.set(row, "Node") for row in reactions.get_children()} == {"1", "2"}
    assert not table.get_children()
    app._clear_result_selection()
    items = {}
    for row in table.get_children():
        items.setdefault(table.set(row, "Element"), row)
    table.selection_set(items["1"], items["2"])
    monkeypatch.setattr(app, "focus_get", lambda: table)
    app._select_result_row(table, "Member results")
    assert app.graphical_canvas.selection.elements == {1, 2}
    assert not app._result_selected_elements

    app._result_column_filters[(str(app.key_table), "Aspect")] = {"Moment min", "Moment max"}
    app._apply_result_filters()
    assert {app.key_table.set(row, "Aspect") for row in app.key_table.get_children()} == {
        "Moment min", "Moment max"}
    app._sort_result_table(app.key_table, "Value")
    values = [float(app.key_table.set(row, "Value")) for row in app.key_table.get_children()]
    assert values == sorted(values)


def test_result_column_filter_dialog_supports_multiple_values(app):
    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f4.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.show_view("Results")
    app.update()
    table = app.result_tables["Displacements"]
    app._filter_result_column(table)
    dialog = next(child for child in app.winfo_children() if isinstance(child, tk.Toplevel))
    picker = next(child for child in dialog.winfo_children() if isinstance(child, ttk.Combobox))
    picker.set("Node")
    picker.event_generate("<<ComboboxSelected>>")
    frame = next(child for child in dialog.winfo_children()
                 if any(isinstance(item, tk.Listbox) for item in child.winfo_children()))
    values = next(item for item in frame.winfo_children() if isinstance(item, tk.Listbox))
    controls = next(child for child in dialog.winfo_children()
                    if any(isinstance(item, tk.Button) and item.cget("text") == "Apply"
                           for item in child.winfo_children()))
    next(item for item in controls.winfo_children() if item.cget("text") == "Clear").invoke()
    app.update()
    for index in range(values.size()):
        if values.get(index)[4:] in ("1", "2"):
            box = values.bbox(index)
            values.event_generate("<Button-1>", x=5, y=box[1] + box[3] // 2)
    next(item for item in controls.winfo_children() if item.cget("text") == "Apply").invoke()
    assert {table.set(row, "Node") for row in table.get_children()} == {"1", "2"}


def test_result_column_menu_search_and_sort_preserves_hidden_choices(app):
    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f4.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.show_view("Results")
    app.update()
    table = app.result_tables["Displacements"]
    table.tk.call(table.heading("Node", "command"))
    dialog = next(child for child in app.winfo_children() if isinstance(child, tk.Toplevel))
    entry = next(child for child in dialog.winfo_children() if isinstance(child, ttk.Entry)
                 and not isinstance(child, ttk.Combobox))
    entry.insert(0, "3")
    entry.event_generate("<KeyRelease>")
    frame = next(child for child in dialog.winfo_children()
                 if any(isinstance(item, tk.Listbox) for item in child.winfo_children()))
    values = next(item for item in frame.winfo_children() if isinstance(item, tk.Listbox))
    assert values.get(0) == "[x] 3" and values.size() == 1
    controls = next(child for child in dialog.winfo_children()
                    if any(isinstance(item, tk.Button) and item.cget("text") == "Clear"
                           for item in child.winfo_children()))
    next(item for item in controls.winfo_children() if item.cget("text") == "Clear").invoke()
    sort_controls = next(child for child in dialog.winfo_children()
                         if any(isinstance(item, tk.Button) and item.cget("text") == "Sort descending"
                                for item in child.winfo_children()))
    next(item for item in sort_controls.winfo_children()
         if item.cget("text") == "Sort descending").invoke()
    nodes = [int(table.set(row, "Node")) for row in table.get_children()]
    assert set(nodes) == {1, 2}
    assert nodes == sorted(nodes, reverse=True)


def test_result_image_saves_as_eps(app, tmp_path, monkeypatch):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f2.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.show_view("Results")
    app.update()
    image = tmp_path / "results.eps"
    monkeypatch.setattr("anastruct_builder.app.filedialog.asksaveasfilename",
                        lambda **_: str(image))
    app._save_result_image()
    assert image.read_bytes().startswith(b"%!PS-Adobe")


def test_result_image_uses_selected_format_without_extension(app, tmp_path, monkeypatch):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f2.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.show_view("Results")
    app.update()

    def choose_svg(**options):
        options["typevariable"].set("SVG image")
        return str(tmp_path / "diagram")

    monkeypatch.setattr("anastruct_builder.app.filedialog.asksaveasfilename", choose_svg)
    errors = []
    monkeypatch.setattr("anastruct_builder.app.messagebox.showerror",
                        lambda *args, **kwargs: errors.append(args))
    app._save_result_image()
    assert not errors
    assert (tmp_path / "diagram.svg").is_file()


@pytest.mark.parametrize("extension", ["png", "svg"])
def test_result_image_saves_visible_drawing_with_title(app, tmp_path, monkeypatch, extension):
    from PIL import Image

    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f4.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.result_combination.set(analysis_label(app, "Combination", 1))
    app.result_field.set("Loads")
    app._show_result_details()
    app.show_view("Results")
    app.update()
    image = tmp_path / f"results.{extension}"
    monkeypatch.setattr("anastruct_builder.app.filedialog.asksaveasfilename",
                        lambda **_: str(image))
    errors = []
    monkeypatch.setattr("anastruct_builder.app.messagebox.showerror",
                        lambda *args, **kwargs: errors.append(args))
    app._save_result_image()
    assert not errors
    if extension == "png":
        with Image.open(image) as saved:
            assert saved.size == (app.result_canvas.widget.winfo_width(),
                                  app.result_canvas.widget.winfo_height())
            assert saved.convert("RGB").getextrema() != ((255, 255),) * 3
            width, height = saved.size
            center = saved.convert("RGB").crop((width // 4, height // 3,
                                                3 * width // 4, 2 * height // 3))
            assert center.getextrema() != ((255, 255),) * 3
    else:
        svg = image.read_text(encoding="utf-8")
        assert "<svg" in svg and "1 - 1.2 UDL + 1.5 point" in svg
        assert "Loads (kN, kN/m, kN m)" in svg and "scaled" not in svg


def test_result_load_diagram_and_filled_force_diagrams(app):
    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f4.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.result_combination.set(analysis_label(app, "Combination", 1))
    app.result_field.set("Loads")
    app._show_result_details()
    app.show_view("Results")
    app.update()
    canvas = app.result_canvas.widget
    assert any("qy -12" in canvas.itemcget(item, "text")
               for item in canvas.find_withtag("member_load") if canvas.type(item) == "text")
    assert any("Fy -18" in canvas.itemcget(item, "text")
               for item in canvas.find_withtag("nodal_load") if canvas.type(item) == "text")
    assert not canvas.find_withtag("result_fill")
    assert "1 - 1.2 UDL + 1.5 point" in canvas.itemcget(
        canvas.find_withtag("result_title")[0], "text")
    app.result_filled.set(True)
    for field in ("Axial force", "Shear force", "Bending moment"):
        app.result_field.set(field)
        app._show_result_details()
        if field != "Axial force":
            assert canvas.find_withtag("result_fill")
        assert "scaled" not in canvas.itemcget(canvas.find_withtag("result_title")[0], "text")
    app.result_filled.set(False)
    app._show_result_details()
    assert not canvas.find_withtag("result_fill")


def test_result_load_diagram_resolves_inclined_combined_loads(app):
    project = json.loads((FIXTURES / "f4.project.json").read_text(encoding="utf-8"))
    project["nodes"][1]["y"] = 4
    app.shell = ProjectShell(project)
    app.refresh()
    app.solve()
    app.result_combination.set(analysis_label(app, "Combination", 1))
    app.result_field.set("Loads")
    app._show_result_details()
    canvas = app.result_canvas.widget
    labels = [canvas.itemcget(item, "text") for item in canvas.find_withtag("member_load")
              if canvas.type(item) == "text"]
    assert sorted(labels) == sorted(["normal -7.2 kN/m", "normal -7.2 kN/m",
                                     "axial -9.6 kN/m", "axial 9.6 kN/m"])


def test_result_canvas_right_click_menu_does_not_interrupt_panning(app, monkeypatch):
    menus = []

    class Menu:
        def __init__(self, *_args, **_kwargs):
            self.commands = []
            menus.append(self)

        def add_command(self, **kwargs):
            self.commands.append(kwargs)

        def tk_popup(self, *_args):
            pass

        def grab_release(self):
            pass

    monkeypatch.setattr("anastruct_builder.app.tk.Menu", Menu)
    start = SimpleNamespace(x=10, y=10, x_root=10, y_root=10)
    app._result_canvas_right_press(start)
    app._result_canvas_right_release(start)
    assert menus[0].commands[0]["label"] == "Save image..."
    app._result_canvas_right_press(start)
    app._result_canvas_right_drag(SimpleNamespace(x=30, y=10))
    app._result_canvas_right_release(start)
    assert len(menus) == 1


def test_negative_sagging_moment_is_plotted_on_tension_side(app):
    project = json.loads((FIXTURES / "f2.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / "f2.results.json").read_text(encoding="utf-8"))
    app.shell = ProjectShell(project)
    app._last_results = results
    app.refresh()
    app.result_combination.set(analysis_label(app, "Combination", results["combinations"][0]["combination_id"]))
    app.result_field.set("Bending moment")
    app._show_result_details()
    app.update()

    member = results["combinations"][0]["members"][0]
    middle = min(member["stations"], key=lambda station: abs(station["x"] - member["length"] / 2))
    assert middle["moment"] < 0
    line = next(item for item in app.result_canvas.widget.find_withtag("result")
                if app.result_canvas.widget.type(item) == "line")
    coords = app.result_canvas.widget.coords(line)
    center_y = app.result_canvas.world_to_screen(0, 0)[1]
    assert coords[len(coords) // 2 + 1] > center_y


def test_loads_preview_fits_project_when_opened(app, project):
    app.shell = ProjectShell(project)
    app.refresh()
    app.show_view("Loads")
    app.update()
    preview = app.preview_canvases[-1]
    assert any(isinstance(widget, tk.Frame)
               and widget.cget("background") == "#cbd5e1"
               for widget in app.load_case_table.master.winfo_children())
    xs = [node["x"] for node in project["nodes"]]
    ys = [node["y"] for node in project["nodes"]]
    corners = [preview.world_to_screen(x, y)
               for x in (min(xs), max(xs)) for y in (min(ys), max(ys))]
    assert all(40 <= x <= preview.widget.winfo_width() - 40 for x, _y in corners), (
        corners, preview.widget.winfo_width(), preview.widget.winfo_height(),
        preview.viewport.scale, preview.viewport.offset_x, preview.viewport.offset_y)
    assert all(40 <= y <= preview.widget.winfo_height() - 40 for _x, y in corners)


def test_local_axes_and_preview_mouse_navigation(app, project):
    app.shell = ProjectShell(project)
    app.refresh()
    app.local_axes.set(True)
    app._toggle_local_axes()
    app.show_view("Geometry")
    app.update()
    canvas = app.preview_canvases[0]
    assert canvas.widget.find_withtag("local_axes")
    coords = canvas.widget.coords(canvas.widget.find_withtag("local_x_1")[0])
    assert coords[2] > coords[0] and coords[3] == coords[1]
    old = canvas.world_to_screen(0, 0)
    canvas.widget.event_generate("<ButtonPress-2>", x=100, y=100)
    canvas.widget.event_generate("<B2-Motion>", x=120, y=110)
    app.update()
    assert canvas.world_to_screen(0, 0) == pytest.approx((old[0] + 20, old[1] + 10))
    anchor = canvas.screen_to_world(90, 80)
    scale = canvas.viewport.scale
    canvas.widget.event_generate("<MouseWheel>", x=90, y=80, delta=120)
    app.update()
    assert canvas.viewport.scale > scale
    assert canvas.screen_to_world(90, 80) == pytest.approx(anchor)
    app.local_axes.set(False)
    app._toggle_local_axes()
    assert not canvas.widget.find_withtag("local_axes")


@pytest.mark.parametrize("collection, selection_kind, label", [
    ("supports", "nodes", "node id (comma separated)"),
    ("nodal_loads", "nodes", "node id (comma separated)"),
    ("member_loads", "elements", "element id (comma separated)"),
])
def test_assignment_forms_prefill_selection_and_accept_modified_lists(app, project, collection,
                                                                     selection_kind, label):
    project["nodes"].append({"id": 3, "x": 4, "y": 0})
    project["elements"].append({**project["elements"][0], "id": 2, "node_i": 2, "node_j": 3})
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    app.shell = ProjectShell(project)
    app.refresh()
    getattr(app.graphical_canvas.selection, selection_kind).update((1, 2))
    observed = []
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        field_label = next(w for w in dialog.winfo_children()
                           if isinstance(w, tk.Label) and w.cget("text") == label)
        entry = dialog.grid_slaves(row=field_label.grid_info()["row"], column=1)[0]
        observed.append(entry.get())
        entry.delete(0, "end")
        entry.insert(0, "2, 1" if collection == "member_loads" else "2, 3")
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(20, submit)
    app._edit_item(collection)
    assert observed == ["1, 2"]
    field = "element_id" if collection == "member_loads" else "node_id"
    assert [row[field] for row in app.shell.project[collection]] == (
        [2, 1] if collection == "member_loads" else [2, 3])
    app.undo()
    assert not app.shell.project[collection]


def dialog_field(dialog, label):
    field_label = next(w for w in dialog.winfo_children()
                       if isinstance(w, tk.Label) and w.cget("text") == label)
    return dialog.grid_slaves(row=field_label.grid_info()["row"], column=1)[0]


@pytest.mark.parametrize("tool, collection, selection_kind, target_label", [
    ("Nodal load", "nodal_loads", "nodes", "node id (comma separated)"),
    ("Member load", "member_loads", "elements", "element id (comma separated)"),
])
@pytest.mark.parametrize("active_case, expected_case", [("2: Wind", 2), ("All", 1)])
def test_load_toolbar_opens_form_with_active_case(app, project, tool, collection,
                                                  selection_kind, target_label,
                                                  active_case, expected_case):
    project["load_cases"] = [{"id": 1, "name": "Dead"}, {"id": 2, "name": "Wind"}]
    app.shell = ProjectShell(project)
    app.refresh()
    app.canvas_case.set(active_case)
    app._change_canvas_case()
    getattr(app.graphical_canvas.selection, selection_kind).add(1)
    observed = []
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        observed.extend((dialog_field(dialog, target_label).get(),
                         dialog_field(dialog, "case id").get()))
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(20, submit)
    app.tool_buttons[tool].invoke()
    assert observed == ["1", str(expected_case)]
    assert app.shell.project[collection][0]["case_id"] == expected_case
    assert app._mode == "Select"
    app.undo()
    assert not app.shell.project[collection]


@pytest.mark.parametrize("tool, preset, restraints", [
    ("Support", "Pinned", ("fixed", "fixed", "free")),
    ("Pin support", "Pinned", ("fixed", "fixed", "free")),
    ("Roller Y", "Roller Y", ("free", "fixed", "free")),
    ("Roller X", "Roller X", ("fixed", "free", "free")),
])
def test_support_toolbar_opens_form_with_preset(app, project, tool, preset, restraints):
    app.shell = ProjectShell(project)
    app.refresh()
    app.graphical_canvas.selection.nodes.update((1, 2))
    observed = []
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        observed.extend(dialog_field(dialog, label).get() for label in (
            "Support preset", "node id (comma separated)", "X restraint",
            "Y restraint", "rotation"))
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(20, submit)
    app.tool_buttons[tool].invoke()
    assert observed == [preset, "1, 2", *restraints]
    assert [(s["x"], s["y"], s["rotation"]) for s in app.shell.project["supports"]] == [
        restraints, restraints]
    assert app._mode == "Select"
    assert app.tool_buttons[tool].cget("bg") == "white"
    app.undo()
    assert not app.shell.project["supports"]


def test_roller_shortcut_works_without_selection_and_remains_active_for_canvas(app, project):
    app.shell = ProjectShell(project)
    app.refresh()
    app.graphical_canvas.selection.clear()
    observed = []
    def close_empty_form():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        observed.append(dialog_field(dialog, "node id (comma separated)").get())
        dialog.destroy()
    app.after(20, close_empty_form)
    app.tool_buttons["Roller Y"].invoke()
    assert app._mode == "Support"

    def submit_canvas_form():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        observed.append(dialog_field(dialog, "Support preset").get())
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(20, submit_canvas_form)
    sx, sy = app.graphical_canvas.world_to_screen(0, 0)
    app.graphical_canvas._box_start = (sx, sy)
    app._canvas_release(SimpleNamespace(x=sx, y=sy, state=0))
    assert observed == ["", "Roller Y"]
    support = app.shell.project["supports"][0]
    assert (support["node_id"], support["x"], support["y"], support["rotation"]) == (
        1, "free", "fixed", "free")
    assert app._mode == "Select"
    empty = SimpleNamespace(x=sx + 120, y=sy - 120, state=0)
    app._canvas_press(empty)
    app._canvas_release(empty)
    assert len(app.shell.project["nodes"]) == 2
    assert len(app.shell.project["supports"]) == 1


def test_node_dialog_support_assignment_returns_to_select(app, project):
    app.shell = ProjectShell(project)
    app.refresh()
    app.set_mode("Node")
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        dialog_field(dialog, "Support").set("Yes")
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(20, submit)
    app._edit_node_coordinates(1)
    assert app.shell.project["supports"][0]["node_id"] == 1
    assert app._mode == "Select"


def test_editing_existing_load_keeps_its_case(app, project):
    project["load_cases"] = [{"id": 1, "name": "Dead"}, {"id": 2, "name": "Wind"}]
    project["nodal_loads"] = [{"id": 1, "case_id": 1, "node_id": 1,
                               "fx": 0, "fy": 1, "mz": 0}]
    app.shell = ProjectShell(project)
    app.refresh()
    app.canvas_case.set("2: Wind")
    app._change_canvas_case()
    observed = []
    def close():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        observed.append(dialog_field(dialog, "case id").get())
        dialog.destroy()
    app.after(20, close)
    app._edit_item("nodal_loads", 1)
    assert observed == ["1"]


def test_section_assignment_prefills_and_updates_multiple_elements(app, project):
    project["nodes"].append({"id": 3, "x": 4, "y": 0})
    project["elements"].append({**project["elements"][0], "id": 2, "node_i": 2, "node_j": 3})
    project["sections"].append({**project["sections"][0], "id": 2, "name": "Other"})
    app.shell = ProjectShell(project)
    app.refresh()
    app.graphical_canvas.selection.elements = {1, 2}
    observed = []
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        entry = next(w for w in dialog.winfo_children()
                     if isinstance(w, ttk.Entry) and not isinstance(w, ttk.Combobox))
        observed.append(entry.get())
        next(w for w in dialog.winfo_children() if isinstance(w, ttk.Combobox)).current(1)
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
    app.after(20, submit)
    app.set_mode("Node")
    app._assign_section()
    assert observed == ["1, 2"]
    assert [e["section_id"] for e in app.shell.project["elements"]] == [2, 2]
    assert app._mode == "Select"
    app.undo()
    assert app.shell.project == project


def test_dialog_center_uses_application_bounds_including_negative_monitor_coordinates(app):
    positions = []
    dialog = SimpleNamespace(update_idletasks=lambda: None,
                             winfo_reqwidth=lambda: 300, winfo_reqheight=lambda: 200,
                             geometry=positions.append)
    parent = SimpleNamespace(update_idletasks=lambda: None, winfo_rootx=lambda: -1600,
                             winfo_rooty=lambda: 120, winfo_width=lambda: 1200,
                             winfo_height=lambda: 800)
    Phase1App._center_dialog(parent, dialog)
    assert positions == ["=+-1150+420"]
    actual = tk.Toplevel(app)
    try:
        app._center_dialog(actual)
        app.update()
        expected_x = app.winfo_rootx() + (app.winfo_width() - actual.winfo_reqwidth()) // 2
        expected_y = app.winfo_rooty() + (app.winfo_height() - actual.winfo_reqheight()) // 2
        assert actual.winfo_x() == expected_x
        assert actual.winfo_y() == expected_y
        Phase1App._center_dialog(parent, actual)
        app.update()
        assert actual.winfo_x() == -1600 + (1200 - actual.winfo_reqwidth()) // 2
        assert actual.winfo_y() == 120 + (800 - actual.winfo_reqheight()) // 2
    finally:
        actual.destroy()


def test_invalid_batch_load_assignment_does_not_partially_apply(app, project, monkeypatch):
    project["load_cases"] = [{"id": 1, "name": "Dead"}]
    app.shell = ProjectShell(project)
    app.refresh()
    errors = []
    monkeypatch.setattr("anastruct_builder.app.messagebox.showerror",
                        lambda title, message, **kwargs: errors.append(message))
    def submit():
        dialog = next(w for w in app.winfo_children() if isinstance(w, tk.Toplevel))
        label = next(w for w in dialog.winfo_children()
                     if isinstance(w, tk.Label) and w.cget("text") == "node id (comma separated)")
        entry = dialog.grid_slaves(row=label.grid_info()["row"], column=1)[0]
        entry.delete(0, "end")
        entry.insert(0, "1, 999")
        next(w for w in dialog.winfo_children()
             if isinstance(w, tk.Button) and w.cget("text") == "Save").invoke()
        dialog.destroy()
    app.after(20, submit)
    app.set_mode("Nodal load")
    app._edit_item("nodal_loads")
    assert errors
    assert app.shell.project == project
    assert app._mode == "Nodal load"


@pytest.mark.parametrize("mode, expected", [
    ("Draw", [(0, 0), (2, 0)]), ("Element", [(2, 0), (0, 0)]),
])
def test_click_draw_orders_members_but_element_tool_keeps_click_order(app, project, mode, expected):
    project["elements"] = []
    app.shell = ProjectShell(project)
    app.refresh()
    app.set_mode(mode)
    click_canvas(app, 2, 0)
    click_canvas(app, 0, 0)
    result = app.shell.project
    nodes = {n["id"]: n for n in result["nodes"]}
    member = result["elements"][0]
    assert [(nodes[member[key]]["x"], nodes[member[key]]["y"])
            for key in ("node_i", "node_j")] == expected


@pytest.mark.parametrize("button", [2, 3])
def test_model_mouse_drag_pans_and_wheel_zooms(app, project, button):
    app.shell = ProjectShell(project)
    app.refresh()
    app.update()
    canvas = app.graphical_canvas
    old = canvas.world_to_screen(0, 0)
    canvas.widget.event_generate(f"<ButtonPress-{button}>", x=100, y=100)
    canvas.widget.event_generate(f"<B{button}-Motion>", x=140, y=120)
    canvas.widget.event_generate(f"<ButtonRelease-{button}>", x=140, y=120)
    app.update()
    assert canvas.world_to_screen(0, 0) == pytest.approx((old[0] + 40, old[1] + 20))
    anchor = canvas.screen_to_world(90, 80, snap=False)
    scale = canvas.viewport.scale
    canvas.widget.event_generate("<MouseWheel>", x=90, y=80, delta=120)
    app.update()
    assert canvas.viewport.scale == pytest.approx(scale * 1.1)
    assert canvas.screen_to_world(90, 80, snap=False) == pytest.approx(anchor)


def test_multi_node_table_delete_removes_whole_selection_with_one_confirmation(app, project, monkeypatch):
    app.shell = ProjectShell(project)
    app.refresh()
    confirmations = []
    def confirm(*args, **kwargs):
        confirmations.append(args[0])
        return True
    monkeypatch.setattr("anastruct_builder.app.messagebox.askyesno", confirm)
    app.node_table.selection_set(app.node_table.get_children())
    app._delete_selected(app.node_table, "nodes")
    assert confirmations == ["Delete"]
    assert not app.shell.project["nodes"]
    assert not app.shell.project["elements"]
    app.undo()
    assert app.shell.project == project
