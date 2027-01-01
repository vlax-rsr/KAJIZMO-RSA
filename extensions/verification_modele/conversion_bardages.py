"""Lecture et conversion explicite des planchers en bardages dans Robot."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from math import isfinite
from pathlib import Path
from time import perf_counter
from typing import Callable, TypeVar
from uuid import uuid4

HORIZONTAL_TOLERANCE_M = 0.02
CONTOUR_TYPE = 2
DISTRIBUTIONS = ("Two-way", "One-way X", "One-way Y")
CLADDING_TYPES = {"Two-way": "I_CT_XY", "One-way X": "I_CT_X", "One-way Y": "I_CT_Y"}
Point = tuple[float, float, float]
T = TypeVar("T")


@dataclass(frozen=True)
class Panel:
    number: int
    contour: tuple[Point, ...]

    @property
    def elevation(self) -> float:
        return sum(p[2] for p in self.contour) / len(self.contour)


@dataclass
class SelectionReport:
    panels: list[Panel] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)


@dataclass
class ConversionReport:
    converted: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def save_snapshot(folder: Path, panels: list[Panel], distribution: str) -> Path:
    """Conserve les contours avant toute écriture dans Robot."""
    folder.mkdir(parents=True, exist_ok=True)
    name = f"claddings_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:8]}.json"
    path = folder / name
    with path.open("x", encoding="utf-8") as stream:
        json.dump(
            {"distribution": distribution, "panels": [asdict(p) for p in panels]},
            stream, ensure_ascii=False, indent=2,
        )
    return path


def robot_constants(app) -> dict[str, int]:
    """Lit les constantes de la bibliothèque de types RobotOM connectée."""
    import pythoncom

    library, _ = app._oleobj_.GetTypeInfo().GetContainingTypeLib()
    values = {}
    for i in range(library.GetTypeInfoCount()):
        if library.GetTypeInfoType(i) != pythoncom.TKIND_ENUM:
            continue
        enum = library.GetTypeInfo(i)
        for j in range(enum.GetTypeAttr().cVars):
            variable = enum.GetVarDesc(j)
            values[enum.GetNames(variable.memid)[0]] = variable.value
    return values


def read_panel(obj, cladding_type: int, thickness_type: int) -> Panel:
    """Refuse les objets non horizontaux, déjà convertis ou sans épaisseur."""
    number = int(obj.Number)
    if bool(obj.HasLabel(cladding_type)):
        raise ValueError("déjà associé à un Cladding")
    if not bool(obj.HasLabel(thickness_type)):
        raise ValueError("aucune épaisseur de panneau identifiable")
    geometry = obj.Main.Geometry
    if int(geometry.Type) != CONTOUR_TYPE:
        raise ValueError("géométrie sans contour de panneau")
    segments = geometry.Segments
    points = []
    for i in range(1, int(segments.Count) + 1):
        p = segments.Get(i).P1
        points.append((float(p.X), float(p.Y), float(p.Z)))
    if len(points) < 3 or not all(isfinite(v) for p in points for v in p):
        raise ValueError("contour invalide")
    if max(p[2] for p in points) - min(p[2] for p in points) > HORIZONTAL_TOLERANCE_M:
        raise ValueError("panneau non horizontal")
    area2 = sum(
        p[0] * points[(i + 1) % len(points)][1]
        - points[(i + 1) % len(points)][0] * p[1]
        for i, p in enumerate(points)
    )
    if abs(area2) < 1e-8:
        raise ValueError("contour d’aire nulle")
    return Panel(number, tuple(points))


class CladdingConverter:
    def __init__(self, app, constants: dict[str, int]) -> None:
        self.app = app
        self.structure = app.Project.Structure
        self.constants = constants
        self.cladding_type = constants["I_LT_CLADDING"]
        self.thickness_type = constants["I_LT_PANEL_THICKNESS"]
        self.slab_type = constants["I_OST_SLAB"]
        self.undefined_type = constants["I_OST_UNDEFINED"]

    def _floor_candidate(self, obj) -> bool:
        """Accepte aussi les panneaux sans type structurel, sous réserve de leur géométrie."""
        return int(obj.StructuralType) in (self.slab_type, self.undefined_type)

    def list_floors(self) -> SelectionReport:
        """Liste les dalles horizontales du modèle, sans modifier la sélection Robot."""
        report = SelectionReport()
        objects = self.structure.Objects.GetAll()
        for i in range(1, int(objects.Count) + 1):
            obj = objects.Get(i)
            try:
                if not self._floor_candidate(obj):
                    continue
                if bool(obj.HasLabel(self.cladding_type)):
                    continue
                # Les objets sans type structurel peuvent aussi être des voiles ou contours.
                if int(obj.StructuralType) == self.undefined_type:
                    if not bool(obj.HasLabel(self.thickness_type)):
                        continue
                    try:
                        panel = read_panel(obj, self.cladding_type, self.thickness_type)
                    except ValueError:
                        continue
                    report.panels.append(panel)
                    continue
                number = int(obj.Number)
                report.panels.append(read_panel(obj, self.cladding_type, self.thickness_type))
            except Exception as err:  # noqa: BLE001
                report.rejected.append(f"Objet {i} : {err}")
        return report

    def floor_levels(self, panels: list[Panel]) -> dict[int, str]:
        """Lit les associations aux niveaux Robot sans modifier sa sélection."""
        levels = self.structure.Storeys
        memberships: dict[int, list[str]] = {p.number: [] for p in panels}
        for i in range(1, int(levels.Count) + 1):
            level = levels.Get(i)
            text = str(level.Objects or "").strip()
            if not text:
                continue
            selection = self.structure.Selections.Create(-2)  # I_OT_OBJECT
            selection.FromText(text)
            for number in memberships:
                if selection.Contains(number):
                    memberships[number].append(str(level.Name))
        return {
            number: ", ".join(names) if names else "Non associé"
            for number, names in memberships.items()
        }

    def _distribution_label(self, distribution: str) -> str:
        """Réutilise ou crée un attribut de distribution dans le projet actif."""
        expected = self.constants[CLADDING_TYPES[distribution]]
        labels = self.structure.Labels
        for name in (distribution, f"KAJIZMO {distribution}"):
            if labels.Exist(self.cladding_type, name):
                if int(labels.Get(self.cladding_type, name).Data.Type) == expected:
                    return name
        name = f"KAJIZMO {distribution}"
        if labels.Exist(self.cladding_type, name):
            raise ValueError(f"L’attribut « {name} » existe avec un autre type.")
        label = labels.Create(self.cladding_type, name)
        label.Data.Type = expected
        labels.Store(label)
        if int(labels.Get(self.cladding_type, name).Data.Type) != expected:
            raise ValueError(f"Type de distribution non confirmé pour « {name} ».")
        return name

    def convert(
        self, panels: list[Panel], distribution: str,
        trace: Callable[[str], None] | None = None,
    ) -> ConversionReport:
        if distribution not in DISTRIBUTIONS:
            raise ValueError("Distribution inconnue.")
        report = ConversionReport()
        if not panels:
            return report
        def step(name: str, action: Callable[[], T]) -> T:
            if trace:
                trace(f"Début {name}")
            start = perf_counter()
            try:
                result = action()
            except Exception as err:  # noqa: BLE001
                if trace:
                    trace(f"Échec {name} : {err}")
                raise
            if trace:
                trace(f"Fin {name} ({perf_counter() - start:.3f} s)")
            return result

        interactive = step("lecture Interactive", lambda: self.app.Interactive)
        mode_changed = False
        try:
            # Robot peut demander une confirmation lors de la modification d’un panneau maillé.
            step("désactivation Interactive", lambda: setattr(self.app, "Interactive", 0))
            mode_changed = True
            label_name = step("préparation de l’attribut", lambda: self._distribution_label(distribution))
            for panel in panels:
                prefix = f"panneau {panel.number}"
                try:
                    obj = step(f"{prefix} / Objects.Get", lambda: self.structure.Objects.Get(panel.number))
                    if not step(f"{prefix} / type", lambda: self._floor_candidate(obj)):
                        raise ValueError("le type structurel de l’objet a changé")
                    current = step(
                        f"{prefix} / contour",
                        lambda: read_panel(obj, self.cladding_type, self.thickness_type),
                    )
                    if current != panel:
                        raise ValueError("contour modifié depuis l’analyse, réanalyser le plancher")
                    step(f"{prefix} / SetLabel", lambda: obj.SetLabel(self.cladding_type, label_name))
                    step(f"{prefix} / Update", obj.Update)
                    actual = step(
                        f"{prefix} / vérification attribut",
                        lambda: str(obj.GetLabelName(self.cladding_type)),
                    )
                    if actual != label_name:
                        raise ValueError(f"attribut non confirmé par Robot ({actual})")
                    if step(f"{prefix} / vérification épaisseur", lambda: bool(obj.HasLabel(self.thickness_type))):
                        raise ValueError("épaisseur structurelle encore présente, conversion à vérifier dans Robot")
                    report.converted.append(panel.number)
                except Exception as err:  # noqa: BLE001
                    report.errors.append(f"Panneau {panel.number} : {err}")
        finally:
            if mode_changed:
                try:
                    step("restauration Interactive", lambda: setattr(self.app, "Interactive", interactive))
                except Exception as err:  # noqa: BLE001
                    report.errors.append(f"Restauration du mode interactif impossible : {err}")
        return report
