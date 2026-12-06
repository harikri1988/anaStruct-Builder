"""Rebuild the four reference fixtures with the pinned anaStruct version.

This is a fixture generator, not the Phase 3 solver bridge. It supports only the
specific models defined here and in the extracted F1 project.
"""

import json
import math
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path

from anastruct import LoadCase, LoadCombination, SystemElements

from anastruct_builder.validation import validate
from anastruct_builder.identity import project_hash

FIXTURES = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures"


def beam_project(name):
    return {
        "version": "0.1", "name": name, "units": {"length": "m", "force": "kN"},
        "nodes": [{"id": 1, "x": 0, "y": 0}, {"id": 2, "x": 6, "y": 0}],
        "elements": [{"id": 1, "node_i": 1, "node_j": 2, "section_id": 1,
                      "beta_deg": 0, "release_i": False, "release_j": False}],
        "supports": [
            {"id": 1, "node_id": 1, "x": "fixed", "y": "fixed", "rotation": "free", "rotation_stiffness": None},
            {"id": 2, "node_id": 2, "x": "free", "y": "fixed", "rotation": "free", "rotation_stiffness": None},
        ],
        "materials": [{"id": 1, "name": "Steel", "elastic_modulus": 200000000}],
        "sections": [{"id": 1, "name": "Reference", "material_id": 1, "width": 0.2, "depth": 0.2,
                      "area": 0.01, "ixx": 0.0001, "iyy": 0.0001}],
        "load_cases": [{"id": 1, "name": "UDL"}],
        "member_loads": [{"id": 1, "case_id": 1, "element_id": 1, "direction": "global_y", "value": -10}],
        "nodal_loads": [],
        "combinations": [{"id": 1, "name": "UDL", "run": True, "factors": [{"case_id": 1, "factor": 1}]}],
    }


def projects():
    f1 = json.loads((FIXTURES / "f1.project.json").read_text(encoding="utf-8"))
    f2 = beam_project("F2 simply supported beam")
    f3 = beam_project("F3 spring cantilever")
    f3["nodes"][1]["x"] = 4
    f3["supports"] = [{"id": 1, "node_id": 1, "x": "fixed", "y": "fixed",
                       "rotation": "spring", "rotation_stiffness": 10000}]
    f3["load_cases"] = [{"id": 1, "name": "Tip load"}]
    f3["member_loads"] = []
    f3["nodal_loads"] = [{"id": 1, "case_id": 1, "node_id": 2, "fx": 0, "fy": -10, "mz": 0}]
    f3["combinations"][0]["name"] = "Tip load"
    f4 = beam_project("F4 combinations")
    f4["load_cases"].append({"id": 2, "name": "Point load"})
    f4["nodes"].insert(1, {"id": 3, "x": 3, "y": 0})
    f4["elements"] = [
        {"id": 1, "node_i": 1, "node_j": 3, "section_id": 1, "beta_deg": 0, "release_i": False, "release_j": False},
        {"id": 2, "node_i": 3, "node_j": 2, "section_id": 1, "beta_deg": 0, "release_i": False, "release_j": False},
    ]
    f4["member_loads"].append({"id": 2, "case_id": 1, "element_id": 2, "direction": "global_y", "value": -10})
    f4["nodal_loads"] = [{"id": 1, "case_id": 2, "node_id": 3, "fx": 0, "fy": -12, "mz": 0}]
    f4["combinations"] = [
        {"id": 1, "name": "1.2 UDL + 1.5 point", "run": True,
         "factors": [{"case_id": 1, "factor": 1.2}, {"case_id": 2, "factor": 1.5}]},
        {"id": 2, "name": "point only", "run": False, "factors": [{"case_id": 2, "factor": 1}]},
        {"id": 3, "name": "UDL only", "run": True, "factors": [{"case_id": 1, "factor": 1}]},
    ]
    return {"f1": f1, "f2": f2, "f3": f3, "f4": f4}


def solve_sample(project):
    if version("anastruct") != "1.6.2":
        raise RuntimeError("Fixture generation requires anaStruct 1.6.2")
    errors = validate(project)
    if errors:
        raise ValueError("; ".join(errors))
    nodes = {item["id"]: item for item in project["nodes"]}
    sections = {item["id"]: item for item in project["sections"]}
    materials = {item["id"]: item for item in project["materials"]}
    system = SystemElements(mesh=201)
    elements = {}
    for element in project["elements"]:
        section = sections[element["section_id"]]
        material = materials[section["material_id"]]
        beta = math.radians(element["beta_deg"])
        inertia = section["ixx"] * math.cos(beta) ** 2 + section["iyy"] * math.sin(beta) ** 2
        start, end = nodes[element["node_i"]], nodes[element["node_j"]]
        spring = {}
        if element["release_i"]:
            spring[1] = 0
        if element["release_j"]:
            spring[2] = 0
        elements[element["id"]] = system.add_element(
            [[start["x"], start["y"]], [end["x"], end["y"]]],
            EA=material["elastic_modulus"] * section["area"],
            EI=material["elastic_modulus"] * inertia, spring=spring or None,
        )
    node_map = {node_id: system.find_node_id([node["x"], node["y"]]) for node_id, node in nodes.items()}
    for support in project["supports"]:
        node_id = node_map[support["node_id"]]
        restraint = (support["x"], support["y"], support["rotation"])
        if restraint == ("fixed", "fixed", "fixed"):
            system.add_support_fixed(node_id)
        elif restraint == ("fixed", "fixed", "free"):
            system.add_support_hinged(node_id)
        elif restraint == ("free", "fixed", "free"):
            system.add_support_roll(node_id, direction=2)
        elif restraint == ("fixed", "fixed", "spring"):
            system.add_support_spring(node_id, translation=3, k=support["rotation_stiffness"], roll=False)
        elif restraint == ("free", "fixed", "spring"):
            system.add_support_spring(node_id, translation=3, k=support["rotation_stiffness"], roll=True)
            system.add_support_roll(node_id, direction=2)
        else:
            raise ValueError(f"Unsupported sample support: {restraint}")
    cases = {case["id"]: LoadCase(str(case["id"])) for case in project["load_cases"]}
    seen = set()
    for load in project["member_loads"]:
        key = (load["case_id"], load["element_id"])
        if key in seen:
            raise ValueError(f"Fixture generator does not combine multiple member loads for {key}")
        seen.add(key)
        direction = {"global_x": "x", "global_y": "y", "local_y": "element"}[load["direction"]]
        cases[load["case_id"]].q_load(load["value"], elements[load["element_id"]], direction=direction)
    seen = set()
    for load in project["nodal_loads"]:
        key = (load["case_id"], load["node_id"])
        if key in seen:
            raise ValueError(f"Fixture generator does not combine multiple nodal loads for {key}")
        seen.add(key)
        case, node_id = cases[load["case_id"]], node_map[load["node_id"]]
        case.point_load(node_id, Fx=load["fx"], Fy=load["fy"])
        case.moment_load(node_id, Tz=load["mz"])
    results = {"version": "0.1", "project_sha256": project_hash(project),
               "engine": "anaStruct 1.6.2; mesh=201", "combinations": []}
    for combination in project["combinations"]:
        if not combination["run"]:
            continue
        lc = LoadCombination(combination["name"])
        for factor in combination["factors"]:
            lc.add_load_case(cases[factor["case_id"]], factor["factor"])
        solved = lc.solve(system, force_linear=True)["combination"]
        row = {"combination_id": combination["id"], "reactions": [], "displacements": [], "members": []}
        for support in project["supports"]:
            reaction = solved.reaction_forces[node_map[support["node_id"]]]
            row["reactions"].append({"node_id": support["node_id"], "fx": float(reaction.Fx),
                                     "fy": float(reaction.Fy_neg), "mz": float(reaction.Tz)})
        for node in project["nodes"]:
            displacement = solved.get_node_displacements(node_map[node["id"]])
            row["displacements"].append({"node_id": node["id"], "ux": float(displacement["ux"]),
                                         "uy": float(displacement["uy"]), "rotation": float(displacement["phi_z"])})
        for element in project["elements"]:
            result = solved.get_element_results(elements[element["id"]], verbose=True)
            length = float(result["length"])
            stations = [{"x": length * index / (len(result["M"]) - 1),
                         "axial": float(result["N"][index]), "shear": float(result["Q"][index]),
                         "moment": float(result["M"][index]), "deflection": float(result["wtot"][index]),
                         "extension": float(result["u"][index])} for index in range(len(result["M"]))]
            fields = ("axial", "shear", "moment", "deflection", "extension")
            extrema = {}
            for field in fields:
                minimum = min(stations, key=lambda station: station[field])
                maximum = max(stations, key=lambda station: station[field])
                extrema[field] = {"min": {"value": minimum[field], "x": minimum["x"]},
                                  "max": {"value": maximum[field], "x": maximum["x"]}}
            row["members"].append({"element_id": element["id"], "length": length,
                                   "end_i": {key: stations[0][key] for key in fields[:3]},
                                   "end_j": {key: stations[-1][key] for key in fields[:3]},
                                   "stations": stations, "extrema": extrema})
        results["combinations"].append(row)
    return results


def main():
    for name, project in projects().items():
        if name != "f1":
            (FIXTURES / f"{name}.project.json").write_text(
                json.dumps(project, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        results = solve_sample(deepcopy(project))
        (FIXTURES / f"{name}.results.json").write_text(
            json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"{name}: {len(results['combinations'])} combinations")


if __name__ == "__main__":
    main()
