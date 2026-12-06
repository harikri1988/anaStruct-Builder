"""Conversions between supported project units and the solver's kN/m units."""

from copy import deepcopy

LENGTH_TO_METRES = {"m": 1.0, "mm": 0.001}
FORCE_TO_KN = {"kN": 1.0, "N": 0.001}


def _scales(units):
    try:
        return LENGTH_TO_METRES[units["length"]], FORCE_TO_KN[units["force"]]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Unsupported project units: {units!r}") from exc


def convert_project_units(project, length, force):
    """Return a project copy converted from its current units to the given units."""
    updated = deepcopy(project)
    old_length, old_force = _scales(project["units"])
    new_length, new_force = _scales({"length": length, "force": force})

    def factor(length_power=0, force_power=0):
        canonical = old_length ** length_power * old_force ** force_power
        target = new_length ** length_power * new_force ** force_power
        return canonical / target

    for node in updated["nodes"]:
        node["x"] *= factor(length_power=1)
        node["y"] *= factor(length_power=1)
    for section in updated["sections"]:
        section["width"] *= factor(length_power=1)
        section["depth"] *= factor(length_power=1)
        section["area"] *= factor(length_power=2)
        section["ixx"] *= factor(length_power=4)
        section["iyy"] *= factor(length_power=4)
    for material in updated["materials"]:
        material["elastic_modulus"] *= factor(length_power=-2, force_power=1)
    for support in updated["supports"]:
        if support["rotation_stiffness"] is not None:
            support["rotation_stiffness"] *= factor(length_power=1, force_power=1)
    for load in updated["member_loads"]:
        load["value"] *= factor(length_power=-1, force_power=1)
    for load in updated["nodal_loads"]:
        load["fx"] *= factor(force_power=1)
        load["fy"] *= factor(force_power=1)
        load["mz"] *= factor(length_power=1, force_power=1)
    updated["units"] = {"length": length, "force": force}
    return updated


def to_solver_units(project):
    return convert_project_units(project, "m", "kN")


def convert_results_units(results, length, force):
    """Convert dimensioned result fields from kN/m to project units in place."""
    length_scale = LENGTH_TO_METRES[length]
    force_scale = FORCE_TO_KN[force]
    for row in results["combinations"] + results.get("load_cases", []):
        for reaction in row["reactions"]:
            reaction["fx"] /= force_scale
            reaction["fy"] /= force_scale
            reaction["mz"] /= force_scale * length_scale
        for displacement in row["displacements"]:
            displacement["ux"] /= length_scale
            displacement["uy"] /= length_scale
        for member in row["members"]:
            member["length"] /= length_scale
            for key in ("axial", "shear"):
                member["end_i"][key] /= force_scale
                member["end_j"][key] /= force_scale
            member["end_i"]["moment"] /= force_scale * length_scale
            member["end_j"]["moment"] /= force_scale * length_scale
            for station in member["stations"]:
                station["x"] /= length_scale
                station["deflection"] /= length_scale
                station["extension"] /= length_scale
                station["axial"] /= force_scale
                station["shear"] /= force_scale
                station["moment"] /= force_scale * length_scale
            for field in ("axial", "shear", "moment", "deflection", "extension"):
                field_scale = (force_scale if field in ("axial", "shear")
                               else force_scale * length_scale if field == "moment"
                               else length_scale)
                for extreme in member["extrema"][field].values():
                    extreme["value"] /= field_scale
                    extreme["x"] /= length_scale
    return results
