"""End-to-end project workflow used by the desktop application."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .project_shell import ProjectShell
from .results import export_report, export_tables_csv
from .solver import SolverError


class IntegrationError(ValueError):
    """The integrated workflow could not complete an operation."""


class BuilderWorkflow:
    """Own one project, its history, solve results and exports."""

    def __init__(self, project: dict[str, Any] | None = None):
        if project is None:
            project = {
                "version": "0.1",
                "name": "Untitled",
                "units": {"length": "m", "force": "kN"},
                "nodes": [],
                "elements": [],
                "supports": [],
                "materials": [],
                "sections": [],
                "load_cases": [],
                "member_loads": [],
                "nodal_loads": [],
                "combinations": [],
            }
        self.shell = ProjectShell(project)
        self.results: dict[str, Any] | None = None

    @property
    def project(self) -> dict[str, Any]:
        return self.shell.project

    @property
    def history(self):
        return self.shell.history

    def open(self, path) -> dict[str, Any]:
        self.shell = ProjectShell.open(path)
        self.results = None
        return self.project

    def save(self, path) -> None:
        self.shell.save(path)

    def execute(self, command: dict[str, Any]) -> dict[str, Any]:
        self.results = None
        return self.shell.execute(command)

    def undo(self) -> dict[str, Any]:
        self.results = None
        return self.shell.undo()

    def redo(self) -> dict[str, Any]:
        self.results = None
        return self.shell.redo()

    def solve(self) -> dict[str, Any]:
        try:
            self.results = self.shell.solve()
            return self.results
        except SolverError as exc:
            raise IntegrationError(str(exc)) from exc

    def export_csv(self, directory) -> list[Path]:
        if self.results is None:
            raise IntegrationError("Solve the project before exporting results")
        return [Path(path) for path in export_tables_csv(
            self.results, directory
        )]

    def export_report(self, path, report_images: dict[str, bytes] | None = None) -> Path:
        if self.results is None:
            raise IntegrationError("Solve the project before exporting results")
        export_report(self.results, path, self.project, report_images)
        return Path(path)


def run_analysis(project: dict[str, Any]) -> dict[str, Any]:
    """Validate and solve a project through the integrated workflow."""
    return BuilderWorkflow(project).solve()

