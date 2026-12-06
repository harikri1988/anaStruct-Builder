"""Phase 1 application shell built on C2 and C4 reference APIs."""

from copy import deepcopy
from typing import Any

from .commands import CommandError, ProjectHistory
from .formula import evaluate
from .project_io import open_project, save_project
from .solver import generate_script, solve
from .validation import validate


class ProjectShell:
    """Own project edits, file operations and Python-panel actions."""

    def __init__(self, project: dict[str, Any]):
        self.history = ProjectHistory(project)

    @property
    def project(self) -> dict[str, Any]:
        return self.history.project

    def execute(self, command: dict[str, Any]) -> dict[str, Any]:
        self.history.execute(command)
        return self.project

    def undo(self) -> dict[str, Any]:
        self.history.undo()
        return self.project

    def redo(self) -> dict[str, Any]:
        self.history.redo()
        return self.project

    def set_cell(self, collection: str, item_id: int, field: str, value: Any) -> dict[str, Any]:
        if collection not in {
            "nodes", "elements", "supports", "materials", "sections",
            "load_cases", "member_loads", "nodal_loads", "combinations",
        }:
            raise CommandError(f"Unknown collection: {collection}")
        item = next((row for row in self.project[collection] if row["id"] == item_id), None)
        if item is None:
            raise CommandError(f"Unknown {collection} ID: {item_id}")
        replacement = deepcopy(item)
        replacement[field] = evaluate(value)
        return self.execute({"type": "replace", "collection": collection, "id": item_id, "item": replacement})

    def row_errors(self, collection: str, item_id: int) -> list[str]:
        project = self.project
        errors = validate(project)
        prefix = f"{collection}/{item_id}/"
        return [error for error in errors if error.startswith(prefix)
                or (error.startswith(collection + ":") and "duplicate" in error)]

    def save(self, path) -> None:
        save_project(self.project, path)

    @classmethod
    def open(cls, path):
        return cls(open_project(path))

    def solve(self) -> dict[str, Any]:
        return solve(self.project)

    def python_panel(self) -> str:
        return generate_script(self.project)
