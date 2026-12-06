import csv
import json
from pathlib import Path

import pytest

from anastruct_builder.results import (
    ResultsProcessor,
    export_report,
    get_envelope,
    member_force_table,
)
from anastruct_builder.solver import solve


FIXTURES = Path(__file__).resolve().parent.parent / "anastruct_builder" / "fixtures"


def fixture(name):
    project = json.loads((FIXTURES / f"{name}.project.json").read_text(encoding="utf-8"))
    results = json.loads((FIXTURES / f"{name}.results.json").read_text(encoding="utf-8"))
    return project, results


def test_phase6_tables_station_extrema_and_governing_results():
    project, results = fixture("f2")
    processor = ResultsProcessor(project, results)
    reactions = processor.reactions(1)
    assert [row["fy"] for row in reactions] == pytest.approx([30, 30], rel=1e-12)
    stations = processor.member_stations(1, 1)
    assert stations[0]["x"] == 0
    assert stations[-1]["x"] == 6
    extrema = processor.member_extrema(1, 1)
    assert any(row["field"] == "moment" and row["kind"] == "min" for row in extrema)
    envelope = get_envelope(results, fields=["moment"])
    assert envelope["moment"]["min"]["element_id"] == 1
    assert envelope["moment"]["min"]["value"] < 0


def test_phase6_exports_csv_report_and_svg(tmp_path):
    project, results = fixture("f2")
    processor = ResultsProcessor(results, project)
    stations = member_force_table(results, 1)
    csv_path = tmp_path / "stations.csv"
    processor.export_csv(stations, csv_path)
    with csv_path.open(newline="", encoding="utf-8") as handle:
        assert "element_id" in next(csv.reader(handle))

    report = tmp_path / "report.html"
    export_report(results, report)
    assert "Combination 1" in report.read_text(encoding="utf-8")

    plot = tmp_path / "moment.svg"
    processor.export_plot(plot, 1, 1, "moment")
    assert "<polyline" in plot.read_text(encoding="utf-8")


def test_pdf_report_includes_project_and_analysis_data(tmp_path):
    project, results = fixture("f2")
    report = tmp_path / "report.pdf"
    export_report(results, report, project)

    content = report.read_bytes()
    assert content.startswith(b"%PDF-")
    assert b"/Type /Page" in content
    assert len(content) > 10_000
