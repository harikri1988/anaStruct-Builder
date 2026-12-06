"""Save and open C1 project JSON files."""

import json
import os
from copy import deepcopy
from pathlib import Path
from pprint import pformat
from tempfile import NamedTemporaryFile
from typing import Any

from .validation import validate


class ProjectFileError(ValueError):
    """A project file could not be opened or saved."""


def generate_python_data(project: dict[str, Any]) -> str:
    """Render project tables as a plain Python data file without solver settings."""
    return "# anaStruct Builder project data\nproject = " + pformat(
        project, sort_dicts=False, width=100
    ) + "\n"


def save_project(project: dict[str, Any], path: str | os.PathLike[str]) -> None:
    errors = validate(project)
    if errors:
        raise ProjectFileError("Invalid project: " + "; ".join(errors))
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                prefix=target.name + ".", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            json.dump(project, output, indent=2, ensure_ascii=False, allow_nan=False)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
    except (OSError, TypeError, ValueError) as exc:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise ProjectFileError(f"Could not save project: {exc}") from exc


def open_project(path: str | os.PathLike[str]) -> dict[str, Any]:
    try:
        with Path(path).open("r", encoding="utf-8") as source:
            project = json.load(source)
    except (OSError, json.JSONDecodeError) as exc:
        raise ProjectFileError(f"Could not open project: {exc}") from exc
    if not isinstance(project, dict):
        raise ProjectFileError("Project JSON root must be an object")
    errors = validate(project)
    if errors:
        raise ProjectFileError("Invalid project: " + "; ".join(errors))
    return deepcopy(project)


load_project = open_project
