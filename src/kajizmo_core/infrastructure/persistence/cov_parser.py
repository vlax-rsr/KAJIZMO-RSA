"""Parseur INI tolérant en lecture seule pour les fichiers ``.cov`` Robot."""

from __future__ import annotations

from pathlib import Path

from kajizmo_core.domain.models.project_preferences import PreferenceProfile


class CovParseError(ValueError):
    """Le fichier ``.cov`` est illisible ou ne possède pas une structure valide."""


def _parse_cov_sections(text: str) -> dict[str, list[tuple[str, str]]]:
    """Parse un fichier ``.cov`` en préservant les clés répétées (ex. ``CombDefFile``)."""
    sections: dict[str, list[tuple[str, str]]] = {}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
            sections.setdefault(current, [])
            continue
        if current is None or "=" not in line:
            continue
        key, value = line.split("=", 1)
        cleaned_key = key.strip()
        cleaned_val = value.strip()
        if len(cleaned_val) >= 2 and cleaned_val[0] == '"' and cleaned_val[-1] == '"':
            cleaned_val = cleaned_val[1:-1]
        sections[current].append((cleaned_key, cleaned_val))
    return sections


def _get_first(sections: dict[str, list[tuple[str, str]]], section: str, key: str) -> str | None:
    for k, v in sections.get(section, ()):
        if k.lower() == key.lower():
            return v
    return None


def _get_int(sections: dict[str, list[tuple[str, str]]], section: str, key: str) -> int | None:
    raw = _get_first(sections, section, key)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def parse_cov_text(text: str, *, fallback_name: str = "profil", is_default_embedded: bool = False) -> PreferenceProfile:
    """Analyse le texte d'un fichier ``.cov`` et retourne un ``PreferenceProfile``."""
    sections = _parse_cov_sections(text)
    if "ACTIVE" not in sections:
        raise CovParseError("Section [ ACTIVE ] introuvable dans le fichier .cov.")
    if "UNITS" not in sections and "STANDARDS" not in sections:
        raise CovParseError("Le fichier .cov ne contient ni [ UNITS ] ni [ STANDARDS ].")

    name = _get_first(sections, "ACTIVE", "JobPreferences") or fallback_name
    version = _get_first(sections, "ACTIVE", "VersionJobPref")

    material_db = _get_first(sections, "DEFAULTS MaterFile", "FileName") or None
    length_unit = _get_first(sections, "UNITS", "Length") or None
    force_unit = _get_first(sections, "UNITS", "Force") or None

    comb_norm = _get_first(sections, "STANDARDS STANDARD_COMBINATIONS n1", "StndCombName") or None

    # Dans les fichiers .cov Robot, les indices *_Active sont 0-based (index 0 -> section n1).
    concrete_idx = _get_int(sections, "STANDARDS", "CONCRETE_Active")
    rc_real_norm = None
    rc_real_num = None
    if concrete_idx is not None and concrete_idx >= 0:
        sec_name = f"STANDARDS CONCRETE n{concrete_idx + 1}"
        rc_real_norm = _get_first(sections, sec_name, "Name") or None
        rc_real_num = _get_int(sections, sec_name, "Number")

    plate_idx = _get_int(sections, "STANDARDS", "PLATE_REINF_Active")
    rc_theo_norm = None
    rc_theo_num = None
    if plate_idx is not None and plate_idx >= 0:
        sec_name = f"STANDARDS PLATE_REINFORCENENT n{plate_idx + 1}"
        rc_theo_norm = _get_first(sections, sec_name, "Name") or None
        rc_theo_num = _get_int(sections, sec_name, "Number")

    seismic_idx = _get_int(sections, "STANDARDS", "SEISMIC_Active")
    seismic_norm = None
    seismic_num = None
    if seismic_idx is not None and seismic_idx >= 0:
        sec_name = f"STANDARDS SEISMIC n{seismic_idx + 1}"
        seismic_norm = _get_first(sections, sec_name, "Name") or None
        seismic_num = _get_int(sections, sec_name, "Number")

    return PreferenceProfile(
        name=name,
        version=version,
        is_default_embedded=is_default_embedded,
        combination_norm=comb_norm,
        rc_real_norm=rc_real_norm,
        rc_real_norm_number=rc_real_num,
        rc_theoretical_norm=rc_theo_norm,
        rc_theoretical_norm_number=rc_theo_num,
        seismic_norm=seismic_norm,
        seismic_norm_number=seismic_num,
        material_database=material_db,
        length_unit=length_unit,
        force_unit=force_unit,
    )


def parse_cov_file(path: Path | str, *, is_default_embedded: bool = False) -> PreferenceProfile:
    """Lit un fichier ``.cov`` (UTF-8 puis fallback CP1252/Latin-1) et le parse."""
    file_path = Path(path)
    if not file_path.is_file():
        raise CovParseError(f"Fichier .cov introuvable : {file_path}")

    raw_bytes = file_path.read_bytes()
    text: str | None = None
    if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw_bytes.decode("utf-16")
    else:
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    if text is None:
        raise CovParseError(f"Encodage illisible pour {file_path}")

    return parse_cov_text(
        text,
        fallback_name=file_path.stem,
        is_default_embedded=is_default_embedded,
    )
