"""Extract the supplied workbook's cached F1 inputs without running Excel or macros."""

import json
import sys
from pathlib import Path

from openpyxl import load_workbook

from anastruct_builder.validation import validate


def extract(path: Path) -> dict:
    workbook = load_workbook(path, data_only=True, read_only=True)
    geometry, loads = workbook["Geometry"], workbook["Loads"]
    project = {
        "version": "0.1", "name": "F1 workbook portal", "units": {"length": "m", "force": "kN"},
        "nodes": [], "elements": [], "supports": [], "materials": [], "sections": [],
        "load_cases": [], "member_loads": [], "nodal_loads": [], "combinations": [],
    }
    for row in range(11, 20):
        project["nodes"].append({"id": geometry[f"B{row}"].value,
                                 "x": geometry[f"C{row}"].value / 1000,
                                 "y": geometry[f"D{row}"].value / 1000})
    project["materials"].append({"id": 1, "name": geometry["W11"].value,
                                 "elastic_modulus": geometry["X11"].value * 1000})
    project["sections"].append({
        "id": 1, "name": geometry["Z135"].value, "material_id": 1,
        "width": geometry["AB135"].value / 1000, "depth": geometry["AC135"].value / 1000,
        "area": geometry["AD135"].value / 1e6,
        "ixx": geometry["AE135"].value / 1e12, "iyy": geometry["AF135"].value / 1e12,
    })
    for row in range(11, 19):
        if geometry[f"J{row}"].value != project["sections"][0]["name"]:
            raise ValueError(f"Unexpected section at J{row}")
        if geometry[f"L{row}"].value not in (None, "None"):
            raise ValueError(f"Unsupported release at L{row}")
        project["elements"].append({
            "id": geometry[f"G{row}"].value, "node_i": geometry[f"H{row}"].value,
            "node_j": geometry[f"I{row}"].value, "section_id": 1,
            "beta_deg": geometry[f"K{row}"].value or 0, "release_i": False, "release_j": False,
        })
    for row in (11, 12):
        x, y, rotation = (geometry[f"{col}{row}"].value for col in ("Q", "R", "S"))
        restraint = {"Free": "free", "Restrained": "fixed"}
        project["supports"].append({
            "id": row - 10, "node_id": int(geometry[f"P{row}"].value),
            "x": restraint[x], "y": "fixed" if row == 12 else restraint[y],
            "rotation": "spring" if rotation == "Spring" else restraint[rotation],
            "rotation_stiffness": geometry[f"T{row}"].value if rotation == "Spring" else None,
        })
    for row in range(11, 17):
        case_id = loads[f"D{row}"].value
        project["load_cases"].append({"id": case_id, "name": loads[f"E{row}"].value})
        if loads[f"I{row}"].value != case_id:
            raise ValueError(f"Unexpected load case at I{row}")
        element_ids = [int(value) for value in str(loads[f"J{row}"].value).split()]
        for column, direction in (("K", "global_x"), ("L", "global_y"), ("M", "local_y")):
            value = loads[f"{column}{row}"].value
            if value is not None:
                for element_id in element_ids:
                    project["member_loads"].append({
                        "id": len(project["member_loads"]) + 1, "case_id": case_id,
                        "element_id": element_id, "direction": direction, "value": value,
                    })
    for row in range(11, 15):
        factors = []
        for case_col, factor_col in (("Z", "AA"), ("AB", "AC"), ("AD", "AE"), ("AF", "AG"), ("AH", "AI")):
            case_id = loads[f"{case_col}{row}"].value
            if case_id is not None:
                factors.append({"case_id": case_id, "factor": loads[f"{factor_col}{row}"].value})
        run = loads[f"AJ{row}"].value
        if run not in ("Yes", "No"):
            raise ValueError(f"Unexpected run flag at AJ{row}: {run!r}")
        project["combinations"].append({"id": loads[f"X{row}"].value,
                                        "name": loads[f"Y{row}"].value,
                                        "run": run == "Yes", "factors": factors})
    errors = validate(project)
    if errors:
        raise ValueError("; ".join(errors))
    return project


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python -m scripts.extract_f1 INPUT.xlsm OUTPUT.json")
    output = Path(sys.argv[2])
    if output.exists():
        raise SystemExit(f"Refusing to overwrite {output}")
    output.write_text(json.dumps(extract(Path(sys.argv[1])), indent=2, allow_nan=False) + "\n", encoding="utf-8")
