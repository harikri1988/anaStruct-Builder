import json

import pytest

from anastruct_builder.section_library import (
    BUILTIN_SECTIONS,
    SectionLibrary,
    calculate_section_properties,
    get_builtin_sections,
)
from anastruct_builder.validation import validate


def test_builtin_catalogue_is_complete_positive_and_contract_safe():
    assert len(BUILTIN_SECTIONS) >= 60
    assert len(get_builtin_sections("UB")) >= 20
    assert len(get_builtin_sections("UC")) >= 20
    assert len(get_builtin_sections("PFC")) >= 10
    for section in BUILTIN_SECTIONS:
        assert set(section) == {
            "id", "name", "material_id", "width", "depth",
            "area", "ixx", "iyy",
        }
        assert section["area"] > 0
        assert section["ixx"] > 0
        assert section["iyy"] > 0


@pytest.mark.parametrize(
    "shape, dimensions, expected",
    [
        ("rectangle", {"width": 0.2, "depth": 0.4},
         {"area": 0.08, "ixx": 0.0010666666666666667,
          "iyy": 0.0002666666666666667}),
        ("I-section", {"width": 0.2, "depth": 0.4,
                       "flange_thickness": 0.02, "web_thickness": 0.01},
         {"area": 0.0116, "ixx": 0.0003279466666666667,
          "iyy": 0.00002669666666666667}),
        ("box", {"width": 0.2, "depth": 0.4, "thickness": 0.02},
         {"area": 0.022400000000000003,
          "ixx": 0.0004445866666666667,
          "iyy": 0.0001437866666666667}),
    ],
)
def test_shape_calculator_matches_hand_values(shape, dimensions, expected):
    result = calculate_section_properties(shape, **dimensions)
    assert set(result) == {"width", "depth", "area", "ixx", "iyy"}
    for key, value in expected.items():
        assert result[key] == pytest.approx(value, rel=1e-3)


def test_custom_library_add_edit_duplicate_delete_and_persistence(tmp_path):
    path = tmp_path / "library.json"
    library = SectionLibrary(path)
    material = library.add_material({
        "name": "Custom steel",
        "elastic_modulus": 210_000_000,
    })
    section = library.add_section({
        "name": "Custom I",
        "material_id": material["id"],
        "width": 0.2,
        "depth": 0.4,
        "area": 0.01,
        "ixx": 0.0002,
        "iyy": 0.00005,
    })
    edited = library.edit_section(section["id"], {"name": "Edited I"})
    duplicate = library.duplicate_section(section["id"])

    reopened = SectionLibrary(path)
    assert reopened.edit_section(duplicate["id"], {"name": "Reloaded I"})["name"] == "Reloaded I"
    assert reopened.delete_section(section["id"])["name"] == "Edited I"
    assert json.loads(path.read_text(encoding="utf-8"))["sections"]


@pytest.mark.parametrize("shape", ["unknown", "", "tee"])
def test_shape_calculator_rejects_unknown_shape(shape):
    with pytest.raises(ValueError):
        calculate_section_properties(shape)
