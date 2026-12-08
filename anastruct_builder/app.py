"""Desktop interface for editing and analyzing anaStruct Builder projects."""

import io
import math
import textwrap
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .canvas import GraphicalCanvas, snap_direction, snap_point
from .commands import CommandError
from .formula import FormulaError, evaluate_formula
from .identity import project_hash
from .integration import BuilderWorkflow, IntegrationError
from .loads import combined_loads, parse_element_list
from .project_io import ProjectFileError
from .project_shell import ProjectShell
from .python_export import generate_python_script
from .results import ResultsProcessor
from .section_library import SectionLibrary
from .units import LENGTH_TO_METRES, convert_project_units


NAVY = "#1e293b"
BLUE = "#2563eb"
INK = "#0f172a"
MUTED = "#64748b"
BACKGROUND = "#f1f5f9"
BORDER = "#dbe3ec"
SUPPORT_PRESETS = {
    "Pinned": ("fixed", "fixed", "free"),
    "Fixed": ("fixed", "fixed", "fixed"),
    "Roller Y": ("free", "fixed", "free"),
    "Roller X": ("fixed", "free", "free"),
}


class Phase1App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("anaStruct Builder")
        self.geometry("1440x900")
        self.minsize(900, 600)
        self.configure(background=BACKGROUND)
        self.shell = None
        self._last_results = None
        self._project_path = None
        self._mode = "Select"
        self._support_preset = "Pinned"
        self._element_start = None
        self._pen_points = []
        self._right_start = None
        self._drag_node_id = None
        self._drag_world_start = None
        self._sketch_dragged = False
        self.preview_canvases = []
        self._inline_drafts = {"load_cases": {}, "combinations": {}}
        self._combination_cell_drafts = {}
        self._build()
        self.new_project()

    def _build(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background="white", fieldbackground="white",
                        foreground=INK, rowheight=27, borderwidth=1, relief="solid")
        style.configure("Treeview.Heading", background="#f8fafc", foreground=MUTED,
                        font=("Segoe UI", 9, "bold"), relief="solid", borderwidth=1)
        style.map("Treeview", background=[("selected", "#dbeafe")],
                  foreground=[("selected", INK)])
        style.configure("TNotebook", background="white", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 7))

        header = tk.Frame(self, bg=NAVY, height=52)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="anaStruct Builder", bg=NAVY, fg="white",
                 font=("Segoe UI", 12, "bold")).pack(side="left", padx=(18, 22))
        self.nav_buttons = {}
        for name in ("Model", "Geometry", "Sections", "Loads", "Results"):
            button = tk.Button(
                header, text=name, command=lambda view=name: self.show_view(view),
                bg=NAVY, fg="#cbd5e1", activebackground="#334155",
                activeforeground="white", relief="flat", borderwidth=0,
                font=("Segoe UI", 10), padx=12, cursor="hand2",
            )
            button.pack(side="left", fill="y")
            self.nav_buttons[name] = button
        tk.Label(header, text="Units", bg=NAVY, fg="#cbd5e1").pack(side="left", padx=(8, 3))
        units_now = self.shell.project["units"] if self.shell else {"length": "m", "force": "kN"}
        self.units_var = tk.StringVar(value=self._unit_label(units_now))
        self.units_picker = ttk.Combobox(
            header, textvariable=self.units_var, state="readonly",
            values=("kN, m", "N, mm", "kN, mm", "N, m"), width=9)
        self.units_picker.pack(side="left", padx=3)
        self.units_picker.bind("<<ComboboxSelected>>", self._change_units)
        self._button(header, "Solve  >  F5", self.solve, primary=True).pack(
            side="right", padx=(6, 14), pady=8)
        self._button(header, "Save", self.save_project, dark=True).pack(
            side="right", padx=4, pady=8)
        self._button(header, "Open", self.open_project, dark=True).pack(
            side="right", padx=4, pady=8)
        self._button(header, "New", self.new_project, dark=True).pack(
            side="right", padx=4, pady=8)

        self.content = tk.Frame(self, bg=BACKGROUND)
        self.content.pack(fill="both", expand=True)
        self.views = {name: tk.Frame(self.content, bg=BACKGROUND)
                      for name in self.nav_buttons}
        self._build_model()
        self._build_geometry()
        self._build_sections()
        self._build_loads()
        self._build_results()

        status = tk.Frame(self, bg="white", height=30, highlightbackground=BORDER,
                          highlightthickness=1)
        status.pack(fill="x", side="bottom")
        self.status_text = tk.StringVar(value="Ready")
        self.project_text = tk.StringVar(value="Untitled")
        tk.Label(status, textvariable=self.status_text, bg="white", fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=14)
        tk.Label(status, text="Frame: 2D", bg="white", fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="right", padx=14)
        tk.Label(status, textvariable=self.project_text, bg="white", fg=INK,
                 font=("Segoe UI", 9)).pack(side="right", padx=14)
        self.bind("<F5>", lambda _event: self.solve())
        self.bind("<Control-s>", lambda _event: self.save_project())
        self.bind("<Control-z>", lambda _event: self.undo())
        self.bind("<Control-y>", lambda _event: self.redo())
        self.bind("<Escape>", lambda _event: self.set_mode("Select"))
        self.show_view("Model")

    def _button(self, parent, text, command, primary=False, dark=False):
        bg = BLUE if primary else ("#334155" if dark else "white")
        fg = "white" if primary or dark else INK
        return tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                         activebackground="#1d4ed8" if primary else "#e2e8f0",
                         activeforeground="white" if primary else INK,
                         relief="flat", borderwidth=0, padx=10, pady=5,
                         font=("Segoe UI", 9, "bold" if primary else "normal"),
                         cursor="hand2")

    @staticmethod
    def _unit_label(units):
        return f"{units['force']}, {units['length']}"

    def _change_units(self, _event=None):
        force, length = [part.strip() for part in self.units_var.get().split(",")]
        try:
            self.shell.execute({"type": "set_units",
                                "units": {"force": force, "length": length}})
            self.refresh()
        except CommandError as exc:
            self.units_var.set(self._unit_label(old_units))
            messagebox.showerror("Units", str(exc), parent=self)

    def _card(self, parent, title):
        card = tk.Frame(parent, bg="white", highlightbackground=BORDER,
                        highlightthickness=1)
        card.title_label = tk.Label(card, text=title, bg="white", fg=INK,
                                    font=("Segoe UI", 10, "bold"), anchor="w")
        card.title_label.pack(fill="x", padx=14, pady=(12, 8))
        return card

    def _table(self, parent, columns):
        frame = tk.Frame(parent, bg="white")
        frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        table = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        table.configure(style=f"Table{id(table)}.Treeview")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=table.xview)
        gridlines = []
        redraw_pending = [None]

        def draw_gridlines():
            for line in gridlines:
                line.destroy()
            gridlines.clear()
            width, height = table.winfo_width(), table.winfo_height()
            if width <= 1 or height <= 1:
                return
            first_fraction = table.xview()[0]
            total_width = sum(table.column(column, "width") for column in columns)
            x_offset = first_fraction * total_width
            x = -x_offset
            for column in columns:
                x += table.column(column, "width")
                if 0 < x < width:
                    line = tk.Frame(frame, bg="#cbd5e1", width=1)
                    line.place(x=round(x) - 1, y=0, width=1, height=height)
                    gridlines.append(line)
            first_item = ""
            for y in range(height):
                first_item = table.identify_row(y)
                if first_item:
                    break
            first_row = table.bbox(first_item, "#1") if first_item else None
            if first_row:
                header_bottom = first_row[1]
                y_positions = [header_bottom]
                item = first_item
                while item:
                    row = table.bbox(item, "#1")
                    if not row or row[1] >= height:
                        break
                    y_positions.append(row[1] + row[3])
                    item = table.next(item)
                for y in y_positions:
                    if 0 < y < height:
                        line = tk.Frame(frame, bg="#cbd5e1", height=1)
                        line.place(x=0, y=round(y) - 1, width=width, height=1)
                        gridlines.append(line)

        def schedule_gridlines():
            if redraw_pending[0] is None:
                def redraw():
                    redraw_pending[0] = None
                    draw_gridlines()
                redraw_pending[0] = table.after_idle(redraw)

        def update_vertical_scrollbar(*args):
            scrollbar.set(*args)
            schedule_gridlines()

        def update_horizontal_scrollbar(*args):
            horizontal.set(*args)
            schedule_gridlines()

        table.configure(yscrollcommand=update_vertical_scrollbar,
                        xscrollcommand=update_horizontal_scrollbar)
        horizontal.pack(side="bottom", fill="x")
        scrollbar.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        table.bind("<Configure>", lambda _event: schedule_gridlines(), add="+")
        table._refresh_gridlines = schedule_gridlines
        for column in columns:
            table.heading(column, text=column.replace(" ", "\n"))
            table.column(column, width=max(55, len(column) * 7), minwidth=45, stretch=False)
        return table

    def _build_model(self):
        view = self.views["Model"]
        layout = tk.PanedWindow(view, orient="horizontal", bg=BORDER, sashwidth=7,
                                relief="flat")
        self.model_layout = layout
        layout.pack(fill="both", expand=True)
        rail = tk.Frame(layout, bg="white", width=145, highlightbackground=BORDER,
                        highlightthickness=1)
        rail.pack_propagate(False)
        self.tool_buttons = {}
        for heading, tools in (("DRAW", ("Node", "Element", "Draw")),
                               ("ASSIGN", ("Support", "Pin support", "Roller Y", "Roller X",
                                           "Nodal load", "Member load", "Section"))):
            tk.Label(rail, text=heading, bg="white", fg=MUTED,
                     font=("Segoe UI", 8, "bold"), anchor="w").pack(
                         fill="x", padx=14, pady=(16, 5))
            for name in tools:
                if name == "Section":
                    action = self._assign_section
                elif name in ("Support", "Pin support", "Roller Y", "Roller X",
                              "Nodal load", "Member load"):
                    action = lambda tool=name: self._activate_assignment(tool)
                else:
                    action = lambda mode=name: self.set_mode(mode)
                icons = {"Node": "\u25cf", "Element": "\u2571", "Draw": "\u270e",
                         "Support": "\u25b2", "Pin support": "\u25b2",
                         "Roller Y": "\u25b3", "Roller X": "\u25b3",
                         "Nodal load": "\u2193", "Member load": "\u21ca", "Section": ""}
                button = self._button(rail, f"{icons[name]}  {name}", action)
                button.configure(anchor="w", padx=12)
                button.pack(fill="x", padx=6, pady=1)
                self.tool_buttons[name] = button

        inspector = tk.Frame(layout, bg="white", width=350, highlightbackground=BORDER,
                             highlightthickness=1)
        inspector.pack_propagate(False)
        self.model_summary = tk.StringVar()
        self.selection_summary = tk.StringVar(value="No selection")
        tk.Label(inspector, textvariable=self.selection_summary, bg="white", fg=INK,
                 font=("Segoe UI", 10, "bold"), anchor="w", wraplength=220,
                 justify="left").pack(fill="x", padx=16)
        self.modify_panel = tk.Frame(inspector, bg="white")
        self.modify_panel.pack(fill="x", padx=16, pady=12)
        self.modify_title = tk.StringVar(value="Replicate selection")
        tk.Label(self.modify_panel, textvariable=self.modify_title, bg="white", fg=INK,
                 font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", pady=(0, 6))
        self.dx, self.dx_label = self._field(self.modify_panel, "dx (m)", "1.5")
        self.dy, self.dy_label = self._field(self.modify_panel, "dy (m)", "0")
        self.copies = self._field(self.modify_panel, "Number of copies", "1")
        self.include_elements = tk.BooleanVar(value=True)
        self.copy_supports_loads = tk.BooleanVar(value=False)
        tk.Checkbutton(self.modify_panel, text="Include connected elements",
                       variable=self.include_elements, bg="white", fg=INK,
                       anchor="w").pack(fill="x")
        tk.Checkbutton(self.modify_panel, text="Copy supports and loads",
                       variable=self.copy_supports_loads, bg="white", fg=INK,
                       anchor="w").pack(fill="x")
        self._button(self.modify_panel, "Apply", self.apply_modify, primary=True).pack(
            fill="x", pady=(8, 0))
        self.modify_panel.pack_forget()
        self.model_notebook = ttk.Notebook(inspector)
        self.model_notebook.pack(fill="both", expand=True, padx=4, pady=8)
        self.model_tables = {}
        for name, headings in (
            ("Nodes", ("ID", "X", "Y")),
            ("Elements", ("ID", "Node I", "Node J", "Section", "Beta deg", "Release I", "Release J")),
            ("Supports", ("ID", "Node", "X", "Y", "Rotation", "Spring stiffness")),
            ("Nodal loads", ("ID", "Case", "Node", "FX", "FY", "MZ")),
            ("Member loads", ("ID", "Case", "Element", "Direction", "Value")),
        ):
            frame = tk.Frame(self.model_notebook, bg="white")
            self.model_notebook.add(frame, text=name)
            self.model_tables[name] = self._table(frame, headings)
            collection = {"Nodes": "nodes", "Elements": "elements", "Supports": "supports",
                          "Nodal loads": "nodal_loads", "Member loads": "member_loads"}[name]
            self._editable_table(frame, self.model_tables[name], collection)

        center = tk.PanedWindow(layout, orient="vertical", bg=BORDER, sashwidth=5,
                                relief="flat")
        canvas_frame = tk.Frame(center, bg="white")
        center.add(canvas_frame, minsize=180, stretch="always")
        view_bar = tk.Frame(canvas_frame, bg="white")
        view_bar.pack(fill="x")
        for label, action in (("Fit model", self.fit_model), ("Undo", self.undo),
                              ("Redo", self.redo)):
            self._button(view_bar, label, action).pack(side="left", padx=2)
        self.local_axes = tk.BooleanVar(value=False)
        tk.Checkbutton(view_bar, text="Local axes", variable=self.local_axes,
                       command=self._toggle_local_axes, bg="white").pack(side="left")
        tk.Label(view_bar, text="Load case", bg="white", fg=MUTED).pack(side="left", padx=(12, 4))
        self.canvas_case = tk.StringVar(value="All")
        self.canvas_case_picker = ttk.Combobox(view_bar, textvariable=self.canvas_case,
                                               state="readonly", width=8)
        self.canvas_case_picker.pack(side="left")
        self.canvas_case_picker.bind("<<ComboboxSelected>>", self._change_canvas_case)
        self.graphical_canvas = GraphicalCanvas(canvas_frame, grid=0.005)
        self.graphical_canvas.viewport.offset_x = 60
        self.graphical_canvas.viewport.offset_y = 400
        self.graphical_canvas.widget.pack(fill="both", expand=True)
        self.graphical_canvas.widget.bind("<ButtonRelease-1>", self._canvas_release)
        self.graphical_canvas.widget.bind("<Motion>", self._canvas_motion)
        self.graphical_canvas.widget.bind("<ButtonPress-1>", self._canvas_press)
        self.graphical_canvas.widget.bind("<B1-Motion>", self._canvas_drag)
        self.graphical_canvas.widget.bind("<Double-Button-1>", self._canvas_double_click)
        self.graphical_canvas.widget.bind("<ButtonPress-3>", self._right_press)
        self.graphical_canvas.widget.bind("<ButtonRelease-3>", self._right_release)
        self.graphical_canvas.widget.bind("<Delete>", lambda _event: self._delete_graphical_selection())

        layout.add(rail, minsize=110, stretch="never")
        layout.add(center, minsize=300, stretch="always")
        layout.add(inspector, minsize=220, stretch="always")

    def _field(self, parent, label, default):
        label_widget = tk.Label(parent, text=label, bg="white", fg=MUTED,
                                font=("Segoe UI", 9), anchor="w")
        label_widget.pack(fill="x", pady=(6, 2))
        value = tk.StringVar(value=default)
        ttk.Entry(parent, textvariable=value).pack(fill="x")
        return value, label_widget

    def _editable_table(self, parent, table, collection, add_label="Add"):
        if collection in ("nodes", "elements"):
            table.configure(selectmode="extended")
        controls = tk.Frame(parent, bg="white")
        controls.pack(fill="x", padx=10, pady=(0, 8))
        if collection not in self._inline_drafts:
            self._button(controls, add_label, lambda: self._edit_item(collection)).pack(side="left")
        self._button(controls, "Edit", lambda: self._edit_selected(table, collection)).pack(side="left")
        self._button(controls, "Delete", lambda: self._delete_selected(table, collection)).pack(side="left")
        table.bind("<Double-1>", lambda event: self._edit_cell(table, collection, event))
        table.bind("<Delete>", lambda _event: self._delete_selected(table, collection))
        table.bind("<<TreeviewSelect>>", lambda _event: self._select_table_rows(table, collection))

    def _select_table_rows(self, table, collection):
        if not self.shell or not table.selection() or self.focus_get() is not table:
            return
        ids = {int(table.item(item, "values")[0]) for item in table.selection()
               if table.item(item, "values")[0] != ""}
        if not ids:
            return
        project = self.shell.project
        rows = [row for row in project[collection] if row["id"] in ids]
        nodes, elements = set(), set()
        if collection == "nodes":
            nodes = ids
        elif collection == "elements":
            elements = ids
        elif collection in ("supports", "nodal_loads"):
            nodes = {row["node_id"] for row in rows}
        elif collection == "member_loads":
            elements = {row["element_id"] for row in rows}
        elif collection == "sections":
            elements = {row["id"] for row in project["elements"] if row["section_id"] in ids}
        elif collection == "materials":
            section_ids = {row["id"] for row in project["sections"] if row["material_id"] in ids}
            elements = {row["id"] for row in project["elements"] if row["section_id"] in section_ids}
        elif collection in ("load_cases", "combinations"):
            case_ids = ids if collection == "load_cases" else {
                factor["case_id"] for row in rows for factor in row["factors"]}
            nodes = {row["node_id"] for row in project["nodal_loads"] if row["case_id"] in case_ids}
            elements = {row["element_id"] for row in project["member_loads"] if row["case_id"] in case_ids}
        else:
            return
        case_id = (rows[0]["id"] if collection == "load_cases" and len(rows) == 1
                   else rows[0]["case_id"] if collection in ("member_loads", "nodal_loads")
                   and len(rows) == 1 else None)
        if case_id is not None:
            case = next(row for row in project["load_cases"] if row["id"] == case_id)
            self.canvas_case.set(f"{case_id}: {case['name']}")
            self._change_canvas_case()
        selection = self.graphical_canvas.selection
        if selection.nodes == nodes and selection.elements == elements:
            return
        selection.nodes, selection.elements = nodes, elements
        self._refresh_canvases()
        self._update_model_summary()

    def _refresh_canvases(self):
        self.graphical_canvas.refresh()
        for canvas in self.preview_canvases:
            canvas.refresh()
        if hasattr(self, "result_canvas"):
            self.result_canvas.refresh()

    def _toggle_local_axes(self):
        for canvas in [self.graphical_canvas, *self.preview_canvases, self.result_canvas]:
            canvas.show_local_axes = self.local_axes.get()
        self._refresh_canvases()

    def _center_dialog(self, dialog):
        dialog.update_idletasks()
        self.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - dialog.winfo_reqheight()) // 2
        # "=+negative" is an absolute virtual-desktop coordinate, not a right-edge offset.
        dialog.geometry(f"=+{x}+{y}")

    def _assign_section(self):
        project = self.shell.project
        if not project["sections"]:
            messagebox.showinfo("Assign section", "Add a project section first.", parent=self)
            return
        dialog = tk.Toplevel(self)
        dialog.title("Assign section")
        dialog.transient(self)
        tk.Label(dialog, text="Elements (comma separated)").grid(row=0, column=0, padx=8, pady=8)
        ids = tk.StringVar(value=", ".join(map(str, sorted(self.graphical_canvas.selection.elements))))
        ttk.Entry(dialog, textvariable=ids).grid(row=0, column=1, padx=8)
        tk.Label(dialog, text="Section").grid(row=1, column=0, padx=8)
        section = ttk.Combobox(dialog, state="readonly",
                               values=[f"{s['id']}: {s['name']}" for s in project["sections"]])
        section.current(0)
        section.grid(row=1, column=1, padx=8)

        def save():
            try:
                targets = parse_element_list(ids.get())
                known = {e["id"] for e in project["elements"]}
                if set(targets) - known:
                    raise ValueError(f"Unknown element IDs: {sorted(set(targets) - known)}")
                section_id = int(section.get().split(":", 1)[0])
                self.shell.execute({"type": "batch", "commands": [
                    {"type": "replace", "collection": "elements", "id": e["id"],
                     "item": {**e, "section_id": section_id}}
                    for e in project["elements"] if e["id"] in targets]})
                dialog.destroy()
                self.refresh()
                self.set_mode("Select")
            except (CommandError, ValueError) as exc:
                messagebox.showerror("Assign section", str(exc), parent=dialog)

        self._button(dialog, "Save", save, primary=True).grid(row=2, column=1, padx=8, pady=8)
        self._center_dialog(dialog)
        dialog.grab_set()
        dialog.wait_window()

    def _add_preview(self, parent):
        card = self._card(parent, "Live preview")
        canvas = GraphicalCanvas(card, grid=0, width=320, height=240)
        canvas.selection = self.graphical_canvas.selection
        canvas.widget.pack(fill="both", expand=True, padx=8, pady=8)
        self.preview_canvases.append(canvas)
        return card

    def _edit_selected(self, table, collection):
        selection = table.selection()
        if not selection:
            messagebox.showinfo("Edit", "Select a row first.", parent=self)
            return
        self._edit_cell(table, collection, row=selection[0], column=1)

    def _edit_cell(self, table, collection, event=None, row=None, column=None):
        fields = {
            "nodes": ("id", "x", "y"),
            "elements": ("id", "node_i", "node_j", "section_id", "beta_deg", "release_i", "release_j"),
            "supports": ("id", "node_id", "x", "y", "rotation", "rotation_stiffness"),
            "materials": ("id", "name", "elastic_modulus"),
            "sections": ("id", "name", "material_id", "width", "depth", "area", "ixx", "iyy"),
            "load_cases": ("id", "name"),
            "member_loads": ("id", "case_id", "element_id", "direction", "value"),
            "nodal_loads": ("id", "case_id", "node_id", "fx", "fy", "mz"),
            "combinations": ("id", "name", "run", *sum(
                ((f"case_id_{index}", f"factor_{index}") for index in range(1, 6)), ())),
        }
        if event is not None:
            row = table.identify_row(event.y)
            identified = table.identify_column(event.x)
            column = int(identified[1:]) - 1 if identified else None
        editable_id = collection in ("load_cases", "combinations") and column == 0
        if (not row or column is None or column < 0 or column >= len(fields[collection])
                or (column == 0 and not editable_id)):
            return
        bbox = table.bbox(row, f"#{column + 1}")
        if not bbox:
            return
        field = fields[collection][column]
        project = self.shell.project
        draft = collection in self._inline_drafts and (
            row == "new" or row in self._inline_drafts[collection])
        if editable_id and draft:
            return
        item_id = None if draft else int(table.item(row, "values")[0])
        item = (self._inline_drafts[collection].get(row, {
            "name": "", **({"run": True, "factors": []} if collection == "combinations" else {})
        }).copy() if draft else next(item for item in project[collection] if item["id"] == item_id))
        choices = None
        if collection == "elements" and field == "section_id":
            choices = ["Unassigned"] + [f"{s['id']}: {s['name']}" for s in project["sections"]]
            value = next((choice for choice in choices[1:]
                          if choice.startswith(f"{item[field]}: ")), "Unassigned")
        else:
            value = item[field] if field in item else table.item(row, "values")[column]
            if field == "factors":
                value = ", ".join(f"{f['case_id']}:{f['factor']}" for f in value)
            if field in ("run", "release_i", "release_j"):
                choices = ["False", "True"]
            elif collection == "supports" and field in ("x", "y"):
                choices = ["free", "fixed"]
            elif collection == "supports" and field == "rotation":
                choices = ["free", "fixed", "spring"]
            elif field == "direction":
                choices = ["global_x", "global_y", "local_y"]
        editor = (ttk.Combobox(table, values=choices, state="readonly") if choices is not None
                  else ttk.Entry(table))
        editor.place(x=bbox[0], y=bbox[1], width=bbox[2], height=bbox[3])
        if choices is not None:
            editor.set("" if value is None else str(value))
        else:
            editor.insert(0, "" if value is None else str(value))
        editor.focus_set()
        if isinstance(editor, ttk.Entry):
            editor.selection_range(0, "end")
        finished = False
        pending_spring = False

        def finish(_event=None, cancel=False):
            nonlocal finished, editor, pending_spring
            if finished:
                return
            if cancel:
                finished = True
                editor.destroy()
                return
            try:
                text = editor.get().strip()
                if field == "id":
                    new_id = evaluate_formula(text)
                    if type(new_id) is not int or new_id < 1:
                        raise ValueError("ID must be a positive integer.")
                    self.shell.execute({"type": "renumber", "collection": collection,
                                        "id": item_id, "new_id": new_id})
                    if collection == "combinations":
                        cells = self._combination_cell_drafts.pop(item_id, None)
                        if cells is not None:
                            self._combination_cell_drafts[new_id] = cells
                    elif collection == "load_cases":
                        for cells in self._combination_cell_drafts.values():
                            for index in range(0, 10, 2):
                                if cells[index].strip() == str(item_id):
                                    cells[index] = str(new_id)
                    finished = True
                    editor.destroy()
                    self.refresh()
                    return
                combination_factor_field = (
                    collection == "combinations"
                    and field.startswith(("case_id_", "factor_"))
                )
                update_field = "factors" if combination_factor_field else field
                combination_cells = None
                if combination_factor_field:
                    combination_cells = list(item.get(
                        "factor_cells", self._combination_cells(table.item(row, "values"))))
                    pair_column = fields[collection].index(field) - 3
                    combination_cells[pair_column] = text
                    value, incomplete = self._parse_combination_cells(combination_cells)
                    if incomplete:
                        if draft:
                            updated = {**item, "factor_cells": combination_cells,
                                       "factors": value}
                            token = row if row != "new" else f"draft-{len(self._inline_drafts[collection]) + 1}"
                            while row == "new" and token in self._inline_drafts[collection]:
                                token += "-"
                            self._inline_drafts[collection][token] = updated
                            finished = True
                            editor.destroy()
                            self.refresh()
                        else:
                            self._combination_cell_drafts[item_id] = combination_cells
                            table.set(row, self._combination_cell_column(pair_column), text)
                            finished = True
                            editor.destroy()
                        return
                if (collection == "supports" and field == "rotation"
                        and text == "spring" and item["rotation_stiffness"] is None
                        and not pending_spring):
                    finished = True
                    editor.destroy()
                    editor = ttk.Entry(table)
                    editor.place(x=bbox[0], y=bbox[1], width=bbox[2], height=bbox[3])
                    pending_spring = True
                    finished = False
                    editor.bind("<Return>", finish)
                    editor.bind("<Escape>", lambda event: finish(event, cancel=True))
                    editor.bind("<FocusOut>", finish)
                    self.status_text.set("Enter the spring stiffness, then press Enter.")
                    editor.focus_set()
                    return
                if pending_spring:
                    value = "spring"
                    spring_stiffness = evaluate_formula(text)
                elif combination_factor_field:
                    pass
                elif field == "section_id" and collection == "elements":
                    value = None if text == "Unassigned" else int(text.split(":", 1)[0])
                elif field in ("name", "direction") or (collection == "supports" and field in ("x", "y", "rotation")):
                    value = text
                elif field in ("run", "release_i", "release_j"):
                    value = text == "True"
                elif field == "factors":
                    value = []
                    for part in text.split(","):
                        if part.strip():
                            case, factor = part.split(":")
                            value.append({"case_id": int(case.strip()), "factor": evaluate_formula(factor)})
                elif field == "rotation_stiffness" and not text:
                    value = None
                else:
                    value = evaluate_formula(text)
                if draft:
                    if field == "name" and not value:
                        if item["name"]:
                            raise ValueError("A name is required.")
                        finished = True
                        editor.destroy()
                        return
                    updated = {**item, update_field: value}
                    if combination_cells is not None:
                        updated["factor_cells"] = combination_cells
                    combination_complete = True
                    if collection == "combinations" and updated.get("factor_cells") is not None:
                        updated["factors"], incomplete = self._parse_combination_cells(
                            updated["factor_cells"])
                        combination_complete = not incomplete
                    if updated["name"] and (
                            collection == "load_cases"
                            or (updated["factors"] and combination_complete)):
                        saved_item = {key: item_value for key, item_value in updated.items()
                                      if key != "factor_cells"}
                        self.shell.execute({"type": "add", "collection": collection, "item": {
                            "id": self._next_load_id(collection),
                            **saved_item}})
                        self._inline_drafts[collection].pop(row, None)
                    else:
                        token = row if row != "new" else f"draft-{len(self._inline_drafts[collection]) + 1}"
                        while row == "new" and token in self._inline_drafts[collection]:
                            token += "-"
                        self._inline_drafts[collection][token] = updated
                    finished = True
                    editor.destroy()
                    self.refresh()
                    return
                target_ids = [item_id]
                if collection == "elements" and field == "section_id" and row in table.selection():
                    target_ids = [int(table.item(selected, "values")[0]) for selected in table.selection()]
                updates = {update_field: value}
                if pending_spring:
                    updates["rotation_stiffness"] = spring_stiffness
                if collection == "supports" and field == "rotation" and value != "spring":
                    updates["rotation_stiffness"] = None
                commands = [{"type": "replace", "collection": collection, "id": target["id"],
                             "item": {**target, **updates}}
                            for target in project[collection] if target["id"] in target_ids]
                if collection == "elements" and field in ("node_i", "node_j"):
                    commands.append({"type": "renumber_nodes"})
                self.shell.execute({"type": "batch", "commands": commands})
                if combination_factor_field:
                    self._combination_cell_drafts.pop(item_id, None)
                if collection == "elements" and field in ("node_i", "node_j"):
                    self.graphical_canvas.selection.clear()
                finished = True
                editor.destroy()
                self.refresh()
                if collection == "elements" and field == "section_id":
                    self.set_mode("Select")
            except (CommandError, FormulaError, ValueError) as exc:
                finished = True
                messagebox.showerror("Edit failed", str(exc), parent=self)
                finished = False
                editor.focus_set()
        editor.bind("<Return>", finish)
        editor.bind("<Escape>", lambda event: finish(event, cancel=True))
        editor.bind("<FocusOut>", finish)
        if choices is not None:
            editor.bind("<<ComboboxSelected>>", finish)
        return "break"

    def _delete_selected(self, table, collection):
        selection = table.selection()
        if not selection:
            messagebox.showinfo("Delete", "Select a row first.", parent=self)
            return
        if collection in self._inline_drafts:
            for row in selection:
                self._inline_drafts[collection].pop(row, None)
        ids = [int(table.item(item, "values")[0]) for item in selection
               if table.item(item, "values")[0] != ""]
        if not ids:
            self.refresh()
            return
        item_id = ids[0]
        description = ", ".join(map(str, ids))
        if not messagebox.askyesno("Delete", f"Delete {collection} {description}?", parent=self):
            return
        if collection == "nodes":
            if len(ids) == 1:
                self._delete_node(item_id)
            else:
                self.graphical_canvas.selection.select_nodes(ids)
                self._delete_graphical_selection(confirm=False)
            return
        if collection == "elements":
            self._delete_elements(ids)
            return
        try:
            self.shell.execute({"type": "delete", "collection": collection, "id": item_id})
            if collection == "combinations":
                self._combination_cell_drafts.pop(item_id, None)
            self.refresh()
        except CommandError as exc:
            messagebox.showerror("Delete failed", str(exc), parent=self)

    def _delete_elements(self, element_ids):
        project = self.shell.project
        commands = []
        for element_id in sorted(set(element_ids)):
            if not any(row["id"] == element_id for row in project["elements"]):
                continue
            commands.extend({"type": "delete", "collection": "member_loads",
                             "id": load["id"]}
                            for load in project["member_loads"]
                            if load["element_id"] == element_id)
            commands.append({"type": "delete", "collection": "elements", "id": element_id})
        if not commands:
            return
        commands.extend(({"type": "renumber_elements"}, {"type": "renumber_nodes"}))
        try:
            self.shell.execute({"type": "batch", "commands": commands})
            self.graphical_canvas.selection.clear()
            self.refresh()
        except CommandError as exc:
            messagebox.showerror("Delete failed", str(exc), parent=self)

    def _delete_node(self, node_id):
        project = self.shell.project
        incident = [e for e in project["elements"]
                    if node_id in (e["node_i"], e["node_j"])]
        reconnect = False
        if incident:
            answer = messagebox.askyesno(
                "Delete node",
                (f"Reconnect the two connected elements at node {node_id} into one element?"
                 if len(incident) == 2 else
                 f"Node {node_id} has {len(incident)} connected element(s), so reconnection is not possible. Delete the node and those elements?"),
                parent=self)
            if len(incident) == 2:
                reconnect = answer
            elif not answer:
                return
        if reconnect:
            neighbors = []
            for element in incident:
                neighbors.append(element["node_j"] if element["node_i"] == node_id
                                 else element["node_i"])
            if neighbors[0] == neighbors[1]:
                messagebox.showerror("Delete node", "The connected elements share the same other node.",
                                     parent=self)
                return
            attached_support = any(s["node_id"] == node_id for s in project["supports"])
            attached_loads = [l for l in project["nodal_loads"] if l["node_id"] == node_id]
            if attached_support or attached_loads:
                messagebox.showerror(
                    "Delete node",
                    "Move or remove supports and nodal loads at this node before reconnecting its elements.",
                    parent=self)
                return
            first, second = incident
            center_release = any(
                element["release_i"] if element["node_i"] == node_id else element["release_j"]
                for element in incident
            )
            if center_release:
                messagebox.showerror(
                    "Delete node",
                    "The connected elements have an end release at this node. Remove the release before reconnecting them.",
                    parent=self)
                return
            if any(first[key] != second[key] for key in ("section_id", "beta_deg")):
                use_first = messagebox.askyesno(
                    "Element definitions differ",
                    f"Use the definition from element {first['id']}? Choose No to use element {second['id']}.",
                    parent=self)
                source_element = first if use_first else second
            else:
                source_element = first
            loads = []
            local_y_alignment = []
            node_map = {node["id"]: node for node in project["nodes"]}
            start_node, end_node = node_map[neighbors[0]], node_map[neighbors[1]]
            new_dx, new_dy = end_node["x"] - start_node["x"], end_node["y"] - start_node["y"]
            new_length = math.hypot(new_dx, new_dy)
            for element in incident:
                a, b = node_map[element["node_i"]], node_map[element["node_j"]]
                dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                same_local_y = ((-dy / math.hypot(dx, dy)) * (-new_dy / new_length)
                                + (dx / math.hypot(dx, dy)) * (new_dx / new_length)) >= 0
                local_y_alignment.append(same_local_y)
                loads.append(sorted(
                    (l["case_id"], l["direction"],
                     l["value"] if l["direction"] != "local_y" or same_local_y else -l["value"])
                    for l in project["member_loads"] if l["element_id"] == element["id"]
                ))
            if loads[0] != loads[1]:
                messagebox.showerror(
                    "Delete node",
                    "Connected elements have different member loads. Remove or make their loads match before reconnecting.",
                    parent=self)
                return
            # Keep end releases attached to the corresponding outside node.
            properties = dict(source_element)
            properties.update(
                id=min(e["id"] for e in incident),
                node_i=neighbors[0], node_j=neighbors[1],
            )
            for end_name, neighbor in (("i", neighbors[0]), ("j", neighbors[1])):
                matching = next(e for e in incident if neighbor in (e["node_i"], e["node_j"]))
                properties[f"release_{end_name}"] = (
                    matching["release_i"] if matching["node_i"] == neighbor
                    else matching["release_j"]
                )
            commands = []
            for element in incident:
                commands.extend({"type": "delete", "collection": "member_loads",
                                 "id": load["id"]}
                                for load in project["member_loads"]
                                if load["element_id"] == element["id"])
                commands.append({"type": "delete", "collection": "elements",
                                 "id": element["id"]})
            commands.append({"type": "delete", "collection": "nodes", "id": node_id})
            commands.append({"type": "add", "collection": "elements", "item": properties})
            source_loads = [l for l in project["member_loads"]
                            if l["element_id"] == first["id"]]
            next_load_id = max((l["id"] for l in project["member_loads"]), default=0) + 1
            for load in source_loads:
                load_value = (load["value"] if load["direction"] != "local_y"
                              or local_y_alignment[0] else -load["value"])
                commands.append({"type": "add", "collection": "member_loads", "item": {
                    **load, "id": next_load_id, "element_id": properties["id"],
                    "value": load_value}})
                next_load_id += 1
        else:
            commands = []
            for element in incident:
                commands.extend({"type": "delete", "collection": "member_loads",
                                 "id": load["id"]}
                                for load in project["member_loads"]
                                if load["element_id"] == element["id"])
                commands.append({"type": "delete", "collection": "elements", "id": element["id"]})
            commands.extend({"type": "delete", "collection": "supports", "id": support["id"]}
                            for support in project["supports"] if support["node_id"] == node_id)
            commands.extend({"type": "delete", "collection": "nodal_loads", "id": load["id"]}
                            for load in project["nodal_loads"] if load["node_id"] == node_id)
            commands.append({"type": "delete", "collection": "nodes", "id": node_id})
        commands.extend(({"type": "renumber_elements"}, {"type": "renumber_nodes"}))
        try:
            self.shell.execute({"type": "batch", "commands": commands})
            self.graphical_canvas.selection.clear()
            self.refresh()
        except CommandError as exc:
            messagebox.showerror("Delete failed", str(exc), parent=self)

    def _delete_graphical_selection(self, confirm=True):
        selection = self.graphical_canvas.selection
        nodes = sorted(selection.nodes)
        elements = sorted(selection.elements)
        if not nodes and not elements:
            return
        summary = (f"{len(nodes)} node(s) and {len(elements)} element(s)"
                   if nodes and elements else f"{len(nodes)} node(s)" if nodes
                   else f"{len(elements)} element(s)")
        if confirm and not messagebox.askyesno("Delete selection", f"Delete selected {summary}?", parent=self):
            return
        if len(nodes) == 1 and not elements:
            self._delete_node(nodes[0])
            return
        if not nodes:
            self._delete_elements(elements)
            return
        project = self.shell.project
        commands = []
        targets = set(elements)
        for node_id in nodes:
            targets.update(e["id"] for e in project["elements"]
                           if node_id in (e["node_i"], e["node_j"]))
        for element_id in targets:
            commands.extend({"type": "delete", "collection": "member_loads", "id": load["id"]}
                            for load in project["member_loads"] if load["element_id"] == element_id)
            if any(e["id"] == element_id for e in project["elements"]):
                commands.append({"type": "delete", "collection": "elements", "id": element_id})
        for node_id in nodes:
            commands.extend({"type": "delete", "collection": "supports", "id": support["id"]}
                            for support in project["supports"] if support["node_id"] == node_id)
            commands.extend({"type": "delete", "collection": "nodal_loads", "id": load["id"]}
                            for load in project["nodal_loads"] if load["node_id"] == node_id)
            commands.append({"type": "delete", "collection": "nodes", "id": node_id})
        commands.extend(({"type": "renumber_elements"}, {"type": "renumber_nodes"}))
        try:
            self.shell.execute({"type": "batch", "commands": commands})
            selection.clear()
            self.refresh()
        except CommandError as exc:
            messagebox.showerror("Delete failed", str(exc), parent=self)

    def _edit_item(self, collection, item_id=None, initial=None, support_preset=None):
        project = self.shell.project
        initial = dict(initial or {})
        target_field = {"supports": "node_id", "nodal_loads": "node_id",
                        "member_loads": "element_id"}.get(collection)
        target_ids = initial.pop("node_ids", None)
        if item_id is None and target_field:
            selected = (self.graphical_canvas.selection.elements if target_field == "element_id"
                        else self.graphical_canvas.selection.nodes)
            initial[target_field] = ", ".join(map(str, target_ids or sorted(selected))) or initial.get(target_field, "")
        defaults = {
            "nodes": {"x": 0, "y": 0},
            "elements": {"node_i": "", "node_j": "", "section_id": None,
                         "beta_deg": 0, "release_i": False, "release_j": False},
            "supports": {"node_id": "", "x": "fixed", "y": "fixed",
                         "rotation": "free", "rotation_stiffness": None},
            "materials": {"name": "", "elastic_modulus": self._canonical_material_modulus()},
            "sections": {"name": "", "material_id": "", "width": "", "depth": "",
                         "area": "", "ixx": "", "iyy": ""},
            "load_cases": {"name": ""},
            "member_loads": {"case_id": "", "element_id": "", "direction": "global_y", "value": 0},
            "nodal_loads": {"case_id": "", "node_id": "", "fx": 0, "fy": 0, "mz": 0},
            "combinations": {"name": "", "run": True, "factors": []},
        }
        if item_id is None:
            item = {"id": (self._next_load_id(collection)
                           if collection in ("load_cases", "combinations")
                           else max((row["id"] for row in project[collection]), default=0) + 1),
                    **defaults[collection]}
            if project["load_cases"] and "case_id" in item:
                active_case = self.graphical_canvas.load_case_id
                item["case_id"] = (active_case if active_case is not None
                                   else project["load_cases"][0]["id"])
            if collection == "supports" and support_preset:
                item.update(zip(("x", "y", "rotation"), SUPPORT_PRESETS[support_preset]))
        else:
            item = next(row.copy() for row in project[collection] if row["id"] == item_id)
        item.update(initial)
        dialog = tk.Toplevel(self)
        dialog.title(f"{'Edit' if item_id else 'Add'} {collection.replace('_', ' ')}")
        dialog.transient(self)
        variables = {}
        choices = {
            "direction": ("global_x", "global_y", "local_y"),
            "release_i": ("False", "True"), "release_j": ("False", "True"),
            "run": ("True", "False"),
        }
        if collection == "supports":
            choices.update(x=("fixed", "free"), y=("fixed", "free"),
                           rotation=("free", "fixed", "spring"))
            preset = tk.StringVar(value=support_preset or "Pinned")
            tk.Label(dialog, text="Support preset").grid(row=0, column=0, sticky="w", padx=8, pady=4)
            picker = ttk.Combobox(dialog, textvariable=preset, state="readonly",
                                  values=("Custom", "Pinned", "Fixed", "Roller Y", "Roller X"))
            picker.grid(row=0, column=1, padx=8, pady=4)
        for index, (field, value) in enumerate((pair for pair in item.items() if pair[0] != "id"), 1):
            label = {
                "factors": "factors (case:factor, ...)",
                "elastic_modulus": f"elastic modulus ({project['units']['force']}/{project['units']['length']}^2)",
                "width": f"width ({project['units']['length']})",
                "depth": f"depth ({project['units']['length']})",
                "area": f"area ({project['units']['length']}^2)",
                "ixx": f"Ixx ({project['units']['length']}^4)",
                "iyy": f"Iyy ({project['units']['length']}^4)",
                "rotation_stiffness": f"rotation stiffness ({project['units']['force']} {project['units']['length']})",
                "value": f"value ({project['units']['force']}/{project['units']['length']})",
                "fx": f"Fx ({project['units']['force']})",
                "fy": f"Fy ({project['units']['force']})",
                "mz": f"Mz ({project['units']['force']} {project['units']['length']})",
                "x": f"x ({project['units']['length']})",
                "y": f"y ({project['units']['length']})",
            }.get(field, field.replace("_", " "))
            if collection == "supports" and field in ("x", "y"):
                label = f"{field.upper()} restraint"
            if field == target_field and item_id is None:
                label += " (comma separated)"
            tk.Label(dialog, text=label).grid(row=index, column=0, sticky="w", padx=8, pady=4)
            if field == "factors":
                value = ", ".join(f"{factor['case_id']}:{factor['factor']}" for factor in value)
            variable = tk.StringVar(value="" if value is None else str(value))
            variables[field] = variable
            widget = (ttk.Combobox(dialog, textvariable=variable, values=choices[field],
                                   state="readonly") if field in choices else
                      ttk.Entry(dialog, textvariable=variable))
            widget.grid(row=index, column=1, sticky="ew", padx=8, pady=4)
        if collection == "supports":
            def apply_preset(_event):
                if preset.get() in SUPPORT_PRESETS:
                    for field, value in zip(("x", "y", "rotation"), SUPPORT_PRESETS[preset.get()]):
                        variables[field].set(value)
                    variables["rotation_stiffness"].set("")
            picker.bind("<<ComboboxSelected>>", apply_preset)

        def save():
            try:
                for field, variable in variables.items():
                    value = variable.get().strip()
                    if field == target_field and item_id is None:
                        target_ids = parse_element_list(value)
                        item[field] = target_ids[0]
                    elif field == "factors":
                        item[field] = [{"case_id": int(part.split(":")[0].strip()),
                                        "factor": evaluate_formula(part.split(":")[1].strip())}
                                       for part in value.split(",") if part.strip()]
                    elif field in ("name", "direction") or (collection == "supports" and field in ("x", "y", "rotation")):
                        item[field] = value
                    elif field in ("run", "release_i", "release_j"):
                        item[field] = value == "True"
                    elif field in ("section_id", "rotation_stiffness") and not value:
                        item[field] = None
                    else:
                        item[field] = evaluate_formula(value)
                if (collection == "nodes" and item_id is None and not project["nodes"]
                        and (item["x"], item["y"]) != (0, 0)):
                    raise ValueError("The first node must be at (0, 0).")
                if collection == "supports" and item_id is None:
                    if not self._assign_supports(target_ids, item):
                        return
                elif target_field and item_id is None:
                    self.shell.execute({"type": "batch", "commands": [
                        {"type": "add", "collection": collection,
                         "item": {**item, "id": item["id"] + index, target_field: target}}
                        for index, target in enumerate(target_ids)]})
                else:
                    command = {"type": "replace" if item_id else "add",
                               "collection": collection, "item": item}
                    if item_id:
                        command["id"] = item_id
                    if collection == "elements":
                        self.shell.execute({"type": "batch", "commands": [
                            command, {"type": "renumber_nodes"}]})
                        self.graphical_canvas.selection.clear()
                    else:
                        self.shell.execute(command)
                dialog.destroy()
                self.refresh()
                if target_field:
                    self.set_mode("Select")
            except (CommandError, FormulaError, ValueError, IndexError) as exc:
                messagebox.showerror("Edit failed", str(exc), parent=dialog)
        self._button(dialog, "Save", save, primary=True).grid(
            row=len(variables) + 1, column=1, sticky="e", padx=8, pady=8)
        self._center_dialog(dialog)
        dialog.grab_set()
        dialog.wait_window()

    def _assign_supports(self, node_ids, definition):
        project = self.shell.project
        existing_nodes = [s["node_id"] for s in project["supports"] if s["node_id"] in node_ids]
        if existing_nodes and not messagebox.askyesno(
                "Replace supports",
                f"Replace the existing support on node(s) {', '.join(map(str, existing_nodes))}?",
                parent=self):
            return False
        commands = []
        next_id = max((s["id"] for s in project["supports"]), default=0) + 1
        for node in node_ids:
            existing = next((s for s in project["supports"] if s["node_id"] == node), None)
            support = dict(definition, id=existing["id"] if existing else next_id,
                           node_id=node)
            if existing is None:
                next_id += 1
            commands.append({
                "type": "replace" if existing else "add",
                "collection": "supports", "item": support,
                **({"id": existing["id"]} if existing else {}),
            })
        self.shell.execute({"type": "batch", "commands": commands})
        self.refresh()
        return True

    def _canonical_material_modulus(self):
        mini = {
            "units": {"length": "m", "force": "kN"}, "nodes": [],
            "elements": [], "supports": [], "materials": [{
                "id": 1, "name": "Steel", "elastic_modulus": 205000000.0,
            }], "sections": [], "load_cases": [], "member_loads": [],
            "nodal_loads": [],
        }
        return convert_project_units(
            mini, self.shell.project["units"]["length"],
            self.shell.project["units"]["force"])["materials"][0]["elastic_modulus"]

    def _build_geometry(self):
        view = self.views["Geometry"]
        columns = tk.PanedWindow(view, orient="horizontal", bg=BACKGROUND, sashwidth=8)
        columns.pack(fill="both", expand=True, padx=12, pady=12)
        nodes = self._card(columns, "Nodes")
        self.nodes_card = nodes
        elements = self._card(columns, "Elements")
        supports = self._card(columns, "Supports")
        for card in (nodes, elements, supports):
            columns.add(card, minsize=180, stretch="always")
        columns.add(self._add_preview(columns), minsize=220, stretch="always")
        self.node_table = self._table(nodes, ("ID", "X", "Y"))
        self.element_table = self._table(elements, (
            "ID", "Node I", "Node J", "Section", "Beta deg", "Release I", "Release J"))
        self.support_table = self._table(supports, (
            "ID", "Node", "X", "Y", "Rotation", "Spring stiffness"))
        self._editable_table(nodes, self.node_table, "nodes")
        self._editable_table(elements, self.element_table, "elements")
        self._editable_table(supports, self.support_table, "supports")

    def _build_sections(self):
        view = self.views["Sections"]
        preview = self._add_preview(view)
        preview.pack(side="right", fill="both", expand=True, padx=(0, 12), pady=12)
        card = self._card(view, "Section database")
        card.pack(fill="both", expand=True, padx=12, pady=12)
        tk.Label(card, text="Search the catalogue and select a section to add to the project.",
                 bg="white", fg=MUTED, font=("Segoe UI", 9), anchor="w").pack(
                     fill="x", padx=14, pady=(0, 8))
        self.section_library = SectionLibrary()
        filters = tk.Frame(card, bg="white")
        filters.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(filters, text="Search", bg="white", fg=MUTED).pack(side="left")
        self.section_search = tk.StringVar()
        ttk.Entry(filters, textvariable=self.section_search).pack(side="left", padx=8)
        tk.Label(filters, text="Family", bg="white", fg=MUTED).pack(side="left")
        self.section_family = tk.StringVar(value="All")
        family = ttk.Combobox(filters, textvariable=self.section_family,
                              values=("All", "UB", "UC", "PFC", "Custom"),
                              state="readonly", width=10)
        family.pack(side="left", padx=8)
        family.bind("<<ComboboxSelected>>", lambda _event: self._refresh_section_list())
        self.section_search.trace_add("write", lambda *_args: self._refresh_section_list())
        self.section_table = self._table(card, (
            "Name", "Width (mm)", "Depth (mm)", "Area (mm2)", "Ixx (mm4)", "Iyy (mm4)"))
        self.section_table.bind("<<TreeviewSelect>>", self._select_catalogue_section)
        self._refresh_section_list()
        self._button(card, "Add selected section to project", self._add_selected_section,
                     primary=True).pack(anchor="w", padx=14, pady=(0, 14))
        project_card = self._card(view, "Project sections and materials (double-click to edit)")
        project_card.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        panels = tk.PanedWindow(project_card, orient="horizontal", bg=BACKGROUND)
        panels.pack(fill="both", expand=True)
        section_panel = tk.Frame(panels, bg="white")
        material_panel = tk.Frame(panels, bg="white")
        panels.add(section_panel, stretch="always")
        panels.add(material_panel, stretch="always")
        self.project_section_table = self._table(section_panel, (
            "ID", "Name", "Material", "Width", "Depth", "Area", "Ixx", "Iyy"))
        self.material_table = self._table(material_panel, ("ID", "Name", "E"))
        self._editable_table(section_panel, self.project_section_table, "sections")
        self._editable_table(material_panel, self.material_table, "materials")
        for column in self.section_table["columns"]:
            self.section_table.column(column, width=95, minwidth=60)
            self.section_table.heading(column, text=column.replace(" (", "\n("))

    def _refresh_section_list(self):
        family = self.section_family.get()
        self._section_rows = self.section_library.search(
            self.section_search.get(), None if family == "All" else family)
        self._fill(self.section_table, (
            (s["name"], f"{s['width'] * 1000:g}", f"{s['depth'] * 1000:g}",
             f"{s['area'] * 1e6:g}", f"{s['ixx'] * 1e12:.5g}", f"{s['iyy'] * 1e12:.5g}")
            for s in self._section_rows))

    def _select_catalogue_section(self, _event=None):
        if not self.shell or not self.section_table.selection() or self.focus_get() is not self.section_table:
            return
        name = self.section_table.item(self.section_table.selection()[0], "values")[0]
        ids = {row["id"] for row in self.shell.project["sections"] if row["name"] == name}
        selection = self.graphical_canvas.selection
        selection.nodes = set()
        selection.elements = {row["id"] for row in self.shell.project["elements"]
                              if row["section_id"] in ids}
        self._refresh_canvases()
        self._update_model_summary()

    def _build_loads(self):
        view = self.views["Loads"]
        preview = self._add_preview(view)
        preview.pack(side="right", fill="both", expand=True, padx=(0, 12), pady=12)
        grid = tk.Frame(view, bg=BACKGROUND)
        grid.pack(fill="both", expand=True, padx=12, pady=12)
        for row in range(2):
            grid.rowconfigure(row, weight=1, uniform="loads")
            grid.columnconfigure(row, weight=1, uniform="loads")
        cards = [self._card(grid, title) for title in (
            "Load cases", "Member loads (kN/m)", "Nodal loads (kN, kN m)",
            "Load combinations")]
        self.member_load_card = cards[1]
        self.nodal_load_card = cards[2]
        for index, card in enumerate(cards):
            card.grid(row=index // 2, column=index % 2, sticky="nsew", padx=4, pady=4)
        self.load_case_table = self._table(cards[0], ("ID", "Name"))
        self.member_load_table = self._table(
            cards[1], ("ID", "Case", "Element", "Direction", "Value"))
        self.nodal_load_table = self._table(
            cards[2], ("ID", "Case", "Node", "FX", "FY", "MZ"))
        combination_columns = ["ID", "Name", "Run"]
        for index in range(1, 6):
            combination_columns.extend((f"Case {index}", f"Factor {index}"))
        self.combination_table = self._table(cards[3], combination_columns)
        for card, table, collection in zip(cards, (
            self.load_case_table, self.member_load_table, self.nodal_load_table,
            self.combination_table
        ), ("load_cases", "member_loads", "nodal_loads", "combinations")):
            label = {"load_cases": "Add load case", "combinations": "Add combination"}.get(
                collection, "Add")
            self._editable_table(card, table, collection, label)

    def _build_results(self):
        view = self.views["Results"]
        actions = tk.Frame(view, bg=BACKGROUND)
        actions.pack(fill="x", padx=12, pady=(12, 0))
        tk.Label(actions, text="Results summary", bg=BACKGROUND, fg=INK,
                 font=("Segoe UI", 14, "bold")).pack(side="left")
        self._button(actions, "Export report", self.export_report).pack(side="right", padx=4)
        self._button(actions, "CSV tables", self.export_csv).pack(side="right", padx=4)
        self.results_message = tk.StringVar(value="Solve the model to see results.")
        tk.Label(view, textvariable=self.results_message, bg=BACKGROUND, fg=MUTED,
                 anchor="w", font=("Segoe UI", 9)).pack(fill="x", padx=16, pady=6)
        body = tk.PanedWindow(view, orient="horizontal", bg=BACKGROUND, sashwidth=8)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        keys = self._card(body, "Key results")
        details = self._card(body, "Results by load case or combination")
        body.add(keys, minsize=240, stretch="always")
        body.add(details, minsize=350, stretch="always")
        self.key_filter_button = self._button(
            keys, "Filter key results", lambda: self._filter_result_column(self.key_table))
        self.key_filter_button.pack(anchor="w", padx=10)
        self.key_table = self._table(keys, ("Aspect", "Analysis", "Node / Element", "x (m)", "Value"))
        combo_row = tk.Frame(details, bg="white")
        combo_row.pack(fill="x", padx=12, pady=(0, 6))
        tk.Label(combo_row, text="Analysis", bg="white", fg=MUTED).pack(side="left")
        self.result_combination = tk.StringVar()
        self.combination_picker = ttk.Combobox(
            combo_row, textvariable=self.result_combination, state="readonly", width=24)
        self.combination_picker.pack(side="left", padx=8)
        self.combination_picker.bind("<<ComboboxSelected>>", lambda _event: self._show_result_details())
        tk.Label(combo_row, text="Diagram", bg="white", fg=MUTED).pack(side="left")
        self.result_field = tk.StringVar(value="Bending moment")
        diagram_picker = ttk.Combobox(
            combo_row, textvariable=self.result_field, state="readonly", width=16,
            values=("Structure", "Loads", "Axial force", "Shear force", "Bending moment",
                    "Displacements", "Reactions"))
        diagram_picker.pack(side="left", padx=8)
        diagram_picker.bind("<<ComboboxSelected>>", lambda _event: self._show_result_details())
        tk.Label(combo_row, text="Precision", bg="white", fg=MUTED).pack(side="left")
        self.result_precision = tk.StringVar(value="3")
        precision_picker = ttk.Combobox(
            combo_row, textvariable=self.result_precision, state="readonly", width=3,
            values=tuple(str(value) for value in range(9)))
        precision_picker.pack(side="left", padx=5)
        precision_picker.bind("<<ComboboxSelected>>", lambda _event: self._refresh_results())
        self.result_filled = tk.BooleanVar(value=False)
        tk.Checkbutton(combo_row, text="Filled", variable=self.result_filled, bg="white",
                       command=self._show_result_details).pack(side="left", padx=5)
        filter_row = tk.Frame(details, bg="white")
        filter_row.pack(fill="x", padx=12, pady=(0, 6))
        tk.Label(filter_row, text="Search", bg="white", fg=MUTED).pack(side="left")
        self.result_filter = tk.StringVar()
        filter_entry = ttk.Entry(filter_row, textvariable=self.result_filter, width=14)
        filter_entry.pack(side="left", padx=5)
        filter_entry.bind("<KeyRelease>", lambda _event: self._apply_result_filters())
        self.result_filter_button = self._button(
            filter_row, "Filter columns", lambda: self._filter_result_column(
                self.result_tables[self._active_result_tab()]))
        self.result_filter_button.pack(side="left", padx=4)
        self.result_selection_button = self._button(
            filter_row, "Clear selection", self._clear_result_selection)
        self.result_selection_button.pack(side="left")
        self.result_canvas = GraphicalCanvas(details, grid=0, width=600, height=300)
        self.result_canvas.selection = self.graphical_canvas.selection
        self.result_canvas.widget.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        self.result_canvas.widget.bind("<ButtonRelease-1>", self._result_canvas_release)
        self.result_canvas.widget.bind("<ButtonPress-3>", self._result_canvas_right_press)
        self.result_canvas.widget.bind("<B3-Motion>", self._result_canvas_right_drag)
        self.result_canvas.widget.bind("<ButtonRelease-3>", self._result_canvas_right_release)
        self.result_notebook = ttk.Notebook(details)
        self.result_notebook.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.result_tables = {}
        self._result_table_rows = {}
        self._result_sort = {}
        self._result_sort_column = {}
        self._result_column_filters = {}
        self._result_selected_nodes = set()
        self._result_selected_elements = set()
        self._key_result_rows = []
        for name, columns in (
            ("Reactions", ("Node", "Fx", "Fy", "Mz", "Analysis")),
            ("Displacements", ("Node", "ux (mm)", "uy (mm)", "Rotation", "Analysis")),
            ("Member results", ("Element", "x (m)", "Axial", "Shear", "Moment", "Deflection (mm)", "Analysis")),
        ):
            frame = tk.Frame(self.result_notebook, bg="white")
            self.result_notebook.add(frame, text=name)
            self.result_tables[name] = self._table(frame, columns)
            self.result_tables[name].configure(selectmode="extended")
            self._result_table_rows[name] = []
            self._make_result_table_sortable(self.result_tables[name])
            self.result_tables[name].bind(
                "<<TreeviewSelect>>",
                lambda _event, table=self.result_tables[name], kind=name:
                    self._select_result_row(table, kind))
        self.key_table.bind("<<TreeviewSelect>>",
                            lambda _event: self._select_result_row(self.key_table, "Key results"))
        self.key_table.configure(selectmode="extended")
        self._make_result_table_sortable(self.key_table)
        self.result_notebook.bind("<<NotebookTabChanged>>", lambda _event: self._apply_result_filters())

    def _select_result_row(self, table, kind):
        if not table.selection() or self.focus_get() is not table:
            return
        index = 2 if kind == "Key results" else 0
        targets = {int(table.item(item, "values")[index]) for item in table.selection()}
        is_node = kind in ("Reactions", "Displacements") or (
            kind == "Key results" and self._active_result_tab() != "Member results")
        selection = self.graphical_canvas.selection
        selection.nodes = targets if is_node else set()
        selection.elements = set() if is_node else targets
        self._refresh_canvases()
        self._update_model_summary()

    def _active_result_tab(self):
        return self.result_notebook.tab(self.result_notebook.select(), "text")

    def _result_canvas_release(self, event):
        self.result_canvas._left_release(event)
        selection = self.graphical_canvas.selection
        self._result_selected_nodes = set(selection.nodes)
        self._result_selected_elements = set(selection.elements)
        self._refresh_canvases()
        self._update_model_summary()
        self._apply_result_filters()

    def _clear_result_selection(self):
        self.graphical_canvas.selection.clear()
        self._result_selected_nodes.clear()
        self._result_selected_elements.clear()
        self._refresh_canvases()
        self._update_model_summary()
        self._apply_result_filters()

    def _result_canvas_right_press(self, event):
        self._result_right_start = (event.x, event.y)
        self._result_right_dragged = False
        self.result_canvas._pan_press(event)

    def _result_canvas_right_drag(self, event):
        start = self._result_right_start
        if start and math.hypot(event.x - start[0], event.y - start[1]) > 4:
            self._result_right_dragged = True
        self.result_canvas._pan_drag(event)

    def _result_canvas_right_release(self, event):
        start = getattr(self, "_result_right_start", None)
        if start and not self._result_right_dragged and math.hypot(
                event.x - start[0], event.y - start[1]) <= 4:
            menu = tk.Menu(self, tearoff=False)
            menu.add_command(label="Save image...", command=self._save_result_image)
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
        self._result_right_start = None

    def _save_result_image(self):
        image_type = tk.StringVar(value="PNG image")
        path = filedialog.asksaveasfilename(
            parent=self, title="Save results image", typevariable=image_type,
            filetypes=[("PNG image", "*.png"), ("SVG image", "*.svg"),
                       ("Encapsulated PostScript image", "*.eps")])
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            selected = image_type.get().casefold()
            extension = ".svg" if "svg" in selected else ".eps" if "postscript" in selected or "eps" in selected else ".png"
            target = target.with_suffix(extension)
        image_format = target.suffix.lower()
        if image_format not in (".eps", ".svg", ".png"):
            messagebox.showerror("Save results image", "Choose a PNG, SVG, or EPS file.", parent=self)
            return
        try:
            if image_format == ".eps":
                self.result_canvas.widget.postscript(file=str(target), colormode="color")
            else:
                from .canvas_export import export_canvas
                export_canvas(self.result_canvas.widget, target, image_format[1:])
        except (OSError, ValueError, RuntimeError, ImportError, tk.TclError) as exc:
            messagebox.showerror("Save results image", str(exc), parent=self)

    def show_view(self, name):
        for view in self.views.values():
            view.pack_forget()
        self.views[name].pack(fill="both", expand=True)
        if name == "Results":
            self.update_idletasks()
            self.result_canvas.fit_project()
        elif name in ("Geometry", "Sections", "Loads"):
            for canvas in self.preview_canvases:
                self.after_idle(
                    lambda c=canvas: c.fit_project()
                    if c.project and c.widget.winfo_width() > 1 else None)
        for label, button in self.nav_buttons.items():
            button.configure(bg="#334155" if label == name else NAVY,
                             fg="white" if label == name else "#cbd5e1")

    def _activate_assignment(self, tool):
        support_presets = {"Support": "Pinned", "Pin support": "Pinned",
                           "Roller Y": "Roller Y", "Roller X": "Roller X"}
        if tool in support_presets:
            self._support_preset = support_presets[tool]
            self.set_mode("Support", selected_tool=tool)
            self._edit_item("supports", support_preset=self._support_preset)
        else:
            self.set_mode(tool)
            self._edit_item({"Nodal load": "nodal_loads",
                             "Member load": "member_loads"}[tool])

    def set_mode(self, mode, selected_tool=None):
        if mode in ("Pen", "Sketch"):
            mode = "Draw"
        self._mode = mode
        self._element_start = None
        for name in self.tool_buttons:
            self.tool_buttons[name].configure(
                bg="#dbeafe" if name == (selected_tool or mode) else "white",
                fg="#1d4ed8" if name == (selected_tool or mode) else INK)
        self.modify_title.set(f"{mode} selection" if mode in ("Move", "Copy", "Replicate")
                              else "Modify selection")
        if mode in ("Move", "Copy", "Replicate"):
            self.modify_panel.pack(fill="x", padx=16, pady=12, before=self.model_notebook)
        else:
            self.modify_panel.pack_forget()
        tab = {"Node": "Nodes", "Element": "Elements", "Draw": "Elements", "Support": "Supports",
               "Nodal load": "Nodal loads", "Member load": "Member loads"}.get(mode)
        if tab:
            self.model_notebook.select(list(self.model_tables).index(tab))
        self.status_text.set({
            "Select": "Select or drag nodes. Right-click for editing; Escape exits tools.",
            "Node": "Click the canvas to add a node.",
            "Element": "Select two nodes to add an element.",
            "Draw": "Click to place connected points or drag to sketch geometry. Escape exits.",
            "Support": "Click a node to assign a support.",
            "Nodal load": "Click a node to add a nodal load.",
            "Member load": "Click an element to add a member load.",
            "Move": "Select nodes, enter an offset, and apply.",
            "Copy": "Select nodes, enter an offset, and apply.",
            "Replicate": "Select nodes, enter an offset and copy count, and apply.",
        }[mode])

    def _change_canvas_case(self, _event=None):
        value = self.canvas_case.get()
        self.graphical_canvas.set_load_case(None if value == "All" else int(value.split(":", 1)[0]))
        for preview in self.preview_canvases:
            preview.set_load_case(self.graphical_canvas.load_case_id)

    def _canvas_press(self, event):
        self.graphical_canvas.widget.focus_set()
        self.graphical_canvas._left_press(event)
        self._drag_node_id = None
        if self._mode == "Select":
            self._drag_node_id = self.graphical_canvas.hit_node(event.x, event.y)
            if self._drag_node_id is not None:
                node = next(n for n in self.shell.project["nodes"]
                            if n["id"] == self._drag_node_id)
                self._drag_world_start = (node["x"], node["y"])
        if self._mode == "Draw":
            self._pen_points = [(event.x, event.y)]
            self._sketch_dragged = False

    def _canvas_double_click(self, event):
        if self._mode == "Select" and self.graphical_canvas.hit_node(event.x, event.y) is None:
            element_id = self.graphical_canvas.hit_element_label(event.x, event.y)
            if element_id is not None:
                self._edit_element_length(element_id)
                return "break"

    def _canvas_drag(self, event):
        if self._mode == "Draw":
            if self._pen_points:
                if math.hypot(event.x - self._pen_points[0][0],
                              event.y - self._pen_points[0][1]) > 4:
                    self._sketch_dragged = True
                previous = self._pen_points[-1]
                self.graphical_canvas.widget.create_line(*previous, event.x, event.y,
                                                         fill=BLUE, width=2, tag="sketch")
                self._pen_points.append((event.x, event.y))
        elif self._mode == "Select" and self._drag_node_id is not None:
            if self._drag_world_start is None:
                return
            self.graphical_canvas.widget.delete("drag_preview")
            x, y = self.graphical_canvas.screen_to_world(event.x, event.y, snap=False)
            sx, sy = self.graphical_canvas.world_to_screen(x, y)
            self.graphical_canvas.widget.create_oval(
                sx - 7, sy - 7, sx + 7, sy + 7, outline=BLUE,
                width=2, dash=(3, 2), tag="drag_preview")
        elif self._mode == "Select":
            self.graphical_canvas._left_drag(event)

    def _draw_sketch(self, points):
        canvas = self.graphical_canvas
        simplified = [points[0], points[-1]]
        world = [canvas.screen_to_world(x, y, snap=False) for x, y in simplified]
        attached = [False, False]
        for index, (sx, sy) in enumerate(simplified):
            node_id = canvas.hit_node(sx, sy)
            if node_id is not None:
                node = next(n for n in self.shell.project["nodes"] if n["id"] == node_id)
                world[index] = (node["x"], node["y"])
                attached[index] = True
            else:
                element_id = canvas.hit_element(sx, sy, tolerance=7)
                if element_id is not None:
                    element = next(e for e in self.shell.project["elements"]
                                   if e["id"] == element_id)
                    nodes = {node["id"]: node for node in self.shell.project["nodes"]}
                    a, b = nodes[element["node_i"]], nodes[element["node_j"]]
                    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                    x, y = world[index]
                    fraction = ((x - a["x"]) * dx + (y - a["y"]) * dy) / (dx * dx + dy * dy)
                    if 1e-8 < fraction < 1 - 1e-8:
                        world[index] = (a["x"] + fraction * dx, a["y"] + fraction * dy)
                        attached[index] = True
        initial_offset = None
        if not self.shell.project["nodes"]:
            initial_offset = world[0]
            dx, dy = initial_offset
            world = [(x - dx, y - dy) for x, y in world]
        if not all(attached):
            anchor, moving = (1, 0) if attached[1] else (0, 1)
            world[moving] = snap_direction(world[anchor], world[moving],
                                           horizontal_tolerance=5, vertical_tolerance=15)
        precision = 0.005 / LENGTH_TO_METRES[self.shell.project["units"]["length"]]
        for index, is_attached in enumerate(attached):
            if not is_attached:
                world[index] = snap_point(*world[index], precision)
        if initial_offset is not None:
            world = [(x + initial_offset[0], y + initial_offset[1]) for x, y in world]
        canvas_origin = canvas.screen_to_world(0, canvas.widget.winfo_height(), snap=False)
        self._draw_connected_line(world, rebase_from=canvas_origin)
        self._element_start = None
        self.refresh()

    def _draw_connected_line(self, points, rebase_from=None):
        canvas = self.graphical_canvas
        connect = False
        if any(canvas.stroke_crossings(points)):
            connect = messagebox.askyesno(
                "Crossing members", "Create nodes and connect at the crossed members?",
                parent=self)
        return canvas.draw_polyline(points, snap=False, connect_crossings=connect,
                                    ordered=True, rebase_from=rebase_from)

    def _pen_click(self, sx, sy):
        canvas = self.graphical_canvas
        x, y = canvas.screen_to_world(sx, sy)
        node_id = canvas.hit_node(sx, sy)
        if node_id is not None:
            node = next(n for n in self.shell.project["nodes"] if n["id"] == node_id)
            x, y = node["x"], node["y"]
        if self._element_start is None:
            if node_id is None:
                raw_x, raw_y = canvas.screen_to_world(sx, sy, snap=False)
                node_id = canvas.draw_node(raw_x, raw_y)["id"]
                self.refresh()
            self._element_start = node_id
            self.status_text.set("Click the next point; Escape ends the polyline.")
            return
        start = next(n for n in self.shell.project["nodes"] if n["id"] == self._element_start)
        if node_id is None and canvas.hit_element(sx, sy) is not None:
            x, y = canvas.screen_to_world(sx, sy, snap=False)
        elif node_id is None:
            x, y = snap_direction((start["x"], start["y"]), (x, y))
        ids = self._draw_connected_line([(start["x"], start["y"]), (x, y)])
        self._element_start = ids[-1]
        self.refresh()

    def _edit_element_length(self, element_id):
        project = self.shell.project
        element = next(row for row in project["elements"] if row["id"] == element_id)
        nodes = {node["id"]: node for node in project["nodes"]}
        start, end = nodes[element["node_i"]], nodes[element["node_j"]]
        old_length = math.hypot(end["x"] - start["x"], end["y"] - start["y"])
        requested = simpledialog.askstring(
            "Element dimension", f"Element {element_id} length ({project['units']['length']}):",
            initialvalue=f"{old_length:g}", parent=self)
        if requested is None:
            return
        try:
            length = evaluate_formula(requested)
            if length <= 0:
                raise ValueError("Length must be positive.")
            ratio = length / old_length
            self.shell.execute({"type": "move_nodes", "ids": [element["node_j"]],
                                "dx": (end["x"] - start["x"]) * (ratio - 1),
                                "dy": (end["y"] - start["y"]) * (ratio - 1)})
            self.refresh()
        except (CommandError, FormulaError, ValueError) as exc:
            messagebox.showerror("Dimension edit failed", str(exc), parent=self)

    def _right_press(self, event):
        self._right_start = (event.x, event.y)
        self.graphical_canvas._pan_press(event)

    def _right_release(self, event):
        if self._right_start is None or math.hypot(event.x - self._right_start[0],
                                                   event.y - self._right_start[1]) > 4:
            self._right_start = None
            return
        self._right_start = None
        canvas = self.graphical_canvas
        node_id = canvas.hit_node(event.x, event.y)
        element_id = canvas.hit_element(event.x, event.y)
        already_selected = (node_id in canvas.selection.nodes if node_id is not None else
                            element_id in canvas.selection.elements)
        if not already_selected and not canvas.select_at(event.x, event.y):
            return
        if node_id is not None:
            self.model_notebook.select(list(self.model_tables).index("Nodes"))
            self._update_model_summary()
            self._edit_node_coordinates(node_id)
            return
        self._update_model_summary()
        menu = tk.Menu(self, tearoff=False)
        element_id = canvas.hit_element(event.x, event.y)
        if element_id is not None:
            menu.add_command(label="Edit slope", command=lambda: self._edit_element_slope(element_id))
            menu.add_command(label="Edit releases", command=lambda: self._edit_element_releases(element_id))
            menu.add_separator()
        for mode in ("Move", "Copy", "Replicate"):
            menu.add_command(label=mode, command=lambda name=mode: self._modify_element_selection(name))
        menu.add_command(label="Delete", command=self._delete_graphical_selection)
        menu.tk_popup(event.x_root, event.y_root)

    def _modify_element_selection(self, mode):
        selection = self.graphical_canvas.selection
        for element in self.shell.project["elements"]:
            if element["id"] in selection.elements:
                selection.nodes.update((element["node_i"], element["node_j"]))
        self._update_model_summary()
        self.set_mode(mode)

    def _edit_node_coordinates(self, node_id):
        project = self.shell.project
        node = next(n for n in project["nodes"] if n["id"] == node_id)
        support = next((s for s in project["supports"] if s["node_id"] == node_id), None)
        dialog = tk.Toplevel(self)
        dialog.title(f"Node {node_id}")
        dialog.transient(self)
        default = support or {"x": "fixed", "y": "fixed", "rotation": "free",
                              "rotation_stiffness": None}
        variables = {
            "x": tk.StringVar(value=str(node["x"])),
            "y": tk.StringVar(value=str(node["y"])),
            "support": tk.StringVar(value="Yes" if support else "No"),
            "support_x": tk.StringVar(value=default["x"]),
            "support_y": tk.StringVar(value=default["y"]),
            "rotation": tk.StringVar(value=default["rotation"]),
            "rotation_stiffness": tk.StringVar(value=str(default["rotation_stiffness"] or "")),
        }
        for index, (field, label, options) in enumerate((
            ("x", f"X ({project['units']['length']})", None),
            ("y", f"Y ({project['units']['length']})", None),
            ("support", "Support", ("No", "Yes")),
            ("support_x", "X restraint", ("free", "fixed")),
            ("support_y", "Y restraint", ("free", "fixed")),
            ("rotation", "Rotation", ("free", "fixed", "spring")),
            ("rotation_stiffness", "Rotation stiffness", None),
        )):
            tk.Label(dialog, text=label).grid(row=index, column=0, sticky="w", padx=8, pady=4)
            widget = (ttk.Combobox(dialog, textvariable=variables[field], values=options, state="readonly")
                      if options else ttk.Entry(dialog, textvariable=variables[field]))
            widget.grid(row=index, column=1, sticky="ew", padx=8, pady=4)

        def save():
            try:
                updated = {"id": node_id, "x": evaluate_formula(variables["x"].get()),
                           "y": evaluate_formula(variables["y"].get())}
                commands = [{"type": "replace", "collection": "nodes", "id": node_id, "item": updated}]
                if variables["support"].get() == "Yes":
                    stiffness = variables["rotation_stiffness"].get().strip()
                    definition = {"id": support["id"] if support else max(
                        (s["id"] for s in project["supports"]), default=0) + 1,
                        "node_id": node_id, "x": variables["support_x"].get(),
                        "y": variables["support_y"].get(), "rotation": variables["rotation"].get(),
                        "rotation_stiffness": evaluate_formula(stiffness) if stiffness else None}
                    commands.append({"type": "replace" if support else "add",
                                     "collection": "supports", "item": definition,
                                     **({"id": support["id"]} if support else {})})
                elif support:
                    commands.append({"type": "delete", "collection": "supports", "id": support["id"]})
                self.shell.execute({"type": "batch", "commands": commands})
                dialog.destroy()
                self.refresh()
                if variables["support"].get() == "Yes" or support:
                    self.set_mode("Select")
            except (CommandError, FormulaError) as exc:
                messagebox.showerror("Node edit failed", str(exc), parent=dialog)
        self._button(dialog, "Save", save, primary=True).grid(row=7, column=1, sticky="e", padx=8, pady=8)
        actions = tk.Frame(dialog)
        actions.grid(row=8, column=0, columnspan=2)
        for mode in ("Move", "Copy", "Replicate"):
            self._button(actions, mode, lambda name=mode: (dialog.destroy(), self.set_mode(name))).pack(side="left")
        self._button(actions, "Delete", lambda: (dialog.destroy(), self._delete_graphical_selection())).pack(side="left")
        self._center_dialog(dialog)
        dialog.grab_set()
        dialog.wait_window()

    def _edit_element_slope(self, element_id):
        project = self.shell.project
        element = next(e for e in project["elements"] if e["id"] == element_id)
        nodes = {n["id"]: n for n in project["nodes"]}
        a, b = nodes[element["node_i"]], nodes[element["node_j"]]
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        angle = math.degrees(math.atan2(dy, dx))
        dialog = tk.Toplevel(self)
        dialog.title(f"Edit slope - element {element_id}")
        slope = tk.StringVar(value=f"{angle:g}")
        fixed_node = tk.StringVar(value="I")
        constraint = tk.StringVar(value="Member length")
        for row, label in enumerate(("Angle in degrees or 1 in X", "Keep node", "Keep unchanged")):
            tk.Label(dialog, text=label).grid(row=row, column=0, sticky="w", padx=8, pady=4)
        ttk.Entry(dialog, textvariable=slope).grid(row=0, column=1, padx=8, pady=4)
        ttk.Combobox(dialog, textvariable=fixed_node, values=("I", "J"), state="readonly").grid(
            row=1, column=1, padx=8, pady=4)
        ttk.Combobox(dialog, textvariable=constraint,
                     values=("Member length", "Moving node X", "Moving node Y"),
                     state="readonly").grid(row=2, column=1, padx=8, pady=4)
        tk.Label(dialog, text="Examples: 45, 45 deg, 45\N{DEGREE SIGN}, or 1 in 2\n"
                              "Degrees are measured from +X, from node I to J.",
                 justify="left").grid(row=3, column=0, columnspan=2, sticky="w", padx=8, pady=4)

        def save():
            try:
                text = slope.get().strip().lower()
                compact = "".join(text.split())
                if compact.startswith("1in"):
                    denominator = evaluate_formula(compact[3:])
                    if denominator == 0:
                        raise ValueError("The slope denominator cannot be zero.")
                    radians = math.atan(1 / denominator)
                    if dx < 0:
                        radians += math.pi
                else:
                    for suffix in ("degrees", "degree", "deg", "\N{DEGREE SIGN}"):
                        if text.endswith(suffix):
                            text = text[:-len(suffix)].strip()
                            break
                    radians = math.radians(evaluate_formula(text))
                ux, uy = math.cos(radians), math.sin(radians)
                selected_constraint = constraint.get()
                if selected_constraint == "Member length":
                    length = math.hypot(dx, dy)
                    if length == 0:
                        raise ValueError("A zero-length member cannot be rotated.")
                else:
                    component, original = ((ux, dx) if selected_constraint == "Moving node X"
                                           else (uy, dy))
                    if abs(component) < 1e-12:
                        raise ValueError("This slope cannot be determined with the chosen coordinate fixed.")
                    length = original / component
                    if length <= 0 or not math.isfinite(length):
                        raise ValueError("This slope and fixed coordinate would reverse or collapse the member.")
                target_dx, target_dy = length * ux, length * uy
                if selected_constraint == "Moving node X":
                    target_dx = dx
                elif selected_constraint == "Moving node Y":
                    target_dy = dy
                moving_id = element["node_j"] if fixed_node.get() == "I" else element["node_i"]
                sign = 1 if fixed_node.get() == "I" else -1
                if any(e["id"] != element_id and moving_id in (e["node_i"], e["node_j"])
                       for e in project["elements"]):
                    if not messagebox.askyesno(
                            "Edit slope",
                            f"Moving node {moving_id} also moves connected members. Continue?",
                            parent=dialog):
                        return
                self.shell.execute({"type": "move_nodes", "ids": [moving_id],
                                    "dx": sign * (target_dx - dx),
                                    "dy": sign * (target_dy - dy)})
                dialog.destroy()
                self.refresh()
            except (CommandError, FormulaError, ValueError) as exc:
                messagebox.showerror("Slope edit failed", str(exc), parent=dialog)

        self._button(dialog, "Save", save, primary=True).grid(row=4, column=1, padx=8, pady=8)
        self._button(dialog, "Cancel", dialog.destroy).grid(row=4, column=0, padx=8, pady=8)
        self._center_dialog(dialog)
        dialog.grab_set()
        dialog.wait_window()

    def _edit_element_releases(self, element_id):
        self._edit_item("elements", element_id)

    def _merge_nodes(self, target_id, source_id):
        project = self.shell.project
        target = next((s for s in project["supports"] if s["node_id"] == target_id), None)
        source = next((s for s in project["supports"] if s["node_id"] == source_id), None)
        commands = []
        if target and source and any(target[key] != source[key]
                                     for key in ("x", "y", "rotation", "rotation_stiffness")):
            use_target = messagebox.askyesno(
                "Support definitions differ",
                f"Keep the support definition at node {target_id}? Choose No to keep node {source_id}'s support.",
                parent=self)
            kept = target if use_target else source
            commands.append({"type": "replace", "collection": "supports",
                             "id": target["id"], "item": {**kept, "id": target["id"],
                                                           "node_id": target_id}})
            commands.append({"type": "delete", "collection": "supports", "id": source["id"]})
        commands.append({"type": "merge_nodes", "target_id": target_id, "source_id": source_id})
        commands.append({"type": "renumber_elements"})
        self.shell.execute({"type": "batch", "commands": commands})
        self.graphical_canvas.selection.clear()

    def _canvas_release(self, event):
        canvas = self.graphical_canvas
        if self._mode == "Select":
            canvas.widget.delete("drag_preview")
            if self._drag_node_id is not None and self._drag_world_start is not None:
                screen_start = canvas._box_start
                moved = (screen_start is not None and
                         math.hypot(event.x - screen_start[0],
                                    event.y - screen_start[1]) > 4)
                target = canvas.hit_node(event.x, event.y)
                if target is not None and target != self._drag_node_id:
                    if messagebox.askyesno(
                        "Merge nodes",
                        f"Merge node {self._drag_node_id} into node {target}?",
                        parent=self,
                    ):
                        try:
                            self._merge_nodes(target, self._drag_node_id)
                            self.refresh()
                        except CommandError as exc:
                            messagebox.showerror("Merge failed", str(exc), parent=self)
                elif moved:
                    x, y = canvas.screen_to_world(event.x, event.y, snap=False)
                    try:
                        self.shell.execute({"type": "move_nodes", "ids": [self._drag_node_id],
                                            "dx": x - self._drag_world_start[0],
                                            "dy": y - self._drag_world_start[1]})
                        self.refresh()
                    except CommandError as exc:
                        messagebox.showerror("Move failed", str(exc), parent=self)
                else:
                    canvas._left_release(event)
                    if canvas.selection.nodes:
                        self.model_notebook.select(list(self.model_tables).index("Nodes"))
                    self._update_model_summary()
                self._drag_node_id = None
                self._drag_world_start = None
                canvas._box_start = None
                return
            canvas._left_release(event)
            if canvas.selection.nodes:
                self.model_notebook.select(list(self.model_tables).index("Nodes"))
            elif canvas.selection.elements:
                self.model_notebook.select(list(self.model_tables).index("Elements"))
            self._update_model_summary()
            return
        if self._mode not in ("Node", "Element", "Draw", "Support", "Nodal load", "Member load"):
            canvas._left_release(event)
            self._update_model_summary()
            return
        start = canvas._box_start
        canvas._box_start = None
        canvas.widget.delete("box")
        if start is None:
            return
        try:
            if self._mode == "Draw" and self._sketch_dragged:
                self._pen_points.append((event.x, event.y))
                self._draw_sketch(self._pen_points)
                self._pen_points = []
                return
            if abs(event.x - start[0]) + abs(event.y - start[1]) > 4:
                return
            if self._mode == "Node":
                x, y = canvas.screen_to_world(event.x, event.y, snap=False)
                canvas.draw_node(x, y)
                self.refresh()
            elif self._mode == "Draw":
                self._pen_click(event.x, event.y)
            elif self._mode == "Support":
                node_id = canvas.hit_node(event.x, event.y)
                if node_id is None and not canvas.selection.nodes:
                    raise ValueError("Select one or more nodes first.")
                if node_id is not None and node_id not in canvas.selection.nodes:
                    canvas.selection.select_node(node_id, add=bool(event.state & 0x0005))
                node_ids = sorted(canvas.selection.nodes or {node_id})
                self._edit_item("supports", initial={"node_ids": node_ids},
                                support_preset=self._support_preset)
            elif self._mode in ("Nodal load", "Member load"):
                node_id = canvas.hit_node(event.x, event.y)
                element_id = canvas.hit_element(event.x, event.y)
                collection = {"Support": "supports", "Nodal load": "nodal_loads",
                              "Member load": "member_loads"}[self._mode]
                target = element_id if collection == "member_loads" else node_id
                if target is None:
                    raise ValueError("Click an existing " + ("element." if collection == "member_loads" else "node."))
                selected = canvas.selection.elements if collection == "member_loads" else canvas.selection.nodes
                if target not in selected:
                    canvas.selection.clear()
                    selected.add(target)
                self._edit_item(collection, initial={
                    "element_id" if collection == "member_loads" else "node_id": target})
            else:
                node_id = canvas.hit_node(event.x, event.y)
                if node_id is None:
                    self.status_text.set("Click a node to define the element.")
                    return
                if self._element_start is None:
                    self._element_start = node_id
                    self.status_text.set(f"Node {node_id} selected. Click the end node.")
                else:
                    section_id = next((s["id"] for s in self.shell.project["sections"]), None)
                    canvas.draw_element(self._element_start, node_id, section_id)
                    self._element_start = None
                    self.refresh()
        except (CommandError, ValueError) as exc:
            canvas.refresh()
            messagebox.showerror("Model edit failed", str(exc), parent=self)

    def _canvas_motion(self, event):
        if self._mode == "Select":
            x, y = self.graphical_canvas.screen_to_world(event.x, event.y)
            self.status_text.set(
                f"Snap {self.graphical_canvas.grid:g} {self.shell.project['units']['length']}  |  "
                f"Cursor x {x:.2f}, y {y:.2f}  |  Right-drag to pan")

    def apply_modify(self):
        if self._mode not in ("Move", "Copy", "Replicate"):
            messagebox.showinfo("Modify selection", "Choose Move, Copy, or Replicate first.", parent=self)
            return
        try:
            dx, dy = evaluate_formula(self.dx.get()), evaluate_formula(self.dy.get())
            if self._mode == "Move":
                self.graphical_canvas.move_selected(dx, dy)
            else:
                copies = 1 if self._mode == "Copy" else evaluate_formula(self.copies.get())
                if type(copies) is not int or copies < 1:
                    raise ValueError("Number of copies must be a positive integer.")
                self.graphical_canvas.replicate_selected(
                    dx, dy, copies, include_elements=self.include_elements.get(),
                    copy_supports=self.copy_supports_loads.get(),
                    copy_loads=self.copy_supports_loads.get())
            self.refresh()
        except (CommandError, FormulaError, ValueError) as exc:
            messagebox.showerror("Modify failed", str(exc), parent=self)

    def fit_model(self):
        self.graphical_canvas.fit_project()

    def _add_selected_section(self):
        selected = self.section_table.selection()
        if not selected:
            messagebox.showinfo("Section database", "Select a section first.", parent=self)
            return
        self.add_library_section(self._section_rows[self.section_table.index(selected[0])])

    def add_library_section(self, section):
        project = self.shell.project
        commands = []
        steel = next((material for material in project["materials"]
                      if material["name"].strip().casefold() == "steel"), None)
        if steel:
            material_id = steel["id"]
        else:
            material_id = max((material["id"] for material in project["materials"]),
                              default=0) + 1
            material = convert_project_units({
                "units": {"length": "m", "force": "kN"}, "nodes": [],
                "elements": [], "supports": [],
                "materials": [{"id": material_id, "name": "Steel",
                               "elastic_modulus": 205_000_000.0}],
                "sections": [], "load_cases": [], "member_loads": [],
                "nodal_loads": [],
            }, project["units"]["length"], project["units"]["force"])["materials"][0]
            commands.append({"type": "add", "collection": "materials", "item": {
                **material}})
        item = dict(section)
        item["material_id"] = material_id
        item["id"] = max((row["id"] for row in project["sections"]), default=0) + 1
        item = convert_project_units({
            "units": {"length": "m", "force": "kN"}, "nodes": [],
            "elements": [], "supports": [], "materials": [],
            "sections": [item], "load_cases": [], "member_loads": [],
            "nodal_loads": [],
        }, project["units"]["length"], project["units"]["force"])["sections"][0]
        commands.append({"type": "add", "collection": "sections", "item": item})
        try:
            self.shell.execute({"type": "batch", "commands": commands})
            self.refresh()
            self.status_text.set(f"Added section {item['name']}.")
        except CommandError as exc:
            messagebox.showerror("Add section failed", str(exc), parent=self)

    def new_project(self):
        self.shell = BuilderWorkflow().shell
        self._inline_drafts = {"load_cases": {}, "combinations": {}}
        self._combination_cell_drafts = {}
        self._project_path = None
        self._last_results = None
        self.graphical_canvas.selection.clear()
        self.refresh()
        self.set_mode("Select")
        self.show_view("Model")

    def open_project(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("Project JSON", "*.json")])
        if path:
            try:
                opened = ProjectShell.open(path)
                opened.execute({"type": "batch", "commands": [
                    {"type": "renumber_elements"}, {"type": "renumber_nodes"}]})
                self.shell = ProjectShell(opened.project)
                self._inline_drafts = {"load_cases": {}, "combinations": {}}
                self._project_path = Path(path)
                self._last_results = None
                self.graphical_canvas.selection.clear()
                self.refresh()
                self.set_mode("Select")
                self.show_view("Model")
                self.after_idle(self.fit_model)
            except (ProjectFileError, ValueError) as exc:
                messagebox.showerror("Open failed", str(exc), parent=self)

    def save_project(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".py",
            filetypes=[("Python analysis script", "*.py"), ("Project JSON", "*.json")],
            initialfile=self._project_path.with_suffix(".py").name
            if self._project_path else "project.py")
        if path:
            try:
                selected_path = Path(path)
                json_path = selected_path.with_suffix(".json")
                python_path = selected_path.with_suffix(".py")
                self.shell.save(json_path)
                python_path.write_text(
                    generate_python_script(self.shell.project), encoding="utf-8")
                self._project_path = json_path
                self.status_text.set(f"Saved {python_path.name} and {json_path.name}")
            except (ProjectFileError, OSError, TypeError) as exc:
                messagebox.showerror("Save failed", str(exc), parent=self)

    def undo(self):
        try:
            self.shell.undo()
            self.graphical_canvas.selection.clear()
            self.refresh()
        except CommandError as exc:
            messagebox.showerror("Undo", str(exc), parent=self)

    def redo(self):
        try:
            self.shell.redo()
            self.graphical_canvas.selection.clear()
            self.refresh()
        except CommandError as exc:
            messagebox.showerror("Redo", str(exc), parent=self)

    def solve(self):
        self.status_text.set("Solving model...")
        self.update_idletasks()
        try:
            self._last_results = BuilderWorkflow(self.shell.project).solve()
            self._refresh_results()
            self.show_view("Results")
            self.status_text.set("Solved")
        except IntegrationError as exc:
            self.status_text.set("Solve failed")
            messagebox.showerror("Solve failed", str(exc), parent=self)

    def _require_results(self):
        if self._last_results is None:
            messagebox.showinfo("Results", "Solve the model before exporting results.", parent=self)
            return None
        return ResultsProcessor(self.shell.project, self._last_results)

    def export_csv(self):
        processor = self._require_results()
        if processor:
            path = filedialog.askdirectory(parent=self)
            if path:
                try:
                    processor.export_tables_csv(path)
                    self.status_text.set("CSV tables exported.")
                except OSError as exc:
                    messagebox.showerror("Export failed", str(exc), parent=self)

    def export_report(self):
        processor = self._require_results()
        if processor:
            path = filedialog.asksaveasfilename(
                parent=self, title="Export analysis report",
                defaultextension=".pdf", filetypes=[("PDF report", "*.pdf")])
            if path:
                try:
                    images = self._capture_report_images()
                    processor.export_report(path, report_images=images)
                    self.status_text.set("Report exported.")
                except (OSError, ValueError, RuntimeError, ImportError, tk.TclError) as exc:
                    messagebox.showerror("Export failed", str(exc), parent=self)

    def _capture_report_images(self):
        from .canvas_export import export_canvas

        def capture(canvas):
            self.update_idletasks()
            image = io.BytesIO()
            export_canvas(canvas.widget, image, "png")
            return image.getvalue()

        project = self.shell.project
        current_view = next(
            (name for name, view in self.views.items() if view.winfo_manager() == "pack"),
            "Results")
        geometry_state = {
            "viewport": (self.graphical_canvas.viewport.scale,
                         self.graphical_canvas.viewport.offset_x,
                         self.graphical_canvas.viewport.offset_y),
            "selection_nodes": set(self.graphical_canvas.selection.nodes),
            "selection_elements": set(self.graphical_canvas.selection.elements),
            "load_case_id": self.graphical_canvas.load_case_id,
        }
        result_state = {
            "viewport": (self.result_canvas.viewport.scale,
                         self.result_canvas.viewport.offset_x,
                         self.result_canvas.viewport.offset_y),
            "result": self.result_canvas.result,
            "field": self.result_canvas.result_field,
            "analysis": self.result_canvas.result_analysis,
            "loads": self.result_canvas.result_loads,
            "filled": self.result_canvas.result_filled,
        }
        images = {}
        try:
            self.show_view("Model")
            geometry_project = dict(project, member_loads=[], nodal_loads=[])
            self.graphical_canvas.set_project(geometry_project)
            self.graphical_canvas.selection.clear()
            self.graphical_canvas.set_load_case(None)
            self.graphical_canvas.fit_project()
            images["geometry"] = capture(self.graphical_canvas)

            self.show_view("Results")
            self.result_canvas.fit_project()
            case_names = {row["id"]: row["name"] for row in project["load_cases"]}
            for case in self._last_results.get("load_cases", []):
                case_id = case["case_id"]
                loads = combined_loads(project, [{"case_id": case_id, "factor": 1.0}])
                self.result_canvas.set_result(
                    case, "Loads", analysis=f"Load case {case_id}: "
                    f"{case_names.get(case_id, '')}", loads=loads)
                images[f"case:{case_id}"] = capture(self.result_canvas)
            for combination in self._last_results.get("combinations", []):
                combination_id = combination["combination_id"]
                definition = next(
                    row for row in project["combinations"] if row["id"] == combination_id)
                loads = combined_loads(project, definition["factors"])
                self.result_canvas.set_result(
                    combination, "Loads", analysis=f"Combination {combination_id}: "
                    f"{definition['name']}", loads=loads)
                images[f"combination:{combination_id}"] = capture(self.result_canvas)
            return images
        finally:
            self.graphical_canvas.set_project(project)
            self.graphical_canvas.set_load_case(geometry_state["load_case_id"])
            self.graphical_canvas.selection.nodes = geometry_state["selection_nodes"]
            self.graphical_canvas.selection.elements = geometry_state["selection_elements"]
            self.graphical_canvas.viewport.scale, self.graphical_canvas.viewport.offset_x, \
                self.graphical_canvas.viewport.offset_y = geometry_state["viewport"]
            self.graphical_canvas.refresh()
            self.result_canvas.set_result(
                result_state["result"], result_state["field"],
                analysis=result_state["analysis"], loads=result_state["loads"],
                filled=result_state["filled"])
            (self.result_canvas.viewport.scale, self.result_canvas.viewport.offset_x,
             self.result_canvas.viewport.offset_y) = result_state["viewport"]
            self.result_canvas.refresh()
            self.show_view(current_view)
            (self.graphical_canvas.viewport.scale, self.graphical_canvas.viewport.offset_x,
             self.graphical_canvas.viewport.offset_y) = geometry_state["viewport"]
            (self.result_canvas.viewport.scale, self.result_canvas.viewport.offset_x,
             self.result_canvas.viewport.offset_y) = result_state["viewport"]
            self._refresh_canvases()

    @staticmethod
    def _fill(table, rows):
        table.delete(*table.get_children())
        font = tkfont.nametofont("TkDefaultFont")
        columns = table["columns"]
        widths = [max(45, *(font.measure(part) + 18 for part in column.split()))
                  for column in columns]
        lines = 1
        for row in rows:
            row = tuple(textwrap.fill(value, width=30, break_long_words=False,
                                      break_on_hyphens=False)
                        if isinstance(value, str) else value for value in row)
            table.insert("", "end", values=row)
            for index, value in enumerate(row):
                parts = str(value).split("\n")
                lines = max(lines, len(parts))
                widths[index] = max(widths[index], max(font.measure(part) for part in parts) + 18)
        for column, width in zip(columns, widths):
            table.column(column, width=width, minwidth=45, stretch=False)
        ttk.Style(table).configure(table["style"], rowheight=max(27, lines * font.metrics("linespace") + 8))
        if hasattr(table, "_refresh_gridlines"):
            table._refresh_gridlines()

    @staticmethod
    def _combination_cells(values):
        cells = ["" if value is None else str(value) for value in values[3:13]]
        return cells + [""] * (10 - len(cells))

    @staticmethod
    def _parse_combination_cells(cells):
        factors = []
        incomplete = False
        for index in range(0, 10, 2):
            case_text = cells[index].strip()
            factor_text = cells[index + 1].strip()
            if not case_text and not factor_text:
                continue
            case_id = evaluate_formula(case_text) if case_text else None
            factor = evaluate_formula(factor_text) if factor_text else None
            if case_id is not None and (type(case_id) is not int or case_id < 1):
                raise ValueError("Load case IDs must be positive integers.")
            if case_id is None or factor is None:
                incomplete = True
                continue
            factors.append({"case_id": case_id, "factor": factor})
        return factors, incomplete

    @staticmethod
    def _combination_cell_column(index):
        return f"Case {index // 2 + 1}" if index % 2 == 0 else f"Factor {index // 2 + 1}"

    def _combination_values(self, combination, include_id=True):
        values = ([combination["id"], combination["name"], combination["run"]]
                  if include_id else ["", combination["name"], combination["run"]])
        cells = combination.get("factor_cells")
        if cells is None:
            cells = []
            for factor in combination["factors"]:
                cells.extend((factor["case_id"], factor["factor"]))
            cells.extend([""] * (10 - len(cells)))
        return values + cells

    def _next_load_id(self, collection):
        project = self.shell.project
        other = "combinations" if collection == "load_cases" else "load_cases"
        used = ({row["id"] for row in project[collection]}
                | {row["id"] for row in project[other]})
        candidate = (max(0, max(used, default=0)) + 1 if collection == "load_cases"
                     else max(100, max((row["id"] for row in project[collection]), default=100)) + 1)
        while candidate in used:
            candidate += 1
        return candidate

    def _make_result_table_sortable(self, table):
        for column in table["columns"]:
            table.heading(
                column, text=f"{table.heading(column, 'text')}  v",
                command=lambda t=table, c=column: self._filter_result_column(t, c))

    def _sort_result_table(self, table, column):
        table_key = str(table)
        key = (table_key, column)
        reverse = (not self._result_sort.get(key, False)
                   if self._result_sort_column.get(table_key) == column else False)
        self._result_sort[key] = reverse
        self._result_sort_column[table_key] = column
        rows = [(table.set(item, column), item) for item in table.get_children("")]
        try:
            rows.sort(key=lambda pair: float(pair[0]), reverse=reverse)
        except ValueError:
            rows.sort(key=lambda pair: pair[0].casefold(), reverse=reverse)
        for index, (_value, item) in enumerate(rows):
            table.move(item, "", index)

    def _sort_result_table_current(self, table, column):
        table_key = str(table)
        reverse = self._result_sort.get((table_key, column), False)
        rows = [(table.set(item, column), item) for item in table.get_children("")]
        try:
            rows.sort(key=lambda pair: float(pair[0]), reverse=reverse)
        except ValueError:
            rows.sort(key=lambda pair: pair[0].casefold(), reverse=reverse)
        for index, (_value, item) in enumerate(rows):
            table.move(item, "", index)

    def _format_result_row(self, row):
        precision = int(self.result_precision.get())
        return tuple(f"{value:.{precision}f}" if isinstance(value, float) else value
                     for value in row)

    def _filter_result_column(self, table, initial_column=None):
        dialog = tk.Toplevel(self)
        dialog.title("Sort and filter result column")
        dialog.transient(self)
        tk.Label(dialog, text="Column").pack(anchor="w", padx=10, pady=(10, 0))
        column = tk.StringVar(value=initial_column or table["columns"][0])
        picker = ttk.Combobox(dialog, textvariable=column, state="readonly",
                              values=table["columns"])
        picker.pack(fill="x", padx=10)
        sort_controls = tk.Frame(dialog)
        sort_controls.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(dialog, text="Search values").pack(anchor="w", padx=10, pady=(8, 0))
        search = tk.StringVar()
        search_entry = ttk.Entry(dialog, textvariable=search)
        search_entry.pack(fill="x", padx=10)
        tk.Label(dialog, text="Click a checkbox to select or deselect").pack(
            anchor="w", padx=10, pady=(8, 0))
        frame = tk.Frame(dialog)
        frame.pack(fill="both", expand=True, padx=10)
        values = tk.Listbox(frame, selectmode="browse", exportselection=False, height=12)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=values.yview)
        values.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        values.pack(side="left", fill="both", expand=True)
        choices = []
        all_choices = []
        selected_values = set()

        def show_choices():
            scroll_position = values.yview()[0]
            values.delete(0, "end")
            query = search.get().strip().casefold()
            choices[:] = [(label, raw) for label, raw in all_choices if query in label.casefold()]
            for label, raw_values in choices:
                marker = "[x]" if raw_values <= selected_values else "[ ]"
                values.insert("end", f"{marker} {label}")
            values.yview_moveto(scroll_position)

        def toggle_position(position):
            if 0 <= position < len(choices):
                label, raw_values = choices[position]
                if raw_values <= selected_values:
                    selected_values.difference_update(raw_values)
                else:
                    selected_values.update(raw_values)
                scroll_position = values.yview()[0]
                values.delete(position)
                marker = "[x]" if raw_values <= selected_values else "[ ]"
                values.insert(position, f"{marker} {label}")
                values.yview_moveto(scroll_position)
                values.activate(position)
                values.selection_set(position)

        def toggle(event):
            position = values.nearest(event.y)
            box = values.bbox(position)
            if box and box[1] <= event.y < box[1] + box[3]:
                values.focus_set()
                toggle_position(position)
            return "break"

        def toggle_active(_event):
            toggle_position(values.index("active"))
            return "break"

        def select_visible(selected):
            visible = set().union(*(raw for _label, raw in choices))
            if selected:
                selected_values.update(visible)
            else:
                selected_values.difference_update(visible)
            show_choices()

        def populate(_event=None):
            rows = (self._key_result_rows if table is self.key_table else
                    self._result_table_rows[next(name for name, item in self.result_tables.items()
                                                 if item is table)])
            index = list(table["columns"]).index(column.get())
            grouped = {}
            for row in rows:
                label = str(self._format_result_row(row)[index])
                grouped.setdefault(label, set()).add(str(row[index]))
            def sort_key(pair):
                try:
                    return 0, float(pair[0])
                except ValueError:
                    return 1, pair[0].casefold()
            all_choices[:] = sorted(grouped.items(), key=sort_key)
            selected = self._result_column_filters.get((str(table), column.get()))
            selected_values.clear()
            selected_values.update(
                set().union(*(raw for _label, raw in all_choices)) if selected is None else selected)
            search.set("")
            show_choices()

        def apply(reverse=None):
            key = (str(table), column.get())
            all_values = set().union(*(raw for _label, raw in all_choices))
            if selected_values >= all_values:
                self._result_column_filters.pop(key, None)
            else:
                self._result_column_filters[key] = set(selected_values)
            if reverse is not None:
                self._result_sort[key] = reverse
                self._result_sort_column[str(table)] = column.get()
            dialog.destroy()
            self._apply_result_filters()

        picker.bind("<<ComboboxSelected>>", populate)
        search.trace_add("write", lambda *_args: show_choices())
        values.bind("<Button-1>", toggle)
        values.bind("<space>", toggle_active)
        self._button(sort_controls, "Sort ascending", lambda: apply(False)).pack(side="left")
        self._button(sort_controls, "Sort descending", lambda: apply(True)).pack(side="left")
        controls = tk.Frame(dialog)
        controls.pack(fill="x", padx=10, pady=10)
        self._button(controls, "Select all", lambda: select_visible(True)).pack(side="left")
        self._button(controls, "Clear", lambda: select_visible(False)).pack(side="left")
        self._button(controls, "Apply", apply, primary=True).pack(side="right")
        populate()
        self._center_dialog(dialog)

    def _result_row_matches(self, table, row):
        for column, value in zip(table["columns"], row):
            allowed = self._result_column_filters.get((str(table), column))
            if allowed is not None and str(value) not in allowed:
                return False
        return True

    def _apply_result_filters(self):
        if not hasattr(self, "_result_table_rows"):
            return
        query = self.result_filter.get().strip().casefold()
        visible = {}
        for name, table in self.result_tables.items():
            selected = (self._result_selected_elements if name == "Member results"
                        else self._result_selected_nodes)
            selection_active = self._result_selected_nodes or self._result_selected_elements
            rows = [row for row in self._result_table_rows[name]
                    if (not selection_active or row[0] in selected)
                    and self._result_row_matches(table, row)
                    and (not query or any(query in str(value).casefold()
                                          for value in self._format_result_row(row)))]
            visible[name] = rows
            self._fill(table, (self._format_result_row(row) for row in rows))
            sort_column = self._result_sort_column.get(str(table))
            if sort_column:
                self._sort_result_table_current(table, sort_column)
        name = self._active_result_tab()
        rows = visible[name]
        active_table = str(self.result_tables[name])
        self.result_filter_button.configure(text=(
            "Filter columns (active)" if any(key[0] == active_table
                                             for key in self._result_column_filters)
            else "Filter columns"))
        self.key_filter_button.configure(text=(
            "Filter key results (active)" if any(key[0] == str(self.key_table)
                                                 for key in self._result_column_filters)
            else "Filter key results"))
        count = len(self._result_selected_nodes) + len(self._result_selected_elements)
        self.result_selection_button.configure(
            text=f"Clear selection ({count})" if count else "Clear selection")
        fields = {
            "Reactions": (("Fx", 1), ("Fy", 2), ("Mz", 3)),
            "Displacements": (("ux (mm)", 1), ("uy (mm)", 2), ("Rotation", 3)),
            "Member results": (("Axial", 2), ("Shear", 3), ("Moment", 4),
                               ("Deflection (mm)", 5)),
        }
        self._key_result_rows = []
        if rows:
            for label, index in fields[name]:
                for kind, compare in (("min", min), ("max", max)):
                    row = compare(rows, key=lambda item: item[index])
                    self._key_result_rows.append(
                        (f"{label} {kind}", row[-1], row[0],
                         row[1] if name == "Member results" else "", row[index]))
        self._fill(self.key_table, (
            self._format_result_row(row) for row in self._key_result_rows
            if self._result_row_matches(self.key_table, row)
        ))
        sort_column = self._result_sort_column.get(str(self.key_table))
        if sort_column:
            self._sort_result_table_current(self.key_table, sort_column)

    def _update_model_summary(self):
        project = self.shell.project
        self.model_summary.set(
            f"Nodes {len(project['nodes'])}  |  Elements {len(project['elements'])}\n"
            f"Supports {len(project['supports'])}  |  Loads "
            f"{len(project['member_loads']) + len(project['nodal_loads'])}")
        selection = self.graphical_canvas.selection
        parts = [f"Nodes: {', '.join(map(str, sorted(selection.nodes)))}" if selection.nodes else "",
                 f"Elements: {', '.join(map(str, sorted(selection.elements)))}" if selection.elements else ""]
        self.selection_summary.set("\n".join(part for part in parts if part) or "No selection")
        for canvas in self.preview_canvases:
            canvas.refresh()
        selected_nodes = selection.nodes
        selected_elements = selection.elements
        for name, table in self.model_tables.items():
            if name == "Nodes":
                ids = selected_nodes
            elif name == "Elements":
                ids = selected_elements
            elif name == "Supports":
                ids = {row["id"] for row in project["supports"]
                       if row["node_id"] in selected_nodes}
            elif name == "Nodal loads":
                ids = {row["id"] for row in project["nodal_loads"]
                       if row["node_id"] in selected_nodes}
            else:
                ids = {row["id"] for row in project["member_loads"]
                       if row["element_id"] in selected_elements}
            wanted = [
                item for item in table.get_children()
                if int(table.item(item, "values")[0]) in ids
            ]
            if set(table.selection()) != set(wanted):
                table.selection_set(*wanted)
        project_tables = (
            (self.node_table, selected_nodes),
            (self.element_table, selected_elements),
            (self.support_table, {row["id"] for row in project["supports"]
                                  if row["node_id"] in selected_nodes}),
        )
        for table, ids in project_tables:
            wanted = [
                item for item in table.get_children()
                if int(table.item(item, "values")[0]) in ids
            ]
            if set(table.selection()) != set(wanted):
                table.selection_set(*wanted)

    def refresh(self):
        project = self.shell.project
        previous_units = getattr(self, "_displayed_units", None)
        if previous_units and previous_units != project["units"]:
            length_ratio = (LENGTH_TO_METRES[project["units"]["length"]]
                            / LENGTH_TO_METRES[previous_units["length"]])
            self.graphical_canvas.grid /= length_ratio
            for variable in (self.dx, self.dy):
                try:
                    variable.set(str(evaluate_formula(variable.get()) / length_ratio))
                except FormulaError:
                    pass
            self.after_idle(self.fit_model)
        self._displayed_units = dict(project["units"])
        self.units_var.set(self._unit_label(project["units"]))
        length_unit = project["units"]["length"]
        force_unit = project["units"]["force"]
        self.nodes_card.title_label.configure(text=f"Nodes ({length_unit})")
        self.member_load_card.title_label.configure(text=f"Member loads ({force_unit}/{length_unit})")
        self.nodal_load_card.title_label.configure(
            text=f"Nodal loads ({force_unit}, {force_unit} {length_unit})")
        self.material_table.heading("E", text=f"E ({force_unit}/{length_unit}^2)")
        self.node_table.heading("X", text=f"X ({length_unit})")
        self.node_table.heading("Y", text=f"Y ({length_unit})")
        for column in ("X", "Y"):
            self.node_table.column(column, width=88)
        self.member_load_table.heading("Value", text=f"Value ({force_unit}/{length_unit})")
        self.nodal_load_table.heading("FX", text=f"FX ({force_unit})")
        self.nodal_load_table.heading("FY", text=f"FY ({force_unit})")
        self.nodal_load_table.heading("MZ", text=f"MZ ({force_unit} {length_unit})")
        self.member_load_table.heading("Value", text=f"Value ({force_unit}/{length_unit})")
        self.support_table.heading("Spring stiffness",
                                   text=f"Spring ({force_unit} {length_unit})")
        for heading, text in (
            ("Width", f"Width ({length_unit})"), ("Depth", f"Depth ({length_unit})"),
            ("Area", f"Area ({length_unit}^2)"),
            ("Ixx", f"Ixx ({length_unit}^4)"),
            ("Iyy", f"Iyy ({length_unit}^4)"),
        ):
            if heading in self.project_section_table["columns"]:
                self.project_section_table.heading(heading, text=text)
        self.key_table.heading("x (m)", text=f"x ({length_unit})  v")
        self.result_tables["Member results"].heading("x (m)", text=f"x ({length_unit})  v")
        self.result_tables["Reactions"].heading("Fx", text=f"Fx ({force_unit})  v")
        self.result_tables["Reactions"].heading("Fy", text=f"Fy ({force_unit})  v")
        self.result_tables["Reactions"].heading("Mz",
                                                text=f"Mz ({force_unit} {length_unit})  v")
        self.result_tables["Member results"].heading("Axial", text=f"Axial ({force_unit})  v")
        self.result_tables["Member results"].heading("Shear", text=f"Shear ({force_unit})  v")
        self.result_tables["Member results"].heading(
            "Moment", text=f"Moment ({force_unit} {length_unit})  v")
        self.result_tables["Member results"].heading("Deflection (mm)", text="Deflection (mm)  v")
        self.dx_label.configure(text=f"dx ({length_unit})")
        self.dy_label.configure(text=f"dy ({length_unit})")
        current_hash = project_hash(project)
        if self._last_results and self._last_results["project_sha256"] != current_hash:
            self._last_results = None
        selection = self.graphical_canvas.selection
        selection.nodes.intersection_update(node["id"] for node in project["nodes"])
        selection.elements.intersection_update(element["id"] for element in project["elements"])
        self.graphical_canvas.history = self.shell.history
        self.graphical_canvas.set_project(project)
        for preview in self.preview_canvases:
            preview.set_project(project)
        if not self._last_results:
            self.result_canvas.result = None
        self.result_canvas.set_project(project)
        case_values = ["All"] + [f"{c['id']}: {c['name']}" for c in project["load_cases"]]
        self.canvas_case_picker.configure(values=case_values)
        if self.canvas_case.get() not in case_values:
            self.canvas_case.set("All")
        self._change_canvas_case()
        self.project_text.set(project["name"])
        self._fill(self.node_table, ((n["id"], n["x"], n["y"]) for n in project["nodes"]))
        self._fill(self.element_table, ((e["id"], e["node_i"], e["node_j"], e["section_id"],
                                       e["beta_deg"], e["release_i"], e["release_j"])
                                      for e in project["elements"]))
        self._fill(self.support_table, ((s["id"], s["node_id"], s["x"], s["y"],
                                       s["rotation"], s["rotation_stiffness"])
                                      for s in project["supports"]))
        self._fill(self.load_case_table, ((c["id"], c["name"]) for c in project["load_cases"]))
        self._fill(self.member_load_table, ((l["id"], l["case_id"], l["element_id"],
                                            l["direction"], l["value"])
                                           for l in project["member_loads"]))
        self._fill(self.nodal_load_table, ((l["id"], l["case_id"], l["node_id"],
                                           l["fx"], l["fy"], l["mz"])
                                          for l in project["nodal_loads"]))
        self._fill(self.combination_table, (
            self._combination_values(c) for c in project["combinations"]))
        for combination_id, cells in self._combination_cell_drafts.items():
            row = next((row for row in self.combination_table.get_children()
                        if int(self.combination_table.item(row, "values")[0]) == combination_id),
                       None)
            if row:
                for index, value in enumerate(cells):
                    self.combination_table.set(row, self._combination_cell_column(index), value)
        for collection, table in (("load_cases", self.load_case_table),
                                  ("combinations", self.combination_table)):
            for token, item in self._inline_drafts[collection].items():
                values = (self._combination_values(item, include_id=False)
                          if collection == "combinations" else ("", item["name"]))
                table.insert("", "end", iid=token, values=values)
            table.insert("", "end", iid="new", values=("",) * len(table["columns"]))
        for name, source in (
            ("Nodes", self.node_table), ("Elements", self.element_table),
            ("Supports", self.support_table), ("Nodal loads", self.nodal_load_table),
            ("Member loads", self.member_load_table)
        ):
            self._fill(self.model_tables[name], (source.item(row, "values")
                                                for row in source.get_children()))
        self._fill(self.project_section_table, (
            (s["id"], s["name"], s["material_id"], s["width"], s["depth"],
             s["area"], s["ixx"], s["iyy"]) for s in project["sections"]))
        self._fill(self.material_table, ((m["id"], m["name"], m["elastic_modulus"])
                                         for m in project["materials"]))
        self._update_model_summary()
        self._refresh_results()

    def _refresh_results(self):
        results = self._last_results
        self.results_message.set(
            results["engine"] if results else "Solve the model to see results.")
        self._fill(self.key_table, ())
        for table in self.result_tables.values():
            self._fill(table, ())
        project = self.shell.project
        self._result_analyses = []
        if results:
            for kind, collection, id_field in (
                ("Combination", "combinations", "combination_id"),
                ("Load case", "load_cases", "case_id"),
            ):
                names = {row["id"]: row["name"] for row in project[collection]}
                for row in results.get(collection, []):
                    label = f"{row[id_field]} - {names[row[id_field]]}"
                    self._result_analyses.append((label, kind, row))
            counts = {}
            for label, _kind, _row in self._result_analyses:
                counts[label] = counts.get(label, 0) + 1
            self._result_analyses = [
                (f"{label} ({kind})" if counts[label] > 1 else label, kind, row)
                for label, kind, row in self._result_analyses]
        analyses = [label for label, _kind, _row in self._result_analyses]
        self.combination_picker.configure(values=analyses)
        current_analysis = self.result_combination.get()
        self.result_combination.set(
            current_analysis if current_analysis in analyses else (analyses[0] if analyses else ""))
        if results:
            self._show_result_details()
        else:
            self._key_result_rows = []
            self._result_column_filters.clear()
            self._result_selected_nodes.clear()
            self._result_selected_elements.clear()
            self.result_filter.set("")
            for name in self._result_table_rows:
                self._result_table_rows[name] = []
            self.result_canvas.set_result(None)
            self._apply_result_filters()

    def _show_result_details(self):
        if not self._last_results or not self.result_combination.get():
            return
        selection = self.result_combination.get()
        _label, kind, case = next(row for row in self._result_analyses if row[0] == selection)
        if kind == "Load case":
            factors = [{"case_id": case["case_id"], "factor": 1.0}]
        else:
            factors = next(row["factors"] for row in self.shell.project["combinations"]
                           if row["id"] == case["combination_id"])
        loads = combined_loads(self.shell.project, factors)
        self.result_canvas.set_result(case, self.result_field.get(), analysis=selection,
                                      loads=loads, filled=self.result_filled.get())
        length_scale = LENGTH_TO_METRES[self.shell.project["units"]["length"]] / 0.001
        for name in self._result_table_rows:
            self._result_table_rows[name] = []
        for analysis, _kind, result in self._result_analyses:
            self._result_table_rows["Reactions"].extend(
                (r["node_id"], r["fx"], r["fy"], r["mz"], analysis)
                for r in result["reactions"])
            self._result_table_rows["Displacements"].extend(
                (r["node_id"], r["ux"] * length_scale, r["uy"] * length_scale,
                 r["rotation"], analysis) for r in result["displacements"])
            self._result_table_rows["Member results"].extend(
                (member["element_id"], station["x"], station["axial"], station["shear"],
                 station["moment"], station["deflection"] * length_scale, analysis)
                for member in result["members"] for station in member["stations"])
        self._apply_result_filters()


def main():
    Phase1App().mainloop()


if __name__ == "__main__":
    main()
