"""Tests de conversion sur objets Robot simulés."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extensions" / "verification_modele"))
from conversion_bardages import CladdingConverter, read_panel, save_snapshot


def panel(number=12, heights=(0, 0, 0, 0)):
    points = [(0, 0), (4, 0), (4, 3), (0, 3)]
    segments = [
        SimpleNamespace(P1=SimpleNamespace(X=x, Y=y, Z=z))
        for (x, y), z in zip(points, heights)
    ]
    geometry = SimpleNamespace(
        Type=2, Segments=SimpleNamespace(Count=4, Get=lambda i: segments[i - 1])
    )
    obj = Mock(Number=number, StructuralType=4, Main=SimpleNamespace(Geometry=geometry))
    obj.HasLabel.side_effect = lambda label: label == 2
    obj.GetLabelName.return_value = "Two-way"
    def set_label(_type, name):
        obj.HasLabel.side_effect = lambda label: label == 1
        obj.GetLabelName.return_value = name
    obj.SetLabel.side_effect = set_label
    return obj


def converter(obj):
    structure = SimpleNamespace(
        Objects=SimpleNamespace(Get=lambda _n: obj),
        Labels=SimpleNamespace(
            Exist=lambda _t, _n: True,
            Get=lambda _t, _n: SimpleNamespace(Data=SimpleNamespace(Type=2)),
        ),
    )
    app = SimpleNamespace(Project=SimpleNamespace(Structure=structure), Interactive=-1)
    return CladdingConverter(app, {
        "I_LT_CLADDING": 1, "I_LT_PANEL_THICKNESS": 2, "I_OST_SLAB": 4,
        "I_OST_UNDEFINED": 0,
        "I_CT_XY": 2, "I_CT_X": 0, "I_CT_Y": 1,
    })


def test_convert_preserves_object_and_checks_label():
    obj = panel()
    p = read_panel(obj, 1, 2)
    service = converter(obj)
    traces = []
    result = service.convert([p], "Two-way", trace=traces.append)
    assert result.converted == [12]
    assert not result.errors
    obj.SetLabel.assert_called_once_with(1, "Two-way")
    obj.Update.assert_called_once()
    obj.assert_not_called()
    assert service.app.Interactive == -1
    assert any("Fin panneau 12 / SetLabel" in line for line in traces)


def test_interactive_mode_is_restored_after_conversion_error():
    obj = panel()
    snapshot = read_panel(obj, 1, 2)
    obj.Update.side_effect = RuntimeError("Robot indisponible")
    service = converter(obj)
    result = service.convert([snapshot], "Two-way")
    assert result.errors and not result.converted
    assert service.app.Interactive == -1


def test_rejects_sloped_and_changed_panels():
    import pytest

    with pytest.raises(ValueError, match="horizontal"):
        read_panel(panel(heights=(0, 0, 1, 1)), 1, 2)
    obj = panel()
    snapshot = read_panel(obj, 1, 2)
    other = panel(heights=(1, 1, 1, 1))
    result = converter(other).convert([snapshot], "Two-way")
    assert result.errors and not result.converted
    other.SetLabel.assert_not_called()


def test_snapshot_records_contour_before_conversion(tmp_path):
    import json

    p = read_panel(panel(), 1, 2)
    path = save_snapshot(tmp_path, [p], "Two-way")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["distribution"] == "Two-way"
    assert data["panels"][0]["number"] == 12
    assert len(data["panels"][0]["contour"]) == 4


def test_missing_distribution_is_created():
    obj = panel()
    service = converter(obj)
    stored = {}

    def create(_type, name):
        return SimpleNamespace(name=name, Data=SimpleNamespace(Type=None))

    labels = SimpleNamespace(
        Exist=lambda _type, name: name in stored,
        Create=create,
        Store=lambda label: stored.update({label.name: label}),
        Get=lambda _type, name: stored[name],
    )
    service.structure.Labels = labels
    obj.GetLabelName.return_value = "KAJIZMO Two-way"
    result = service.convert([read_panel(obj, 1, 2)], "Two-way")
    assert not result.errors
    assert stored["KAJIZMO Two-way"].Data.Type == 2
    obj.SetLabel.assert_called_once_with(1, "KAJIZMO Two-way")


def test_lists_horizontal_slabs_without_robot_selection():
    service = converter(panel())
    objects = [panel(12), panel(13, heights=(0, 0, 1, 1)), panel(14)]
    objects[2].StructuralType = 5
    service.structure.Objects.GetAll = lambda: SimpleNamespace(
        Count=len(objects), Get=lambda i: objects[i - 1]
    )
    result = service.list_floors()
    assert [p.number for p in result.panels] == [12]
    assert len(result.rejected) == 1


def test_undefined_horizontal_panel_is_listed_and_convertible():
    service = converter(panel())
    undefined_floor = panel(355)
    undefined_floor.StructuralType = 0
    undefined_wall = panel(356, heights=(0, 0, 3, 3))
    undefined_wall.StructuralType = 0
    existing_cladding = panel(357)
    existing_cladding.StructuralType = 4
    existing_cladding.HasLabel.side_effect = lambda label: label == 1
    objects = [undefined_floor, undefined_wall, existing_cladding]
    service.structure.Objects.GetAll = lambda: SimpleNamespace(
        Count=len(objects), Get=lambda i: objects[i - 1]
    )
    service.structure.Objects.Get = lambda n: next(o for o in objects if o.Number == n)
    result = service.list_floors()
    assert [p.number for p in result.panels] == [355]
    assert not result.rejected
    converted = service.convert(result.panels, "Two-way")
    assert converted.converted == [355]
    undefined_floor.SetLabel.assert_called_once_with(1, "Two-way")
