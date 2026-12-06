"""Built-in and custom section/material library for Phase 2."""

from __future__ import annotations

import copy
import json
import math
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Iterable, Mapping


STEEL_MATERIAL = {
    "id": 1,
    "name": "Steel",
    "elastic_modulus": 205_000_000.0,
}


def _catalog_entry(family: str, name: str, width_mm: float, depth_mm: float,
                   area_mm2: float, ixx_mm4: float, iyy_mm4: float,
                   section_id: int) -> dict:
    return {
        "id": section_id,
        "name": name,
        "material_id": 1,
        "width": width_mm / 1000.0,
        "depth": depth_mm / 1000.0,
        "area": area_mm2 / 1_000_000.0,
        "ixx": ixx_mm4 / 1_000_000_000_000.0,
        "iyy": iyy_mm4 / 1_000_000_000_000.0,
    }


# Common Australian steel sections.  Values are retained in the library as
# millimetre-based catalogue metadata and converted to C1 SI units.
UB_DATA = [
    ("610UB125", 229, 612, 15900, 986e6, 39.3e6),
    ("610UB113", 228, 608, 14400, 875e6, 34.3e6),
    ("610UB101", 228, 602, 13000, 761e6, 29.9e6),
    ("530UB92.4", 209, 533, 11800, 554e6, 23.8e6),
    ("530UB82", 209, 528, 10500, 477e6, 20.2e6),
    ("460UB82.1", 191, 460, 10500, 365e6, 18.6e6),
    ("460UB74.6", 190, 457, 9510, 327e6, 16.7e6),
    ("460UB67.1", 190, 454, 8550, 296e6, 15.0e6),
    ("410UB59.7", 178, 406, 7610, 216e6, 10.8e6),
    ("410UB53.7", 178, 403, 6840, 187e6, 9.43e6),
    ("360UB56.7", 172, 359, 7230, 156e6, 9.36e6),
    ("360UB50.7", 171, 356, 6460, 142e6, 8.42e6),
    ("360UB44.7", 171, 352, 5700, 121e6, 7.20e6),
    ("310UB46.2", 166, 307, 5880, 100e6, 6.73e6),
    ("310UB40.4", 165, 303, 5150, 86.7e6, 5.70e6),
    ("310UB32", 149, 298, 4080, 66.4e6, 3.55e6),
    ("250UB37.3", 146, 256, 4750, 55.7e6, 4.29e6),
    ("250UB31.4", 146, 252, 4000, 43.7e6, 3.55e6),
    ("200UB29.8", 133, 207, 3800, 26.6e6, 2.33e6),
    ("200UB25.4", 133, 203, 3240, 23.7e6, 1.68e6),
    ("180UB22.2", 166, 179, 2830, 17.0e6, 1.96e6),
    ("180UB18.1", 155, 177, 2310, 13.3e6, 1.45e6),
    ("150UB14", 75, 150, 1780, 7.35e6, 0.559e6),
    ("150UB18", 155, 151, 2290, 9.23e6, 1.36e6),
]

UC_DATA = [
    ("310UC158", 327, 327, 20100, 638e6, 210e6),
    ("310UC137", 324, 320, 17500, 545e6, 181e6),
    ("310UC118", 321, 315, 15000, 468e6, 154e6),
    ("310UC96.8", 308, 305, 12300, 358e6, 119e6),
    ("250UC89.5", 256, 260, 11400, 266e6, 88.6e6),
    ("250UC72.9", 254, 253, 9290, 218e6, 67.4e6),
    ("200UC59.5", 205, 210, 7580, 116e6, 38.9e6),
    ("200UC52.2", 204, 206, 6650, 94.7e6, 31.8e6),
    ("200UC46.2", 203, 203, 5880, 84.4e6, 28.3e6),
    ("150UC37.2", 154, 161, 4740, 37.0e6, 12.3e6),
    ("150UC30", 154, 157, 3830, 30.8e6, 10.2e6),
    ("150UC23.4", 152, 152, 2990, 23.5e6, 7.89e6),
    ("100UC14.8", 99, 100, 1880, 6.96e6, 2.27e6),
    ("100UC10", 100, 100, 1270, 4.31e6, 1.41e6),
    ("90UC13.8", 89, 89, 1750, 5.10e6, 1.70e6),
    ("90UC11.2", 89, 89, 1420, 4.30e6, 1.42e6),
    ("75UC11.4", 75, 75, 1450, 3.10e6, 1.03e6),
    ("75UC9.8", 75, 75, 1250, 2.72e6, 0.900e6),
    ("75UC7.5", 75, 75, 950, 2.05e6, 0.680e6),
    ("75UC6.0", 75, 75, 760, 1.58e6, 0.530e6),
]

PFC_DATA = [
    ("380PFC", 100, 380, 5710, 152e6, 8.32e6),
    ("300PFC", 90, 300, 4560, 78.7e6, 5.69e6),
    ("250PFC", 90, 250, 3880, 44.1e6, 4.45e6),
    ("200PFC", 75, 200, 2990, 20.9e6, 2.62e6),
    ("180PFC", 75, 180, 2730, 15.1e6, 2.37e6),
    ("150PFC", 75, 150, 2310, 10.2e6, 1.98e6),
    ("125PFC", 65, 125, 1830, 5.91e6, 1.31e6),
    ("100PFC", 50, 100, 1150, 2.90e6, 0.737e6),
    ("75PFC", 40, 75, 730, 1.04e6, 0.290e6),
    ("350PFC", 100, 350, 5110, 118e6, 7.54e6),
    ("330PFC", 100, 330, 4800, 97.0e6, 6.70e6),
    ("280PFC", 90, 280, 4200, 62.0e6, 4.80e6),
    ("230PFC", 90, 230, 3500, 35.0e6, 3.60e6),
    ("160PFC", 70, 160, 2500, 12.0e6, 2.10e6),
    ("140PFC", 65, 140, 2100, 7.90e6, 1.70e6),
    ("120PFC", 60, 120, 1700, 4.80e6, 1.20e6),
]


BUILTIN_SECTIONS: list[dict] = []
_id = 1
for _family, _data in (("UB", UB_DATA), ("UC", UC_DATA), ("PFC", PFC_DATA)):
    for _name, _width, _depth, _area, _ixx, _iyy in _data:
        BUILTIN_SECTIONS.append(
            _catalog_entry(_family, _name, _width, _depth, _area, _ixx, _iyy, _id)
        )
        _id += 1


BUILTIN_MATERIALS = [copy.deepcopy(STEEL_MATERIAL)]


def get_builtin_sections(family: str | None = None) -> list[dict]:
    """Return copies of built-in catalogue sections."""
    if family:
        family = family.upper()
        return [copy.deepcopy(s) for s in BUILTIN_SECTIONS
                if family in s["name"].upper()]
    return copy.deepcopy(BUILTIN_SECTIONS)


def get_builtin_materials() -> list[dict]:
    return copy.deepcopy(BUILTIN_MATERIALS)


def search_sections(query: str = "", family: str | None = None) -> list[dict]:
    needle = (query or "").strip().upper()
    return [
        section for section in get_builtin_sections(family)
        if not needle or needle in section["name"].upper()
    ]


def calculate_section_properties(shape: str, **dimensions) -> dict[str, float]:
    """Calculate SI properties for rectangle, I-section or box."""
    kind = shape.lower().replace("_", "").replace("-", "")
    finite_positive = lambda name, value: (
        isinstance(value, (int, float))
        and math.isfinite(float(value))
        and float(value) > 0.0
    )

    if kind == "rectangle":
        width = float(dimensions.get("width", dimensions.get("b", 0)))
        depth = float(dimensions.get("depth", dimensions.get("h", 0)))
        if not finite_positive("width", width) or not finite_positive("depth", depth):
            raise ValueError("Rectangle width and depth must be positive numbers")
        area = width * depth
        ixx = width * depth ** 3 / 12.0
        iyy = depth * width ** 3 / 12.0
    elif kind in {"i", "isection"}:
        width = float(dimensions.get("width", dimensions.get("b", 0)))
        depth = float(dimensions.get("depth", dimensions.get("h", 0)))
        flange = float(dimensions.get("flange_thickness",
                                      dimensions.get("tf", 0)))
        web = float(dimensions.get("web_thickness", dimensions.get("tw", 0)))
        values = (width, depth, flange, web)
        if not all(finite_positive(name, value) for name, value in
                   zip(("width", "depth", "flange_thickness", "web_thickness"), values)):
            raise ValueError("I-section dimensions must be positive numbers")
        if 2 * flange >= depth:
            raise ValueError("I-section flange thicknesses leave no web height")
        web_height = depth - 2 * flange
        area = 2 * width * flange + web * web_height
        ixx = (
            2 * (width * flange ** 3 / 12.0
                 + width * flange * (depth / 2.0 - flange / 2.0) ** 2)
            + web * web_height ** 3 / 12.0
        )
        iyy = 2 * (flange * width ** 3 / 12.0) + web_height * web ** 3 / 12.0
    elif kind == "box":
        width = float(dimensions.get("width", dimensions.get("b", 0)))
        depth = float(dimensions.get("depth", dimensions.get("h", 0)))
        thickness = float(dimensions.get("thickness", dimensions.get("t", 0)))
        values = (width, depth, thickness)
        if not all(finite_positive(name, value) for name, value in
                   zip(("width", "depth", "thickness"), values)):
            raise ValueError("Box dimensions must be positive numbers")
        inner_width = width - 2 * thickness
        inner_depth = depth - 2 * thickness
        if inner_width <= 0 or inner_depth <= 0:
            raise ValueError("Box thickness leaves no hollow region")
        area = width * depth - inner_width * inner_depth
        ixx = width * depth ** 3 / 12.0 - inner_width * inner_depth ** 3 / 12.0
        iyy = depth * width ** 3 / 12.0 - inner_depth * inner_width ** 3 / 12.0
    else:
        raise ValueError("Shape must be rectangle, I-section or box")

    return {
        "width": width,
        "depth": depth,
        "area": area,
        "ixx": ixx,
        "iyy": iyy,
    }


calculate_properties = calculate_section_properties
calculate_shape_properties = calculate_section_properties


def calculate_rectangle(width: float, depth: float) -> dict[str, float]:
    return calculate_section_properties("rectangle", width=width, depth=depth)


def calculate_i_section(width: float, depth: float, flange_thickness: float,
                        web_thickness: float) -> dict[str, float]:
    return calculate_section_properties(
        "I-section", width=width, depth=depth,
        flange_thickness=flange_thickness, web_thickness=web_thickness)


def calculate_box(width: float, depth: float, thickness: float) -> dict[str, float]:
    return calculate_section_properties(
        "box", width=width, depth=depth, thickness=thickness)


def get_sections(family: str | None = None) -> list[dict]:
    return get_builtin_sections(family)


list_sections = get_sections


class SectionLibraryError(ValueError):
    pass


class SectionLibrary:
    """Own custom materials and sections, optionally persisted as JSON."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else None
        self.materials = get_builtin_materials()
        self.sections = []
        if self.path and self.path.exists():
            self.load(self.path)

    def load(self, path: str | Path | None = None) -> None:
        source = Path(path) if path is not None else self.path
        if source is None:
            raise SectionLibraryError("A library path is required")
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SectionLibraryError(f"Cannot load section library: {exc}") from exc
        if not isinstance(payload, dict):
            raise SectionLibraryError("Library JSON must contain an object")
        builtins = get_builtin_materials()
        for material in payload.get("materials", []):
            if isinstance(material, dict) and material not in builtins:
                builtins.append(copy.deepcopy(material))
        self.materials = builtins
        self.sections = copy.deepcopy(payload.get("sections", []))

    def save(self, path: str | Path | None = None) -> None:
        target = Path(path) if path is not None else self.path
        if target is None:
            raise SectionLibraryError("A library path is required")
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "materials": [m for m in self.materials if m not in BUILTIN_MATERIALS],
            "sections": self.sections,
        }
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def add_material(self, material: Mapping) -> dict:
        item = copy.deepcopy(dict(material))
        if not item.get("name") or not isinstance(item.get("elastic_modulus", 0), (int, float)):
            raise SectionLibraryError("Material needs a name and positive elastic modulus")
        if item["elastic_modulus"] <= 0:
            raise SectionLibraryError("Elastic modulus must be positive")
        item["id"] = self._next_id(self.materials)
        self.materials.append(item)
        self._auto_save()
        return copy.deepcopy(item)

    def edit_material(self, material_id: int, changes: Mapping) -> dict:
        item = next((m for m in self.materials if m["id"] == material_id), None)
        if item is None:
            raise SectionLibraryError(f"Unknown material ID: {material_id}")
        replacement = copy.deepcopy(item)
        replacement.update(copy.deepcopy(dict(changes)))
        replacement["id"] = material_id
        if not replacement.get("name") or replacement.get("elastic_modulus", 0) <= 0:
            raise SectionLibraryError("Material needs a name and positive elastic modulus")
        item_index = self.materials.index(item)
        self.materials[item_index] = replacement
        self._auto_save()
        return copy.deepcopy(replacement)

    def duplicate_material(self, material_id: int) -> dict:
        item = next((m for m in self.materials if m["id"] == material_id), None)
        if item is None:
            raise SectionLibraryError(f"Unknown material ID: {material_id}")
        duplicate = copy.deepcopy(item)
        duplicate["id"] = self._next_id(self.materials)
        duplicate["name"] = f"{item['name']} copy"
        self.materials.append(duplicate)
        self._auto_save()
        return copy.deepcopy(duplicate)

    def add_section(self, section: Mapping) -> dict:
        item = copy.deepcopy(dict(section))
        required = ("name", "material_id", "width", "depth", "area", "ixx", "iyy")
        if any(field not in item for field in required):
            raise SectionLibraryError("Section is missing required properties")
        for field in ("width", "depth", "area", "ixx", "iyy"):
            if not isinstance(item[field], (int, float)) or item[field] <= 0:
                raise SectionLibraryError(f"Section {field} must be positive")
        item["id"] = self._next_id(self.all_sections())
        self.sections.append(item)
        self._auto_save()
        return copy.deepcopy(item)

    def edit_section(self, section_id: int, changes: Mapping) -> dict:
        item = next((s for s in self.sections if s["id"] == section_id), None)
        if item is None:
            raise SectionLibraryError(f"Unknown section ID: {section_id}")
        replacement = copy.deepcopy(item)
        replacement.update(copy.deepcopy(dict(changes)))
        replacement["id"] = section_id
        if any(replacement.get(field, 0) <= 0 for field in
               ("width", "depth", "area", "ixx", "iyy")):
            raise SectionLibraryError("Section properties must be positive")
        item_index = self.sections.index(item)
        self.sections[item_index] = replacement
        self._auto_save()
        return copy.deepcopy(replacement)

    def duplicate_section(self, section_id: int) -> dict:
        item = next((s for s in self.sections if s["id"] == section_id), None)
        if item is None:
            raise SectionLibraryError(f"Unknown section ID: {section_id}")
        duplicate = copy.deepcopy(item)
        duplicate["id"] = self._next_id(self.all_sections())
        duplicate["name"] = f"{item['name']} copy"
        self.sections.append(duplicate)
        self._auto_save()
        return copy.deepcopy(duplicate)

    def delete_material(self, material_id: int) -> dict:
        item = next((m for m in self.materials if m["id"] == material_id), None)
        if item is None:
            raise SectionLibraryError(f"Unknown material ID: {material_id}")
        if item in BUILTIN_MATERIALS:
            raise SectionLibraryError("Built-in materials cannot be deleted")
        self.materials.remove(item)
        self._auto_save()
        return copy.deepcopy(item)

    def delete_section(self, section_id: int) -> dict:
        item = next((s for s in self.sections if s["id"] == section_id), None)
        if item is None:
            raise SectionLibraryError(f"Unknown section ID: {section_id}")
        self.sections.remove(item)
        self._auto_save()
        return copy.deepcopy(item)

    def all_sections(self) -> list[dict]:
        return get_builtin_sections() + copy.deepcopy(self.sections)

    def search(self, query: str = "", family: str | None = None) -> list[dict]:
        needle = (query or "").strip().upper()
        results = get_builtin_sections(family)
        results += copy.deepcopy(self.sections)
        if family:
            if family.upper() == "CUSTOM":
                results = copy.deepcopy(self.sections)
            else:
                results = [s for s in results
                           if family.upper() in s["name"].upper()]
        if needle:
            results = [s for s in results if needle in s["name"].upper()]
        return results

    def filter_by_family(self, family: str) -> list[dict]:
        return self.search("", family)

    @staticmethod
    def _next_id(items: Iterable[Mapping]) -> int:
        ids = [int(item["id"]) for item in items if "id" in item]
        return max(ids, default=0) + 1

    def _auto_save(self) -> None:
        if self.path:
            self.save()


Library = SectionLibrary
SectionLibraryStore = SectionLibrary


class SectionPicker(ttk.Frame):
    """Reusable searchable section picker; usable with keyboard navigation."""

    def __init__(self, master=None, library: SectionLibrary | None = None,
                 callback=None, **kwargs):
        super().__init__(master, **kwargs)
        self.library = library or SectionLibrary()
        self.callback = callback
        self.selected_section = None

        search_row = ttk.Frame(self)
        search_row.pack(fill="x")
        ttk.Label(search_row, text="Search").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_var)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<Return>", lambda event: self.refresh())
        self.search_var.trace_add("write", lambda *_args: self.refresh())

        self.family_var = tk.StringVar(value="All")
        ttk.Label(search_row, text="Family").pack(side="left")
        family = ttk.Combobox(search_row, textvariable=self.family_var,
                              values=("All", "UB", "UC", "PFC", "Custom"),
                              state="readonly", width=10)
        family.pack(side="left")
        family.bind("<<ComboboxSelected>>", lambda event: self.refresh())

        self.listbox = tk.Listbox(self, exportselection=False)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)
        self.listbox.bind("<Return>", self._on_select)
        self.refresh()

    def refresh(self) -> None:
        family = self.family_var.get()
        family_filter = None if family in ("All", "Custom") else family
        sections = self.library.search(self.search_var.get(), family_filter)
        if family == "Custom":
            sections = [s for s in self.library.sections
                        if self.search_var.get().upper() in s["name"].upper()]
        self.listbox.delete(0, tk.END)
        for section in sections:
            self.listbox.insert(tk.END, section["name"])
        self._sections = sections

    def _on_select(self, event=None) -> None:
        selection = self.listbox.curselection()
        if not selection:
            return
        self.selected_section = copy.deepcopy(self._sections[selection[0]])
        if self.callback:
            self.callback(self.selected_section)
