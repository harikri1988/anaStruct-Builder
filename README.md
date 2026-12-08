# anaStruct Builder

anaStruct Builder is a Windows desktop application for creating and analyzing
2D structural frame models with the anaStruct solver. Build a model visually,
assign sections and loads, inspect results, and export project data and reports.

> **Engineering note:** The application validates project data, but does not
> check structural stability or certify a design. Independently review models
> and results before relying on them.

## Screenshots

<p align="center">
  <img src="docs/screenshots/bending-moment.png" width="100%" alt="Bending moment results view captured from anaStruct Builder">
</p>
<p align="center"><em>Bending moment results</em></p>

<p align="center">
  <img src="docs/screenshots/deformations.png" width="100%" alt="Deformation results view captured from anaStruct Builder">
</p>
<p align="center"><em>Deformation results</em></p>

## Demo video

https://github.com/user-attachments/assets/50b5b1a7-af0a-4bd8-bb89-f19b4d12a125

## Features

- **Model editor:** Draw and edit nodes and members, assign supports, and use
  snapping, selection, replication, undo, and redo.
- **Sections and units:** Choose from the built-in section catalogue or define
  project sections and materials. Convert between supported force and length
  units.
- **Loads and combinations:** Create load cases and combinations, and assign
  nodal and member loads.
- **Analysis and results:** Solve load cases and enabled combinations with
  anaStruct 1.6.2. Review reaction and displacement tables, and visualize loads,
  axial force, shear, and bending moment.
- **Export and sharing:** Save JSON project files and standalone Python
  analysis scripts. Export result tables as CSV, reports as PDF, and diagrams
  as PNG, SVG, or color EPS.

## Quick start (Windows)

Install Python 3.10 or later, then create the environment and install the app:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e .
```

Double-click `Run anaStruct Builder.bat` to launch the desktop app. The launcher
uses the local environment and requires anaStruct 1.6.2.

To run without installing Python, download `anaStruct Builder.exe` from
[GitHub Releases](https://github.com/harikri1988/anaStruct-Builder/releases).

## Using the application

1. **Build the model:** Draw nodes and members in the Model view. Add supports,
   then define sections and materials in Sections and assign sections to all
   members before solving.
2. **Set up loading:** Add load cases and combinations in Loads, then apply
   nodal or member loads. Choose the active case to filter the loads displayed
   on the canvas.
3. **Analyze and review:** Select **Solve** to analyze the model. In Results,
   choose a case or combination and inspect diagrams and tables for reactions,
   displacements, axial force, shear, and bending moment.
4. **Save and export:** Save the project as JSON or as a standalone Python
   analysis script. Export result tables to CSV, a report to PDF, or a visible
   result diagram to PNG, SVG, or color EPS.

The Model canvas supports pan and zoom, snapping, table-based editing, and
selection of model objects. After a successful support, load, or section
assignment, the app returns to Select mode. Drawn members are oriented upward
when near-vertical and otherwise left to right; node IDs shown in the tables
and canvas use the same project numbering. After each freehand stroke, the
node closest to the visible canvas's bottom-left corner becomes (0, 0), and all
other nodes are translated together without changing the model's shape. Use
Undo and Redo to step through edits.

## Development

Python 3.10+ and Node.js are required:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
npm ci
.\.venv\Scripts\python -m pytest -q
npm run typecheck
```

CI runs the same tests and type check.
