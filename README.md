# anaStruct Builder

anaStruct Builder is a Windows desktop application for creating, analyzing,
and reviewing 2D structural frame models with the anaStruct solver. Build a
model visually, assign sections and loads, solve load cases and combinations,
then inspect diagrams and export results.

> **Engineering note:** The application validates project data, but does not
> check structural stability or certify a design. Independently review models
> and results before relying on them.
>
> **Contract status:** The 0.1 contracts described below are proposed and not
> frozen.

**Contents:** [Screenshots](#screenshots) · [Features](#features) ·
[Quick start](#quick-start-windows) · [Development](#development) ·
[Technical reference](#c1-project) · [Fixtures](#fixtures-and-verification)

## Screenshots

These example diagrams are generated from a sample frame analysis.

<p align="center">
  <img src="docs/screenshots/frame-geometry.png" width="48%" alt="2D frame geometry with nodes, members, and supports">
  <img src="docs/screenshots/load-case.png" width="48%" alt="Distributed loads applied to the frame for a load case">
</p>
<p align="center"><em>Model geometry and applied load case</em></p>

<p align="center">
  <img src="docs/screenshots/bending-moment.png" width="68%" alt="Bending moment diagram for a factored load combination">
</p>
<p align="center"><em>Bending moment diagram for a factored load combination</em></p>

## Features

- **Visual model editing:** Draw nodes and members, assign supports and loads,
  edit model tables, select and replicate geometry, and undo or redo changes.
- **Sections, materials, and units:** Use the built-in section catalogue or
  define project sections and materials; convert project values between
  supported force and length units.
- **Structural analysis:** Solve primary load cases and enabled combinations
  using anaStruct 1.6.2. Inspect reactions, displacements, axial force, shear,
  bending moment, and load diagrams in the results view.
- **Exports and project files:** Save editable JSON projects and standalone
  Python analysis scripts; export result tables as CSV, reports as PDF, and
  diagrams as PNG, SVG, or color EPS.
- **Windows distribution:** Run from the included batch launcher or download
  the packaged executable from [GitHub Releases](https://github.com/harikri1988/anaStruct-Builder/releases).

## Quick start (Windows)

Create the project environment and install its dependencies once:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e .
```

Double-click `Run anaStruct Builder.bat` to start the application. The
launcher uses this project's virtual environment and checks for anaStruct
1.6.2; it does not install or upgrade packages automatically. To repair the
environment, run the install command above again.

## Using the application

### Model and geometry editing

The desktop workspace has Model, Geometry, Sections, Loads and Results views.
On the Model canvas and live/result previews, right- or middle-drag to pan and
use the mouse wheel to zoom about the cursor. The Local axes toggle displays
each member's positive local x (I to J) and y axes across all canvases. Node
adds snapped nodes; Element connects existing nodes. Draw uses click-to-connect
or a dragged freehand stroke. Freehand uses only the first and last points,
ignoring all intermediate curves, and joins them with one straight line.
Its direction snaps to five-degree increments, with strokes within 5 degrees of
horizontal or 15 degrees of vertical made horizontal or vertical, respectively.
The stroke length is preserved; existing nodes and members take precedence over
direction snapping, and if both endpoints attach, their positions are retained.
The first canvas node is placed at (0, 0). Draw orders members left-to-right
within 30 degrees of horizontal, bottom-to-top within 30 degrees of vertical,
and left-to-right for other diagonals.
Element retains the order of the clicked nodes. Click-to-connect Draw directions
snap to five-degree increments, with existing nodes and members taking precedence.
Crossings prompt before inserting nodes and splitting crossed members; declining
leaves the crossing unconnected. Connected splits preserve releases and member loads.
Placing an endpoint or a node near a member also splits it.
Double-click an element's dimension label to edit its length; right-click an element
to edit its slope in degrees (I to J, measured from +X) or `1 in X`. Enter
degrees as, for example, `45`, `45 deg`, or `45°`. Choose whether node I or J
stays fixed and whether to preserve member length or the moving node's X or Y
coordinate. Incompatible slope and coordinate choices are rejected. Moving a
connected node affects its other members. Node numbers are blue; element labels
are brown and run parallel to their members. Right-click a node to edit its coordinates and support.
Dimensions and slopes are not persistent constraints.

### Sections, loads, and units

Elements can be drawn without a section and assigned one later in the Elements
table. If sections already exist, new elements use the first one. All elements
must have sections before analysis. Right-click a node or element for Move, Copy
and Replicate; selecting an element for these actions selects both endpoints, so
moving it also moves any other members connected to those nodes. Support, Nodal
load and Member load tools open their assignment forms immediately; after closing
the form, click a node or member to assign again. Pin support and Roller X/Y
shortcuts open the support form with the corresponding preset.
Ctrl-click adds nodes and elements to a selection (Shift also works).
Support/load assignment forms and the Section assignment button prefill selected
IDs and accept comma-separated lists. Assignments are one undoable operation.
Rotational spring supports use a curved zigzag and `kθ` mark, in addition to
any pin or roller indicating translation restraints.
Entry dialogs are centered on the application window, including on secondary monitors.
Define load cases first in Loads; combinations have up to five Case/Factor
column pairs, and empty pairs are ignored. Use the load-case picker above the
canvas to filter the load display; new load forms default to that case, or the
first case when the picker is set to All. Load case and combination numbers
remain distinct; combinations start at 101 by default. Edit either number
directly in its table, and case renumbering updates the load and combination
references.
New geometry snaps to 5 mm; coordinate cells remain editable to any precision.

### Tables and results

Project input tables have Add, Edit and Delete controls; double-click a cell
to edit it inline. Load cases and combinations need no Add button: edit their
empty final row, and another empty row appears as soon as it is used.
Combination rows remain drafts until a name and at least one complete
Case/Factor pair are entered; partial pairs are retained for editing but are
not saved to the project. In an Elements table, select multiple rows and edit
the Section cell to assign the same project section to all selected elements.
Table selections highlight corresponding objects in the model and live previews.
Elements show their length, section and a dimension line parallel to the member;
inclined members also show their I-to-J angle from +X. Load callouts omit zero
components and are positioned clear of their arrows. Press Delete on the
canvas or an input table to remove the selection, with confirmation. Deleting a
node can reconnect its two members when their loads
and node attachments allow a lossless operation. Node IDs are renumbered by
first appearance in element-table order; element IDs follow table order after
deletion or splitting. Existing supports are replaced only after confirmation
when assigning new supports. The unit picker converts every project
value between m/kN, mm/N and mixed m/N or mm/kN; solving uses canonical m/kN
internally and returns results in project units. The built-in section catalogue
and calculated results remain read-only; project sections and materials are
editable. Results include individual primary load
cases and enabled combinations, and can be exported as CSV or a PDF report.
The PDF report includes input tables (including only sections and materials in
use), a geometry view, applied-load views for each solved case and combination,
and summary tables of governing member, reaction, and displacement extremes.
The Results view plots loads, member axial force, shear, bending moment,
displacement, or support reactions for the selected case or combination. The
Loads diagram shows factored, combined nodal loads and member loads. On inclined
members it resolves member loads into signed normal (local y) and axial (local
x) components; local x points toward increasing X and local y is its
counterclockwise normal. Other members show global components. Loads on the
same node or member in a case are combined before
analysis; regenerate older scripts to include this correction. Force diagrams
are automatically scaled and can be filled using
the Filled checkbox. Bending moment diagrams are shown on the tension side;
displacement diagrams and displacement tables always use mm. Result tables show
all analyses and member stations; the Analysis picker controls the diagram.
Analyses are labelled with their number and name; case/combination qualifiers
disambiguate identical labels.

Click a column heading to open its sort and filter menu, search its values and
select multiple checkboxes. Sort ascending or descending from the same menu.
The Filter columns button opens the menu for the active table, and the separate
Search box searches result rows. Column filters apply to their own table and
can be cleared by selecting all values with an empty value search. Key results
show minima and maxima for the active results table after its filters are applied;
the key table has its own column filters. Precision is adjustable (three decimal
places by default).

Click nodes or members in the Results diagram to filter tables to the selected
objects; Ctrl-click or Shift-click adds to the selection, and Clear selection
restores all objects. Node tables show selected nodes and member tables show
selected members. Selecting table rows highlights objects without changing the
diagram selection filter. Right-click the diagram to save the visible canvas as
a PNG, SVG, or color EPS image; the image includes its analysis name and units.
Right-drag and middle-drag continue to pan.

### Saving projects and exporting results

Save defaults to a standalone Python analysis script and writes a matching JSON
project file beside it; either extension may be selected. The script contains
the project's model, load and combination tables, runs anaStruct without
importing this application, and saves geometry/results diagrams plus
tab-delimited reaction, displacement and force tables in a
`Results - <Python filename>` folder beside the script, without the `.py`
extension. Renaming the script changes the results folder name. It does not
clear unrelated files in that folder.
Load diagrams show the applied load case or factored combination, in the
script's canonical kN and metre units. Regenerate older scripts to update them.
Projects are opened from JSON. An incomplete model can be saved; its script
reports why analysis was skipped until members have assigned sections.

## Phase 1 project shell

Phase 1 provides formula-safe table values, atomic project save/open, undo and
redo through `ProjectHistory`, and a local Tkinter application frame:

```powershell
.\.venv\Scripts\python -m anastruct_builder
```

Python usage:

```python
from anastruct_builder.project_shell import ProjectShell

shell = ProjectShell(project)
shell.set_cell("nodes", 2, "x", "=6000+770")
shell.save("project.json")
reopened = ProjectShell.open("project.json")
```

Cell formulas accept integers and decimals, parentheses, unary signs, and
`+`, `-`, `*`, `/`. Invalid formulas raise `FormulaError` and do not edit the
project. Project files are validated before saving and opening.

## Phase 2 section and material library

`anastruct_builder.section_library` provides a built-in UB, UC and PFC
catalogue, custom library persistence, shape property calculations and a
keyboard-operable Tkinter `SectionPicker`. The built-in records use C1 section
units (metres and m⁴) and contain no library-only fields.

```python
from anastruct_builder.section_library import (
    SectionLibrary,
    calculate_section_properties,
    get_builtin_sections,
)

sections = get_builtin_sections("UB")
properties = calculate_section_properties(
    "rectangle", width=0.2, depth=0.4
)
library = SectionLibrary("library.json")
```

## Phase 4 graphical canvas

`anastruct_builder.canvas` provides the viewport, snapping, selection, ghost
replicate preview and Tkinter drawing surface. Every edit is sent through
`ProjectHistory`, so node movement and replicate operations share the Phase 1
undo/redo behaviour:

```python
from anastruct_builder.canvas import GraphicalCanvas

canvas = GraphicalCanvas(history=shell.history)
canvas.selection.select_nodes([2])
canvas.replicate_selected(dx=1.5, dy=0, copies=1)
```

## Phase 5 loads and combinations

`anastruct_builder.loads` provides element-list expansion, load reference
validation and C4-backed load/combination entry:

```python
from anastruct_builder.loads import parse_element_list, LoadManager

assert parse_element_list("2 3 4") == [2, 3, 4]
assert parse_element_list("2-7") == [2, 3, 4, 5, 6, 7]
loads = LoadManager(shell.history)
loads.add_load_case("Dead")
```

## Phase 6 results and processing

`anastruct_builder.results` processes stored C3 dictionaries without invoking a
solver. It provides reaction, displacement and member tables, station diagrams,
governing key results, envelopes, and CSV, PDF/HTML/text report and SVG plot
exports:

```python
from anastruct_builder.results import ResultsProcessor

processor = ResultsProcessor(project, results)
moment = processor.envelope(fields=["moment"])
processor.export_tables_csv("results")
processor.export_report("results/report.pdf")
processor.export_plot("moment.svg", 1, 1, "moment")
```

## Phase 7 integrated workflow and packaging

`BuilderWorkflow` joins project editing, solving, and result export under one
project/history instance:

```python
from anastruct_builder.integration import BuilderWorkflow

workflow = BuilderWorkflow(project)
results = workflow.solve()
workflow.export_report("results/report.pdf")
workflow.export_csv("results/csv")
```

The desktop entry point is `anastruct-builder`. The pinned solver dependency
is anaStruct 1.6.2; the solver rejects other versions. To run on Windows
without installing Python, download `anaStruct Builder.exe` from
[GitHub Releases](https://github.com/harikri1988/anaStruct-Builder/releases)
and double-click it. To build the executable locally, install the installer
extra and run:

```powershell
.\.venv\Scripts\python -m pip install -e ".[installer]"
.\scripts\build_installer.ps1
```

The generated executable is an all-files PyInstaller application. `scripts\build_installer.ps1`
optionally invokes Inno Setup to create `dist\anaStruct Builder Setup.exe`.

## Development

Python 3.10+ and Node.js are required for the checks:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
npm ci
.\.venv\Scripts\python -m pytest -q
npm run typecheck
```

CI runs the same tests and type check. The original workbook and the user's
`Examples` folder are local reference inputs and are ignored by Git.

## C1: project

The JSON Schema is `anastruct_builder/contracts/project.schema.json`. Python
types are in `anastruct_builder/types.py`; TypeScript types are in
`contracts/project.ts`. `anastruct_builder.validation.validate(project)`
returns a list of schema and reference errors; an empty list means the document
is valid. It checks IDs, references, duplicate node coordinates, zero-length
members, support uniqueness, combination cases, and finite numbers. It does
not check structural stability or certify a design.

The default project units are metres and kN; projects can also use millimetres
and N, or either mixed combination. The project schema unit labels apply to all
dimensional values. The solver converts projects to canonical metres and kN for
analysis and converts results back to the project units. In m/kN, elastic
modulus is kN/m², area m², second moments m⁴, distributed loads kN/m, moments
kN·m and rotational spring stiffness kN·m/rad. Coordinates are global X right and Y up. Forces are positive in their
global axis directions and moments are positive counter-clockwise. A member is
oriented from `node_i` to `node_j`; its local positive Y is the left normal
`(-dy/L, dx/L)`. `beta_deg` is in degrees. The bridge must use
`Ieff = Ixx cos²(beta) + Iyy sin²(beta)`; the old spreadsheet's intermediate
beta formula is different.

IDs are positive integers unique within each collection. An element's section
may be null while editing, but must be assigned before solving. Each section refers
to a material. Supports specify X, Y and rotation independently; rotational
spring stiffness is positive for a spring and null otherwise. Loads refer to a
single case and a node or element. Combinations have one to five distinct cases
and a Boolean run flag.

## C2: solver interface

`anastruct_builder.solver` exposes `validate(project)`, `solve(project)`, and
`generate_script(project)`. The solver validates and analyzes projects with
anaStruct in a worker process with a timeout, then checks results against C3.
The application's Save action generates a standalone analysis script in the
reference table-and-results format; `generate_script` remains the lower-level
standalone solver API.
Invalid or unsolvable projects raise `SolverError`.

## C3: results

The schema is `anastruct_builder/contracts/results.schema.json`; corresponding
types are in `anastruct_builder/types.py` and `contracts/results.ts`.
`validate_results(project, results)` additionally checks the hash, enabled
combinations, IDs, member lengths (within 1e-5 relative or 1e-6 project length units absolute,
allowing for anaStruct's coordinate precision), sampled extrema, end values,
and finite numbers. Pass a validated C1 project to it.

Each result contains a SHA-256 of canonical project JSON, engine provenance,
results for enabled combinations, and `load_cases` results for every primary
case. Older results without `load_cases` remain valid. ResultsProcessor exposes
`get_load_case(case_id)`; the results view and exports include primary cases.
Reactions are global X/Y and
counter-clockwise moment; displacements are global X/Y and **clockwise**
rotation, matching anaStruct's `get_node_displacements`. Member station `x`
is distance from i to j. Axial force is positive in tension; shear is dM/dx;
and moment follows anaStruct's convention (negative for sagging in F2).
The member `end_i`/`end_j` are internal section forces at the first and last
station, not nodal action vectors. `deflection` and `extension` are anaStruct's
`wtot` and `u` station arrays; positive transverse deflection is toward the
right normal `(dy/L, -dx/L)`. They are sampled numerical quantities and may
differ slightly from exact nodal displacement, including at the endpoints.
Extrema and their locations are extrema **of the stored stations**, not
continuous analytical extrema; ties select the first station.

## C4: commands and history

`ProjectHistory` owns a copy of the project; `project` returns another copy.
`execute(command)` applies a command atomically, validates the completed
project, and clears redo after a successful new edit. `undo()` and `redo()`
restore the entire prior or next project; unavailable history and invalid
commands raise `CommandError`. Python and TypeScript command types are in
`anastruct_builder/types.py` and `contracts/commands.ts`. The complete 0.1
command vocabulary is:

| Command | Fields and behavior |
| --- | --- |
| `set_name` | `name`; change project name. Version is fixed in 0.1. |
| `add` | `collection`, `item`; add any C1 entity with a new positive ID. |
| `replace` | `collection`, `id`, `item`; replace any C1 entity, retaining its ID. Covers coordinates, sections, releases, supports, cases, loads and run flags. |
| `delete` | `collection`, `id`; delete any entity. Dangling references are rejected. |
| `move_nodes` | `ids`, `dx`, `dy`; move selected nodes, retaining their IDs and references. |
| `set_units` | `units`; convert all dimensional project values to the selected length and force units. |
| `merge_nodes` | `target_id`, `source_id`; merge references into the target and renumber nodes in element-table order. |
| `renumber_nodes` | Reassign node IDs by first appearance in element-table order. |
| `replicate` | `ids`, `dx`, `dy`, positive `copies`, and Boolean `include_elements`, `copy_supports`, `copy_loads`; one copy is the copy command. |
| `batch` | Nonempty `commands` of the preceding types; one atomic edit and one undo step. Nested batches are not supported. |

Replicate visits selected node IDs in ascending order for each successive
offset, assigning increasing IDs starting at each collection's current maximum
plus one. If selected, only elements whose **both** end nodes are selected are
copied, with their endpoints relinked. The support and load flags copy supports
and nodal loads attached to selected nodes, and member loads attached to copied
elements; case and section references remain unchanged. Other entities are
not copied. The entire edit is rejected if the result is invalid (including
coincident nodes). Batch permits, for example, deletion of a node and its
dependent elements together without intermediate invalid states.

## Fixtures and verification

The eight files under `anastruct_builder/fixtures` are paired
`fN.project.json` and `fN.results.json`. Results were generated with anaStruct
1.6.2 in linear mode using 201 stations per element, and are retained as
historical references. The generator now uses 1.6.2. It is
`scripts/create_fixtures.py`; it is intentionally limited to the four samples,
not the Phase 3 bridge. The tests compare the 1.6.2 output to the stored data within numerical
tolerance (extremum locations may differ for numerically tied stations), validate both schemas and references, check global force and moment
equilibrium, and verify F2 and F3 independently to 0.1%.

- **F1**: 12 m portal extracted from cached values in the supplied workbook,
  without running macros. The second support's workbook Ry cell is free; per
  the user's clarification this fixture instead restrains Ry, keeps Rx free,
  and retains its 1945 kN·m/rad rotational spring. Remarks are ignored.
- **F2**: 6 m simply supported beam, 10 kN/m downward, EI = 20,000 kN·m².
  Hand values: each vertical reaction 30 kN; peak sagging moment 45 kN·m;
  peak deflection `5wL⁴/(384EI)` = 0.0084375 m.
- **F3**: 4 m cantilever with X/Y restrained, rotational spring
  10,000 kN·m/rad, tip load 10 kN downward, EI = 20,000 kN·m². Hand values:
  reaction 10 kN and 40 kN·m; base rotation `PL/k` = 0.004 rad clockwise;
  tip displacement `-[PL³/(3EI) + PL²/k]` = -0.0266667 m.
- **F4**: a two-member simply supported beam with separate UDL and central
  point load cases, enabled factored combinations and a disabled combination.

The fixture API usage follows the
[anaStruct examples](https://anastruct.readthedocs.io/en/latest/examples.html)
and the user's generated example script. To regenerate all reference results
deliberately after installing the dev dependencies:

```powershell
.\.venv\Scripts\python -m scripts.create_fixtures
```

This overwrites the generated F2–F4 projects and all four result files. F1 can
be re-extracted from the original workbook into a **new** file using:

```powershell
.\.venv\Scripts\python -m scripts.extract_f1 "C:\path\to\AnaStruct Creator V1.9.xlsm" "C:\path\to\new-f1.json"
```

The extraction is specific to the supplied example and is not an Excel import
feature. Engineering results must be independently reviewed before use.
