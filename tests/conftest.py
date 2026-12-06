import pytest


def assert_results_close(actual, expected, path=()):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key in expected:
            if key == "x" and "extrema" in path:
                continue
            assert_results_close(actual[key], expected[key], path + (key,))
    elif isinstance(expected, list):
        assert len(actual) == len(expected)
        for a, b in zip(actual, expected):
            assert_results_close(a, b, path)
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=1e-6, abs=1e-7)
    else:
        assert actual == expected


@pytest.fixture
def project():
    return {
        "version": "0.1", "name": "test", "units": {"length": "m", "force": "kN"},
        "nodes": [{"id": 1, "x": 0, "y": 0}, {"id": 2, "x": 2, "y": 0}],
        "materials": [{"id": 1, "name": "steel", "elastic_modulus": 200000000}],
        "sections": [{"id": 1, "name": "section", "material_id": 1,
                      "width": 0.1, "depth": 0.2, "area": 0.01, "ixx": 0.001, "iyy": 0.0001}],
        "elements": [{"id": 1, "node_i": 1, "node_j": 2, "section_id": 1,
                      "beta_deg": 0, "release_i": False, "release_j": False}],
        "supports": [], "load_cases": [], "member_loads": [], "nodal_loads": [], "combinations": [],
    }
