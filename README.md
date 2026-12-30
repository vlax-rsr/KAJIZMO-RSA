# KAJIZMO - RSA

![Version](https://img.shields.io/badge/version-1.2.1-17365D?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/GUI-PySide6-41CD52?style=flat-square&logo=qt&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D4?style=flat-square&logo=windows&logoColor=white)
![Robot](https://img.shields.io/badge/Autodesk%20Robot-2026%20(RobotOM%2026.0)-0696D7?style=flat-square)
![Tests](https://img.shields.io/badge/tests-9%20passed-1E7A46?style=flat-square)
[![Download](https://img.shields.io/badge/T%C3%A9l%C3%A9chargement-v1.2.1%20(EXE%20%2F%20ZIP)-24508A?style=flat-square)](https://github.com/vlax-rsr/KAJIZMO-RSA/releases/tag/v1.2.1)

> **Plateforme modulaire pour Autodesk Robot Structural Analysis Professional 2026** (`PySide6` + `RobotOM 26.0`)

**KAJIZMO - RSA** automatise l’implantation d’éléments depuis des plans DWG, la vérification du modèle (nœuds isolés), la génération des combinaisons de charges et le prédimensionnement béton armé dans Robot Structural Analysis. Son architecture repose sur un **noyau léger** et des **extensions indépendantes** déposées dans `extensions/` : ajouter, désactiver ou supprimer un dossier suffit à gérer les onglets de l’application.

### Documentation complète
- **[Guide d’utilisation détaillé](docs/GUIDE_UTILISATION.md)** — fonctionnement pas à pas de chaque menu, bouton, tableau, réglage `.cov` et extension.
- **[Limitations RobotOM 26.0](docs/ROBOTOM_LIMITATIONS.md)** — contraintes techniques connues de l’API COM.

---

## Prérequis

- **Windows 10/11 64 bits** et **Autodesk Robot Structural Analysis Professional 2026**
- **Depuis les sources / compilation** : Python **3.12+** (testé avec `3.14.7`)
- **LibreDWG** *(lecture DWG dans `implantation_elements`)* : décompresser `libredwg-...-win64` dans `extensions/implantation_elements/libredwg/` (<https://github.com/LibreDWG/libredwg/releases>)

---

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

---


## Auteur

**© 2026 Riana Stellia**
