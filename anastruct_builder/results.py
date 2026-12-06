"""Phase 6 processing for stored C3 analysis results."""

from __future__ import annotations

import csv
import html
import io
import json
import math
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.image import imread


FORCE_FIELDS = ("axial", "shear", "moment")
DIAGRAM_FIELDS = ("axial", "shear", "moment", "deflection", "extension")


class ResultsError(ValueError):
    """A result document or processing request is invalid."""


def _combination(results: dict[str, Any], combination_id: int) -> dict[str, Any]:
    for row in results.get("combinations", []):
        if row["combination_id"] == combination_id:
            return row
    raise ResultsError(f"Unknown combination ID: {combination_id}")


def reaction_table(results: dict[str, Any], combination_id: int) -> list[dict[str, Any]]:
    combination = _combination(results, combination_id)
    return deepcopy(combination["reactions"])


def displacement_table(results: dict[str, Any], combination_id: int) -> list[dict[str, Any]]:
    combination = _combination(results, combination_id)
    return deepcopy(combination["displacements"])


def member_force_table(
    results: dict[str, Any],
    combination_id: int,
    element_id: int | None = None,
) -> list[dict[str, Any]]:
    combination = _combination(results, combination_id)
    rows = []
    for member in combination["members"]:
        if element_id is not None and member["element_id"] != element_id:
            continue
        for station in member["stations"]:
            row = {"combination_id": combination_id, "element_id": member["element_id"]}
            row.update(station)
            rows.append(row)
    return rows


member_station_table = member_force_table
station_table = member_force_table
get_reaction_table = reaction_table
get_reactions_table = reaction_table
get_displacement_table = displacement_table
get_displacements_table = displacement_table
get_member_table = member_force_table
get_member_station_table = member_force_table
get_member_force_table = member_force_table


def member_extrema_table(
    results: dict[str, Any],
    combination_id: int,
    element_id: int | None = None,
) -> list[dict[str, Any]]:
    combination = _combination(results, combination_id)
    rows = []
    for member in combination["members"]:
        if element_id is not None and member["element_id"] != element_id:
            continue
        for field in DIAGRAM_FIELDS:
            for kind in ("min", "max"):
                extreme = member["extrema"][field][kind]
                rows.append({
                    "combination_id": combination_id,
                    "element_id": member["element_id"],
                    "field": field,
                    "kind": kind,
                    "value": extreme["value"],
                    "x": extreme["x"],
                })
    return rows


get_member_extrema_table = member_extrema_table
get_member_extrema = member_extrema_table


def _filter_combination_ids(
    results: dict[str, Any],
    combination_ids: Iterable[int] | None,
) -> list[dict[str, Any]]:
    if combination_ids is None:
        return results["combinations"]
    allowed = set(combination_ids)
    return [row for row in results["combinations"] if row["combination_id"] in allowed]


def key_results(
    results: dict[str, Any],
    fields: Iterable[str] = FORCE_FIELDS,
    combination_ids: Iterable[int] | None = None,
    element_ids: Iterable[int] | None = None,
) -> dict[str, dict[str, Any]]:
    allowed_elements = None if element_ids is None else set(element_ids)
    output: dict[str, dict[str, Any]] = {}
    for field in fields:
        if field not in DIAGRAM_FIELDS:
            raise ResultsError(f"Unknown result field: {field}")
        for kind in ("min", "max"):
            candidates = []
            for combination in _filter_combination_ids(results, combination_ids):
                for member in combination["members"]:
                    if allowed_elements is not None and member["element_id"] not in allowed_elements:
                        continue
                    extreme = member["extrema"][field][kind]
                    candidates.append({
                        "combination_id": combination["combination_id"],
                        "element_id": member["element_id"],
                        "x": extreme["x"],
                        "value": extreme["value"],
                    })
            if not candidates:
                continue
            compare = min if kind == "min" else max
            winner = compare(candidates, key=lambda row: row["value"])
            output[f"{field}_{kind}"] = winner
    return output


get_key_results = key_results
governing_results = key_results
get_governing_results = key_results


def result_envelope(
    results: dict[str, Any],
    fields: Iterable[str] = FORCE_FIELDS,
    combination_ids: Iterable[int] | None = None,
    element_ids: Iterable[int] | None = None,
) -> dict[str, dict[str, Any]]:
    envelope: dict[str, dict[str, Any]] = {}
    for field in fields:
        key = key_results(results, (field,), combination_ids, element_ids)
        envelope[field] = {
            "min": key.get(f"{field}_min"),
            "max": key.get(f"{field}_max"),
        }
    return envelope


get_envelope = result_envelope
get_result_envelope = result_envelope


def get_station_diagram(
    results: dict[str, Any],
    combination_id: int,
    element_id: int,
    field: str,
) -> list[dict[str, float]]:
    if field not in DIAGRAM_FIELDS:
        raise ResultsError(f"Unknown diagram field: {field}")
    combination = _combination(results, combination_id)
    for member in combination["members"]:
        if member["element_id"] == element_id:
            return [{"x": station["x"], "value": station[field]} for station in member["stations"]]
    raise ResultsError(f"Unknown element ID: {element_id}")


station_diagram = get_station_diagram
get_diagram = get_station_diagram
diagram_data = get_station_diagram


def export_csv(rows: Iterable[dict[str, Any]], path: str | Path) -> Path:
    row_list = [deepcopy(row) for row in rows]
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = []
    for row in row_list:
        for key in row:
            if key not in fields:
                fields.append(key)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(row_list)
    return target


def export_results_csv(
    results: dict[str, Any],
    directory: str | Path,
    combination_ids: Iterable[int] | None = None,
    element_ids: Iterable[int] | None = None,
) -> list[Path]:
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    allowed_elements = None if element_ids is None else set(element_ids)
    exported = []
    for combination in _filter_combination_ids(results, combination_ids):
        cid = combination["combination_id"]
        reactions = [row for row in reaction_table(results, cid)]
        displacement = [row for row in displacement_table(results, cid)]
        export_csv(reactions, target / f"reactions_{cid}.csv")
        export_csv(displacement, target / f"displacements_{cid}.csv")
        stations = member_force_table(results, cid)
        extrema = member_extrema_table(results, cid)
        if allowed_elements is not None:
            stations = [row for row in stations if row["element_id"] in allowed_elements]
            extrema = [row for row in extrema if row["element_id"] in allowed_elements]
        exported.extend([
            export_csv(stations, target / f"member_stations_{cid}.csv"),
            export_csv(extrema, target / f"member_extrema_{cid}.csv"),
        ])
    if combination_ids is None:
        for case in results.get("load_cases", []):
            cid = case["case_id"]
            case_results = {"combinations": [{**case, "combination_id": cid}]}
            stations = member_force_table(case_results, cid)
            extrema = member_extrema_table(case_results, cid)
            if allowed_elements is not None:
                stations = [row for row in stations if row["element_id"] in allowed_elements]
                extrema = [row for row in extrema if row["element_id"] in allowed_elements]
            for rows in (stations, extrema):
                for row in rows:
                    row["case_id"] = row.pop("combination_id")
            for name, rows in (("reactions", case["reactions"]),
                               ("displacements", case["displacements"]),
                               ("member_stations", stations), ("member_extrema", extrema)):
                exported.append(export_csv(rows, target / f"case_{cid}_{name}.csv"))
    return exported


export_tables_csv = export_results_csv
export_csv_tables = export_results_csv
export_all_csv = export_results_csv


def export_report(
    results: dict[str, Any],
    path: str | Path,
    project: dict[str, Any] | None = None,
    report_images: dict[str, bytes] | None = None,
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".pdf":
        if project is None:
            raise ResultsError("A project is required for a PDF analysis report")
        _export_pdf_report(results, project, target, report_images or {})
        return target

    lines = [
        "anaStruct Builder - Analysis Results",
        "",
        f"Engine: {results.get('engine', '')}",
        f"Project SHA-256: {results.get('project_sha256', '')}",
        "",
    ]
    if project is not None:
        lines += [f"Project: {project.get('name', '')}", ""]
    for combination in results["combinations"]:
        cid = combination["combination_id"]
        lines.append(f"Combination {cid}")
        lines.append("Reactions")
        lines.append(json.dumps(reaction_table(results, cid), indent=2))
        lines.append("Displacements")
        lines.append(json.dumps(displacement_table(results, cid), indent=2))
        lines.append("Key member extrema")
        lines.append(json.dumps(member_extrema_table(results, cid), indent=2))
        lines.append("")
    for case in results.get("load_cases", []):
        cid = case["case_id"]
        case_results = {"combinations": [{**case, "combination_id": cid}]}
        extrema = member_extrema_table(case_results, cid)
        for row in extrema:
            row["case_id"] = row.pop("combination_id")
        lines += [f"Load case {cid}", "Reactions", json.dumps(case["reactions"], indent=2),
                  "Displacements", json.dumps(case["displacements"], indent=2),
                  "Key member extrema", json.dumps(extrema, indent=2), ""]
    if target.suffix.lower() == ".html":
        body = "<pre>" + html.escape("\n".join(lines)) + "</pre>"
        target.write_text(
            "<!doctype html><html><head><meta charset=\"utf-8\"><title>Results Report</title></head>"
            f"<body>{body}</body></html>",
            encoding="utf-8",
        )
    else:
        target.write_text("\n".join(lines), encoding="utf-8")
    return target


def _report_string(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def _report_table_pages(pdf: PdfPages, title: str, columns: list[str],
                        rows: list[tuple[Any, ...]], page_number: list[int],
                        subtitle: str = "") -> None:
    page_size = 24
    chunks = [rows[index:index + page_size] for index in range(0, len(rows), page_size)] or [[]]
    for page_index, chunk in enumerate(chunks, start=1):
        figure = Figure(figsize=(11.7, 8.3), facecolor="white")
        axes = figure.add_axes((0.045, 0.075, 0.91, 0.78))
        axes.axis("off")
        heading = title if len(chunks) == 1 else f"{title} ({page_index}/{len(chunks)})"
        figure.text(0.05, 0.94, heading, fontsize=17, fontweight="bold", color="#0f172a")
        if subtitle:
            figure.text(0.05, 0.90, subtitle, fontsize=9, color="#64748b")
        table_rows = [[_report_string(value) for value in row] for row in chunk]
        if not table_rows:
            table_rows = [["No records"] + [""] * (len(columns) - 1)]
        table = axes.table(cellText=table_rows, colLabels=columns, loc="upper left",
                           cellLoc="left", colLoc="left", bbox=(0, 0, 1, 1))
        table.auto_set_font_size(False)
        table.set_fontsize(max(6, min(9, 75 / max(len(columns), 1))))
        table.scale(1, 1.35)
        for (row_index, _column_index), cell in table.get_celld().items():
            cell.set_edgecolor("#dbe3ec")
            if row_index == 0:
                cell.set_facecolor("#e8eef5")
                cell.set_text_props(weight="bold", color="#0f172a")
            elif row_index % 2 == 0:
                cell.set_facecolor("#f8fafc")
        page_number[0] += 1
        figure.text(0.95, 0.035, f"Page {page_number[0]}", ha="right",
                    fontsize=8, color="#64748b")
        pdf.savefig(figure)


def _report_diagram(pdf: PdfPages, project: dict[str, Any], title: str,
                    screenshot: bytes | None, loads: dict[str, list[dict[str, Any]]] | None,
                    page_number: list[int]) -> None:
    figure = Figure(figsize=(11.7, 8.3), facecolor="white")
    axes = figure.add_axes((0.04, 0.08, 0.92, 0.78))
    figure.text(0.05, 0.94, title, fontsize=17, fontweight="bold", color="#0f172a")
    if screenshot:
        axes.imshow(imread(io.BytesIO(screenshot), format="png"))
        axes.set_axis_off()
    else:
        _draw_report_geometry(axes, project, loads)
    page_number[0] += 1
    figure.text(0.95, 0.035, f"Page {page_number[0]}", ha="right",
                fontsize=8, color="#64748b")
    pdf.savefig(figure)


def _draw_report_geometry(axes, project: dict[str, Any],
                          loads: dict[str, list[dict[str, Any]]] | None) -> None:
    nodes = {node["id"]: node for node in project["nodes"]}
    if not nodes:
        axes.text(0.5, 0.5, "No geometry", ha="center", va="center",
                  transform=axes.transAxes)
        axes.set_axis_off()
        return
    xs = [node["x"] for node in nodes.values()]
    ys = [node["y"] for node in nodes.values()]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    dimension_offset = span * 0.06
    section_names = {section["id"]: section["name"] for section in project["sections"]}
    for element in project["elements"]:
        first, second = nodes[element["node_i"]], nodes[element["node_j"]]
        dx, dy = second["x"] - first["x"], second["y"] - first["y"]
        length = math.hypot(dx, dy)
        axes.plot((first["x"], second["x"]), (first["y"], second["y"]),
                  color="#475569", linewidth=2.2, zorder=2)
        midpoint = ((first["x"] + second["x"]) / 2, (first["y"] + second["y"]) / 2)
        section_name = section_names.get(element["section_id"], "Unassigned")
        axes.text(*midpoint, f"{element['id']} | {section_name}", color="#9a3412",
                  fontsize=8, ha="center", va="bottom",
                  bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8})
        if length:
            nx, ny = -dy / length, dx / length
            start = (first["x"] + nx * dimension_offset, first["y"] + ny * dimension_offset)
            end = (second["x"] + nx * dimension_offset, second["y"] + ny * dimension_offset)
            axes.annotate("", xy=end, xytext=start,
                          arrowprops={"arrowstyle": "<->", "color": "#94a3b8", "lw": 0.8})
            axes.text((start[0] + end[0]) / 2 + nx * span * 0.015,
                      (start[1] + end[1]) / 2 + ny * span * 0.015,
                      f"{length:.3g} {project['units']['length']}",
                      fontsize=7, color="#64748b", ha="center")
            for node, released in ((first, element["release_i"]),
                                   (second, element["release_j"])):
                if released:
                    axes.scatter([node["x"]], [node["y"]], s=34, facecolors="white",
                                 edgecolors="#9a4a06", linewidths=1.5, zorder=4)

    supports = {support["node_id"]: support for support in project["supports"]}
    for node in nodes.values():
        axes.scatter([node["x"]], [node["y"]], s=22, facecolors="white",
                     edgecolors="#172033", linewidths=1.2, zorder=5)
        axes.text(node["x"], node["y"], f" {node['id']}", color="#1d4ed8",
                  fontsize=8, ha="left", va="bottom", zorder=6)
        support = supports.get(node["id"])
        if support:
            marker = "s" if support["rotation"] == "fixed" and support["x"] == "fixed" and support["y"] == "fixed" else "^"
            axes.scatter([node["x"]], [node["y"]], marker=marker, s=60,
                         color="#44506a", zorder=3)
            axes.text(node["x"], node["y"] - span * 0.025,
                      f"{support['x']}/{support['y']}/{support['rotation']}",
                      fontsize=6, color="#334155", ha="center", va="top")

    if loads:
        nodal_loads = loads.get("nodal_loads", [])
        magnitudes = [math.hypot(load["fx"], load["fy"]) for load in nodal_loads]
        max_magnitude = max(magnitudes, default=0)
        for load in nodal_loads:
            node = nodes[load["node_id"]]
            magnitude = math.hypot(load["fx"], load["fy"])
            if magnitude:
                arrow_length = span * (0.08 + 0.08 * magnitude / max_magnitude)
                axes.annotate("", xy=(node["x"], node["y"]),
                              xytext=(node["x"] - load["fx"] / magnitude * arrow_length,
                                       node["y"] - load["fy"] / magnitude * arrow_length),
                              arrowprops={"arrowstyle": "->", "color": "#dc2626", "lw": 1.5})
                axes.text(node["x"] - load["fx"] / magnitude * arrow_length,
                          node["y"] - load["fy"] / magnitude * arrow_length,
                          f"Fx {load['fx']:g}, Fy {load['fy']:g} {project['units']['force']}",
                          fontsize=6, color="#b91c1c")
        for load in loads.get("member_loads", []):
            element = next(row for row in project["elements"]
                           if row["id"] == load["element_id"])
            first, second = nodes[element["node_i"]], nodes[element["node_j"]]
            dx, dy = second["x"] - first["x"], second["y"] - first["y"]
            length = math.hypot(dx, dy)
            magnitude = math.hypot(load["qx"], load["qy"])
            if not length or not magnitude:
                continue
            ux, uy = load["qx"] / magnitude, load["qy"] / magnitude
            for fraction in (0.2, 0.5, 0.8):
                x = first["x"] + dx * fraction
                y = first["y"] + dy * fraction
                axes.annotate("", xy=(x, y), xytext=(x - ux * span * 0.06,
                                                      y - uy * span * 0.06),
                              arrowprops={"arrowstyle": "->", "color": "#dc2626", "lw": 1.1})
            axes.text((first["x"] + second["x"]) / 2,
                      (first["y"] + second["y"]) / 2 + span * 0.11,
                      f"{magnitude:.3g} {project['units']['force']}/{project['units']['length']}",
                      fontsize=7, color="#b91c1c", ha="center")

    padding = span * 0.2
    axes.set_xlim(min(xs) - padding, max(xs) + padding)
    axes.set_ylim(min(ys) - padding, max(ys) + padding)
    axes.set_aspect("equal", adjustable="datalim")
    axes.grid(True, color="#edf1f5", linewidth=0.5)
    axes.set_xlabel(f"Length ({project['units']['length']})")
    axes.set_ylabel(f"Length ({project['units']['length']})")


def _analysis_summary_rows(result: dict[str, Any], project: dict[str, Any]) -> list[tuple[str, ...]]:
    units = project["units"]
    length_scale = 1000 if units["length"] == "m" else 1
    rows = []

    def add_extreme(label: str, values: list[tuple[float, str]], unit: str) -> None:
        if not values:
            return
        minimum = min(values, key=lambda row: row[0])
        maximum = max(values, key=lambda row: row[0])
        rows.append((label, f"{minimum[0]:.6g} {unit}", minimum[1],
                     f"{maximum[0]:.6g} {unit}", maximum[1]))

    member_fields = (
        ("Axial", "axial", units["force"], 1),
        ("Shear", "shear", units["force"], 1),
        ("Moment", "moment", f"{units['force']} {units['length']}", 1),
        ("Deflection", "deflection", "mm", length_scale),
        ("Extension", "extension", units["length"], 1),
    )
    for label, field, unit, scale in member_fields:
        values = []
        for member in result.get("members", []):
            for kind in ("min", "max"):
                extreme = member["extrema"][field][kind]
                values.append((extreme["value"] * scale,
                               f"Element {member['element_id']}, x={extreme['x']:g} {units['length']}"))
        add_extreme(label, values, unit)

    for field, unit in (("fx", units["force"]), ("fy", units["force"]),
                        ("mz", f"{units['force']} {units['length']}")):
        add_extreme(f"Reaction {field.upper()}", [
            (row[field], f"Node {row['node_id']}") for row in result.get("reactions", [])
        ], unit)
    for field in ("ux", "uy"):
        add_extreme(f"Displacement {field}", [
            (row[field] * length_scale, f"Node {row['node_id']}")
            for row in result.get("displacements", [])
        ], "mm")
    return rows


def _export_pdf_report(results: dict[str, Any], project: dict[str, Any],
                       target: Path, report_images: dict[str, bytes]) -> None:
    from .loads import combined_loads

    units = project["units"]
    used_section_ids = {row["section_id"] for row in project["elements"]
                        if row.get("section_id") is not None}
    used_sections = [row for row in project["sections"] if row["id"] in used_section_ids]
    used_material_ids = {row["material_id"] for row in used_sections}
    used_materials = [row for row in project["materials"] if row["id"] in used_material_ids]
    section_names = {row["id"]: row["name"] for row in used_sections}
    material_names = {row["id"]: row["name"] for row in used_materials}
    case_names = {row["id"]: row["name"] for row in project["load_cases"]}
    combo_names = {row["id"]: row["name"] for row in project["combinations"]}
    page_number = [0]
    with PdfPages(target) as pdf:
        cover = Figure(figsize=(11.7, 8.3), facecolor="white")
        cover.text(0.08, 0.82, "anaStruct Builder", fontsize=18, color="#64748b")
        cover.text(0.08, 0.70, "Structural Analysis Report", fontsize=28,
                   fontweight="bold", color="#0f172a")
        cover.text(0.08, 0.62, project.get("name", "Untitled"), fontsize=17, color="#2563eb")
        cover.text(0.08, 0.52, f"Engine: {results.get('engine', 'unknown')}", fontsize=11)
        cover.text(0.08, 0.47, f"Project SHA-256: {results.get('project_sha256', '')}",
                   fontsize=9, color="#64748b")
        cover.text(0.08, 0.37,
                   f"Nodes: {len(project['nodes'])}    Elements: {len(project['elements'])}    "
                   f"Supports: {len(project['supports'])}",
                   fontsize=12, color="#334155")
        cover.text(0.08, 0.32,
                   f"Units: {units['force']}, {units['length']}    "
                   f"Load cases: {len(project['load_cases'])}    "
                   f"Combinations: {len(project['combinations'])}",
                   fontsize=12, color="#334155")
        pdf.savefig(cover)
        page_number[0] += 1

        subtitle = f"Project units: {units['length']}, {units['force']}"
        tables = [
            ("Node coordinates", ["Node", f"X ({units['length']})", f"Y ({units['length']})"],
             [(row["id"], row["x"], row["y"]) for row in project["nodes"]]),
            ("Element connectivity and releases",
             ["Element", "Node I", "Node J", "Section", "Beta (deg)", "Release I", "Release J"],
             [(row["id"], row["node_i"], row["node_j"],
               section_names.get(row.get("section_id"), "Unassigned"), row["beta_deg"],
               row["release_i"], row["release_j"]) for row in project["elements"]]),
            ("Support definitions",
             ["Support", "Node", "X restraint", "Y restraint", "Rotation", "Spring stiffness"],
             [(row["id"], row["node_id"], row["x"], row["y"], row["rotation"],
               row.get("rotation_stiffness")) for row in project["supports"]]),
            ("Used sections",
             ["Section", "Name", "Material", f"Width ({units['length']})",
              f"Depth ({units['length']})", f"Area ({units['length']}^2)",
              f"Ixx ({units['length']}^4)", f"Iyy ({units['length']}^4)"],
             [(row["id"], row["name"], material_names.get(row["material_id"], row["material_id"]),
               row["width"], row["depth"], row["area"], row["ixx"], row["iyy"])
              for row in used_sections]),
            ("Used materials",
             ["Material", "Name", f"E ({units['force']}/{units['length']}^2)"],
             [(row["id"], row["name"], row["elastic_modulus"]) for row in used_materials]),
            ("Load cases", ["Case", "Name"],
             [(row["id"], row["name"]) for row in project["load_cases"]]),
            ("Nodal loads",
             ["Load", "Case", "Node", f"Fx ({units['force']})", f"Fy ({units['force']})",
              f"Mz ({units['force']} {units['length']})"],
             [(row["id"], f"{row['case_id']}: {case_names.get(row['case_id'], '')}",
               row["node_id"], row["fx"], row["fy"], row["mz"])
              for row in project["nodal_loads"]]),
            ("Member loads",
             ["Load", "Case", "Element", "Direction", f"Value ({units['force']}/{units['length']})"],
             [(row["id"], f"{row['case_id']}: {case_names.get(row['case_id'], '')}",
               row["element_id"], row["direction"], row["value"])
              for row in project["member_loads"]]),
            ("Load combinations", ["Combination", "Name", "Run", "Case factors"],
             [(row["id"], row["name"], row["run"],
               ", ".join(f"{factor['case_id']} ({case_names.get(factor['case_id'], '')}) x "
                         f"{factor['factor']:g}" for factor in row["factors"]))
              for row in project["combinations"]]),
        ]
        for title, columns, rows in tables:
            _report_table_pages(pdf, title, columns, rows, page_number, subtitle)

        _report_diagram(pdf, project, "Basic geometry", report_images.get("geometry"),
                        None, page_number)

        for case in results.get("load_cases", []):
            case_id = case["case_id"]
            case_project = next((row for row in project["load_cases"] if row["id"] == case_id), {})
            factors = [{"case_id": case_id, "factor": 1.0}]
            loads = combined_loads(project, factors)
            _report_diagram(pdf, project, f"Load case {case_id}: {case_project.get('name', '')}",
                            report_images.get(f"case:{case_id}"), loads, page_number)

        for combination in results.get("combinations", []):
            combination_id = combination["combination_id"]
            project_combination = next(
                (row for row in project["combinations"] if row["id"] == combination_id), {})
            loads = combined_loads(project, project_combination.get("factors", []))
            _report_diagram(
                pdf, project, f"Load combination {combination_id}: "
                f"{combo_names.get(combination_id, '')}",
                report_images.get(f"combination:{combination_id}"), loads, page_number)

        analyses = [
            (f"Load case {row['case_id']}: {case_names.get(row['case_id'], '')}", row)
            for row in results.get("load_cases", [])
        ] + [
            (f"Combination {row['combination_id']}: "
             f"{combo_names.get(row['combination_id'], '')}", row)
            for row in results.get("combinations", [])
        ]
        for analysis_name, analysis in analyses:
            _report_table_pages(
                pdf, f"Summary extremes - {analysis_name}",
                ["Quantity", "Minimum", "Minimum location", "Maximum", "Maximum location"],
                _analysis_summary_rows(analysis, project), page_number, subtitle)


def export_plot_svg(
    results: dict[str, Any],
    path: str | Path,
    combination_id: int,
    element_id: int,
    field: str,
) -> Path:
    if field not in DIAGRAM_FIELDS:
        raise ResultsError(f"Unknown diagram field: {field}")
    points = get_station_diagram(results, combination_id, element_id, field)
    xs = [point["x"] for point in points]
    ys = [point["value"] for point in points]
    width, height = 800, 400
    left, right, top, bottom = 60, 40, 30, 50
    plot_w, plot_h = width - left - right, height - top - bottom
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if xmax == xmin:
        xmax = xmin + 1
    if ymax == ymin:
        ymax = ymin + 1
    coords = []
    for x, y in zip(xs, ys):
        sx = left + (x - xmin) / (xmax - xmin) * plot_w
        sy = top + (ymax - y) / (ymax - ymin) * plot_h
        coords.append(f"{sx:.3f},{sy:.3f}")
    polyline_points = " ".join(coords)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="400">'
        f'<rect width="800" height="400" fill="white"/>'
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height-bottom}" stroke="#777"/>'
        f'<line x1="{left}" y1="{height-bottom}" x2="{width-right}" y2="{height-bottom}" stroke="#777"/>'
        f'<polyline points="{polyline_points}" fill="none" stroke="#1565c0" stroke-width="2"/>'
        f'<text x="{left}" y="20">{html.escape(field)} - combination {combination_id}, element {element_id}</text>'
        '</svg>'
    )
    target.write_text(svg, encoding="utf-8")
    return target


export_plot = export_plot_svg


class ResultsProcessor:
    """Read-only processing and export helpers for one C3 result document."""

    def __init__(self, first: dict[str, Any], second: dict[str, Any] | None = None):
        if second is not None:
            first_is_results = "project_sha256" in first or "engine" in first
            second_is_results = "project_sha256" in second or "engine" in second
            if first_is_results and not second_is_results:
                self.results, self.project = first, second
            elif second_is_results and not first_is_results:
                self.project, self.results = first, second
            else:
                raise ResultsError("Expected one C1 project and one C3 results document")
        elif "combinations" in first and ("project_sha256" in first or "engine" in first):
            self.results = deepcopy(first)
            self.project = None
        else:
            raise ResultsError("Expected a C3 results document")

    def get_combination(self, combination_id: int) -> dict[str, Any]:
        return deepcopy(_combination(self.results, combination_id))

    def get_load_case(self, case_id: int) -> dict[str, Any]:
        for row in self.results.get("load_cases", []):
            if row["case_id"] == case_id:
                return deepcopy(row)
        raise ResultsError(f"Unknown load case ID: {case_id}")

    def reactions(self, combination_id: int) -> list[dict[str, Any]]:
        return reaction_table(self.results, combination_id)

    def displacements(self, combination_id: int) -> list[dict[str, Any]]:
        return displacement_table(self.results, combination_id)

    def member_stations(
        self,
        combination_id: int,
        element_id: int | None = None,
    ) -> list[dict[str, Any]]:
        return member_force_table(self.results, combination_id, element_id)

    def member_extrema(
        self,
        combination_id: int,
        element_id: int | None = None,
    ) -> list[dict[str, Any]]:
        return member_extrema_table(self.results, combination_id, element_id)

    def station_diagram(self, combination_id: int, element_id: int, field: str):
        return get_station_diagram(self.results, combination_id, element_id, field)

    def key_results(self, **kwargs):
        return key_results(self.results, **kwargs)

    def envelope(self, **kwargs):
        return result_envelope(self.results, **kwargs)

    def export_csv(self, rows: Iterable[dict[str, Any]], path: str | Path):
        return export_csv(rows, path)

    def export_tables_csv(self, directory: str | Path, **kwargs):
        return export_results_csv(self.results, directory, **kwargs)

    def export_report(self, path: str | Path,
                      report_images: dict[str, bytes] | None = None):
        return export_report(self.results, path, self.project, report_images)

    def export_plot(self, path: str | Path, combination_id: int, element_id: int, field: str):
        return export_plot_svg(self.results, path, combination_id, element_id, field)


ResultProcessor = ResultsProcessor
