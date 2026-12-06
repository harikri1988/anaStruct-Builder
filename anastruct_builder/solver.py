"""C2 anaStruct solver bridge."""

import json
import inspect
import math
import subprocess
import sys
from pathlib import Path
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files

from jsonschema import Draft202012Validator

from .identity import project_hash
from .loads import combined_loads
from .units import (_scales, convert_project_units, convert_results_units,
                    to_solver_units)
from .validation import SCHEMA, validate

RESULTS_SCHEMA = json.loads(files("anastruct_builder").joinpath("contracts", "results.schema.json").read_text(encoding="utf-8"))
RESULTS_VALIDATOR = Draft202012Validator(RESULTS_SCHEMA)
MESH_STATIONS = 201
DEFAULT_TIMEOUT_SECONDS = 60.0
SUPPORTED_ANASTRUCT_VERSION = "1.6.2"


class SolverError(ValueError):
    """The project is invalid or could not be solved."""


def validate_results(project: dict, results: dict) -> list[str]:
    errors = [f"{'/'.join(map(str, error.absolute_path)) or '$'}: {error.message}"
              for error in RESULTS_VALIDATOR.iter_errors(results)]
    if errors:
        return sorted(errors)
    if results["project_sha256"] != project_hash(project):
        errors.append("results project hash does not match project")
    combinations = {comb["id"] for comb in project["combinations"] if comb["run"]}
    actual = [comb["combination_id"] for comb in results["combinations"]]
    if len(set(actual)) != len(actual) or set(actual) != combinations:
        errors.append("results combinations do not match enabled combinations")
    if "load_cases" in results:
        actual_cases = [case["case_id"] for case in results["load_cases"]]
        if len(set(actual_cases)) != len(actual_cases) or set(actual_cases) != {
            case["id"] for case in project["load_cases"]
        }:
            errors.append("results load cases do not match project load cases")
    nodes = {node["id"] for node in project["nodes"]}
    support_nodes = {support["node_id"] for support in project["supports"]}
    elements = {element["id"] for element in project["elements"]}
    node_map = {node["id"]: node for node in project["nodes"]}
    lengths = {}
    for element in project["elements"]:
        a, b = node_map[element["node_i"]], node_map[element["node_j"]]
        lengths[element["id"]] = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
    fields = ("axial", "shear", "moment", "deflection", "extension")
    rows = [("combination", row["combination_id"], row) for row in results["combinations"]]
    rows += [("load case", row["case_id"], row) for row in results.get("load_cases", [])]
    for kind, result_id, combination in rows:
        for key, id_key, expected in (("reactions", "node_id", support_nodes),
                                      ("displacements", "node_id", nodes),
                                      ("members", "element_id", elements)):
            ids = [row[id_key] for row in combination[key]]
            if len(set(ids)) != len(ids) or set(ids) != expected:
                errors.append(f"{kind} {result_id}: invalid {key} IDs")
        for member in combination["members"]:
            expected_length = lengths.get(member["element_id"])
            if expected_length is not None and not math.isclose(member["length"], expected_length, rel_tol=1e-5, abs_tol=1e-6):
                errors.append(f"element {member['element_id']}: length does not match project")
            stations = member["stations"]
            positions = [station["x"] for station in stations]
            if (any(a >= b for a, b in zip(positions, positions[1:]))
                    or not math.isclose(positions[0], 0, abs_tol=1e-12)
                    or not math.isclose(positions[-1], member["length"], rel_tol=1e-10)):
                errors.append(f"element {member['element_id']}: invalid station positions")
            for field in fields:
                for extreme, function in (("min", min), ("max", max)):
                    value = function(stations, key=lambda station: station[field])
                    if member["extrema"][field][extreme] != {"x": value["x"], "value": value[field]}:
                        errors.append(f"element {member['element_id']}: invalid {field} {extreme}")
            for end, station in (("end_i", stations[0]), ("end_j", stations[-1])):
                if member[end] != {key: station[key] for key in fields[:3]}:
                    errors.append(f"element {member['element_id']}: invalid {end}")

    def finite(value, path):
        if isinstance(value, float) and not math.isfinite(value):
            errors.append(f"{path}: non-finite number")
        elif isinstance(value, dict):
            for key, child in value.items():
                finite(child, f"{path}/{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                finite(child, f"{path}/{index}")

    finite(results, "$")
    return sorted(errors)


def _engine_name() -> str:
    try:
        engine_version = version("anastruct")
    except PackageNotFoundError as exc:
        raise SolverError("anaStruct is not installed") from exc
    if engine_version != SUPPORTED_ANASTRUCT_VERSION:
        raise SolverError(
            f"anaStruct {SUPPORTED_ANASTRUCT_VERSION} is required; "
            f"found {engine_version}"
        )
    return f"anaStruct {engine_version}; mesh={MESH_STATIONS}"


def _solve_project(project: dict) -> dict:
    canonical = to_solver_units(project)
    results = _solve_project_canonical(canonical)
    results["project_sha256"] = project_hash(project)
    convert_results_units(results, project["units"]["length"], project["units"]["force"])
    errors = validate_results(project, results)
    if errors:
        raise SolverError("Invalid solver results: " + "; ".join(errors))
    return results


def _solve_project_canonical(project: dict) -> dict:
    engine = _engine_name()
    try:
        from anastruct import LoadCase, LoadCombination, SystemElements
    except ImportError as exc:
        raise SolverError("anaStruct is not installed") from exc

    nodes = {item["id"]: item for item in project["nodes"]}
    sections = {item["id"]: item for item in project["sections"]}
    materials = {item["id"]: item for item in project["materials"]}
    system = SystemElements(mesh=MESH_STATIONS)
    elements = {}

    for element in project["elements"]:
        try:
            section = sections[element["section_id"]]
            material = materials[section["material_id"]]
            beta = math.radians(element["beta_deg"])
            inertia = (
                section["ixx"] * math.cos(beta) ** 2
                + section["iyy"] * math.sin(beta) ** 2
            )
            start = nodes[element["node_i"]]
            end = nodes[element["node_j"]]
            spring = {}
            if element["release_i"]:
                spring[1] = 0
            if element["release_j"]:
                spring[2] = 0
            elements[element["id"]] = system.add_element(
                [[start["x"], start["y"]], [end["x"], end["y"]]],
                EA=material["elastic_modulus"] * section["area"],
                EI=material["elastic_modulus"] * inertia,
                spring=spring or None,
            )
        except Exception as exc:
            raise SolverError(f"element {element['id']}: {exc}") from exc

    node_map = {
        node_id: system.find_node_id([node["x"], node["y"]])
        for node_id, node in nodes.items()
    }

    for support in project["supports"]:
        try:
            node_id = node_map[support["node_id"]]
            x, y, rotation = support["x"], support["y"], support["rotation"]
            if x == "fixed" and y == "fixed":
                if rotation == "fixed":
                    system.add_support_fixed(node_id)
                elif rotation == "free":
                    system.add_support_hinged(node_id)
                else:
                    system.add_support_spring(
                        node_id, translation=3,
                        k=support["rotation_stiffness"], roll=False,
                    )
            elif x == "fixed" and y == "free":
                if rotation == "fixed":
                    system.add_support_roll(node_id, direction=1, rotate=False)
                elif rotation == "free":
                    system.add_support_roll(node_id, direction=1, rotate=True)
                else:
                    system.add_support_spring(
                        node_id, translation=3,
                        k=support["rotation_stiffness"], roll=True,
                    )
                    system.add_support_roll(node_id, direction=1)
            elif x == "free" and y == "fixed":
                if rotation == "fixed":
                    system.add_support_roll(node_id, direction=2, rotate=False)
                elif rotation == "free":
                    system.add_support_roll(node_id, direction=2, rotate=True)
                else:
                    system.add_support_spring(
                        node_id, translation=3,
                        k=support["rotation_stiffness"], roll=True,
                    )
                    system.add_support_roll(node_id, direction=2)
            else:
                if rotation == "fixed":
                    system.add_support_rotational(node_id)
                elif rotation == "spring":
                    system.add_support_spring(
                        node_id, translation=3,
                        k=support["rotation_stiffness"], roll=False,
                    )
        except Exception as exc:
            raise SolverError(
                f"support {support['id']} at node {support['node_id']}: {exc}"
            ) from exc

    cases = {case["id"]: LoadCase(str(case["id"])) for case in project["load_cases"]}
    member_cases = set()
    for case_id in cases:
        original_loads = {}
        for load in project["member_loads"]:
            if load["case_id"] == case_id and load["value"]:
                original_loads.setdefault(load["element_id"], []).append(load)
        loads = combined_loads(project, [{"case_id": case_id, "factor": 1.0}])
        for load in loads["member_loads"]:
            try:
                original = original_loads[load["element_id"]]
                if len(original) == 1:
                    source = original[0]
                    direction = {"global_x": "x", "global_y": "y",
                                 "local_y": "element"}[source["direction"]]
                    cases[case_id].q_load(source["value"], elements[load["element_id"]],
                                          direction=direction)
                else:
                    qx, qy = load["qx"], load["qy"]
                    cases[case_id].q_load(
                        math.hypot(qx, qy), elements[load["element_id"]],
                        rotation=math.degrees(math.atan2(qy, qx)))
                member_cases.add(case_id)
            except Exception as exc:
                raise SolverError(
                    f"member loads on element {load['element_id']} in case {case_id}: {exc}"
                ) from exc

    nodal_totals = {}
    for load in project["nodal_loads"]:
        key = (load["case_id"], load["node_id"])
        total = nodal_totals.setdefault(key, [0.0, 0.0, 0.0])
        total[0] += load["fx"]
        total[1] += load["fy"]
        total[2] += load["mz"]
    for (case_id, node_id), (fx, fy, mz) in nodal_totals.items():
        try:
            ana_node_id = node_map[node_id]
            cases[case_id].point_load(ana_node_id, Fx=fx, Fy=fy)
            if mz:
                cases[case_id].moment_load(ana_node_id, Tz=mz)
        except Exception as exc:
            raise SolverError(
                f"nodal load on node {node_id} in case {case_id}: {exc}"
            ) from exc

    results = {
        "version": "0.1",
        "project_sha256": project_hash(project),
        "engine": engine,
        "combinations": [],
        "load_cases": [],
    }
    analyses = [
        ("combination", c["id"], c["name"], c["factors"])
        for c in project["combinations"] if c["run"]
    ] + [
        ("load_case", c["id"], c["name"], [{"case_id": c["id"], "factor": 1.0}])
        for c in project["load_cases"]
    ]
    for kind, result_id, name, factors in analyses:
        try:
            lc = LoadCombination(name)
            active_cases = member_cases | {case_id for (case_id, _node_id), totals in nodal_totals.items()
                 if any(totals)}
            used = False
            for factor in factors:
                if factor["factor"] and factor["case_id"] in active_cases:
                    lc.add_load_case(cases[factor["case_id"]], factor["factor"])
                    used = True
            zero_result = not used
            if zero_result:
                if not elements:
                    raise SolverError("At least one element is required for analysis")
                # Check stability with a unit load; linear unloaded results are zero.
                zero_case = LoadCase("__unloaded__")
                zero_case.point_load(node_map[project["elements"][0]["node_i"]], Fx=1)
                lc.add_load_case(zero_case, 1)
            solved = lc.solve(system, force_linear=True)["combination"]
        except Exception as exc:
            message = str(exc)
            if "singular" in message.lower() or "matrix" in message.lower():
                message = f"unstable structure (singular stiffness matrix): {message}"
            raise SolverError(
                f"{kind.replace('_', ' ')} {result_id} ({name}): {message}"
            ) from exc

        def result_value(value):
            return 0.0 if zero_result else float(value)

        row = {
            "combination_id" if kind == "combination" else "case_id": result_id,
            "reactions": [],
            "displacements": [],
            "members": [],
        }
        for support in project["supports"]:
            try:
                reaction = solved.reaction_forces[node_map[support["node_id"]]]
                row["reactions"].append({
                    "node_id": support["node_id"],
                    "fx": result_value(reaction.Fx),
                    "fy": result_value(reaction.Fy_neg),
                    "mz": result_value(reaction.Tz),
                })
            except Exception as exc:
                raise SolverError(
                    f"support {support['id']} at node {support['node_id']}: reaction extraction failed: {exc}"
                ) from exc

        for node in project["nodes"]:
            try:
                displacement = solved.get_node_displacements(node_map[node["id"]])
                row["displacements"].append({
                    "node_id": node["id"],
                    "ux": result_value(displacement["ux"]),
                    "uy": result_value(displacement["uy"]),
                    "rotation": result_value(displacement["phi_z"]),
                })
            except Exception as exc:
                raise SolverError(
                    f"node {node['id']}: displacement extraction failed: {exc}"
                ) from exc

        for element in project["elements"]:
            try:
                member_result = solved.get_element_results(
                    elements[element["id"]], verbose=True,
                )
                length = float(member_result["length"])
                station_count = len(member_result["M"])
                stations = [{
                    "x": length * index / (station_count - 1),
                    "axial": result_value(member_result["N"][index]),
                    "shear": result_value(member_result["Q"][index]),
                    "moment": result_value(member_result["M"][index]),
                    "deflection": result_value(member_result["wtot"][index]),
                    "extension": result_value(member_result["u"][index]),
                } for index in range(station_count)]
                extrema = {}
                fields = ("axial", "shear", "moment", "deflection", "extension")
                for field in fields:
                    minimum = min(stations, key=lambda station: station[field])
                    maximum = max(stations, key=lambda station: station[field])
                    extrema[field] = {
                        "min": {"value": minimum[field], "x": minimum["x"]},
                        "max": {"value": maximum[field], "x": maximum["x"]},
                    }
                row["members"].append({
                    "element_id": element["id"],
                    "length": length,
                    "end_i": {key: stations[0][key] for key in fields[:3]},
                    "end_j": {key: stations[-1][key] for key in fields[:3]},
                    "stations": stations,
                    "extrema": extrema,
                })
            except Exception as exc:
                raise SolverError(
                    f"element {element['id']}: result extraction failed: {exc}"
                ) from exc
        results["combinations" if kind == "combination" else "load_cases"].append(row)

    errors = validate_results(project, results)
    if errors:
        raise SolverError("Invalid solver results: " + "; ".join(errors))
    return results


def _solve_worker(project: dict, output) -> None:
    try:
        output.put(("ok", _solve_project(project)))
    except Exception as exc:
        output.put(("error", f"{type(exc).__name__}: {exc}"))


def solve(
    project: dict,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    timeout_seconds: float | None = None,
) -> dict:
    """Solve a valid project in a bounded worker process."""
    errors = validate(project)
    if errors:
        raise SolverError("Invalid project: " + "; ".join(errors))
    missing_sections = [str(element["id"]) for element in project["elements"]
                        if element["section_id"] is None]
    if missing_sections:
        raise SolverError("Assign sections before solving elements: " + ", ".join(missing_sections))
    if timeout_seconds is not None:
        timeout = timeout_seconds

    worker = (
        "import json,sys\n"
        "from anastruct_builder.solver import SolverError,_solve_project\n"
        "project=json.load(sys.stdin)\n"
        "try:\n"
        "    print(json.dumps(_solve_project(project), allow_nan=False))\n"
        "except SolverError as exc:\n"
        "    print(json.dumps({'__solver_error__': str(exc)}, allow_nan=False))\n"
        "except Exception as exc:\n"
        "    print(json.dumps({'__solver_error__': f'{type(exc).__name__}: {exc}'}, allow_nan=False))\n"
    )
    try:
        completed = subprocess.run(
            [sys.executable, "-c", worker],
            input=json.dumps(project, allow_nan=False),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            cwd=str(Path(__file__).resolve().parent.parent),
        )
    except subprocess.TimeoutExpired as exc:
        raise SolverError(
            f"Solver timed out after {timeout:g} seconds"
        ) from exc
    if completed.returncode != 0:
        detail = completed.stderr.strip() or f"exit code {completed.returncode}"
        raise SolverError(f"Solver worker failed: {detail}")
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise SolverError(
            f"Solver worker returned invalid output: {completed.stdout[:500]}"
        ) from exc
    if "__solver_error__" in payload:
        raise SolverError(payload["__solver_error__"])
    return payload


def generate_script(project: dict) -> str:
    """Generate a standalone Python script that solves the project."""
    encoded_project = json.dumps(project, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    functions = (project_hash, _scales, convert_project_units, to_solver_units,
                 convert_results_units, validate, validate_results, _engine_name,
                 combined_loads, _solve_project_canonical, _solve_project)
    return (
        "# Generated by anaStruct Builder. Requires anastruct==1.6.2 and jsonschema.\n"
        "# This script solves the model; it does not analyze stored fixture replay values.\n"
        "import hashlib, json, math\n"
        "from copy import deepcopy\n"
        "from importlib.metadata import PackageNotFoundError, version\n"
        "from typing import Any, Iterable\n"
        "from jsonschema import Draft202012Validator\n"
        "from anastruct import LoadCase, LoadCombination, SystemElements\n\n"
        f"MESH_STATIONS = {MESH_STATIONS!r}\n"
        f"SUPPORTED_ANASTRUCT_VERSION = {SUPPORTED_ANASTRUCT_VERSION!r}\n"
        "LENGTH_TO_METRES = {'m': 1.0, 'mm': 0.001}\n"
        "FORCE_TO_KN = {'kN': 1.0, 'N': 0.001}\n"
        f"VALIDATOR = Draft202012Validator(json.loads({json.dumps(SCHEMA)!r}))\n"
        f"RESULTS_VALIDATOR = Draft202012Validator(json.loads({json.dumps(RESULTS_SCHEMA)!r}))\n"
        "class SolverError(ValueError):\n    pass\n\n"
        + "\n\n".join(inspect.getsource(function) for function in functions)
        + "\n\n"
        f"project = json.loads({encoded_project!r})\n"
        "errors = validate(project)\n"
        "if errors:\n    raise SolverError('Invalid project: ' + '; '.join(errors))\n"
        "missing = [str(e['id']) for e in project['elements'] if e['section_id'] is None]\n"
        "if missing:\n    raise SolverError('Assign sections before solving elements: ' + ', '.join(missing))\n"
        "results = _solve_project(project)\n"
        "print(json.dumps(results, indent=2, allow_nan=False))\n"
    )
