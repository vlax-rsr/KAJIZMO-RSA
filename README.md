# KAJIZMO - RSA

![Version](https://img.shields.io/badge/version-1.2.0-17365D?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/GUI-PySide6-41CD52?style=flat-square&logo=qt&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D4?style=flat-square&logo=windows&logoColor=white)
![Robot](https://img.shields.io/badge/Autodesk%20Robot-2026%20(RobotOM%2026.0)-0696D7?style=flat-square)
![Tests](https://img.shields.io/badge/tests-7%20passed-1E7A46?style=flat-square)
![Download](https://img.shields.io/badge/T%C3%A9l%C3%A9chargement-build_exe.bat%20%2F%20ZIP-24508A?style=flat-square)

> **Plateforme modulaire pour Autodesk Robot Structural Analysis Professional 2026** (`PySide6` + `RobotOM 26.0`)

**KAJIZMO - RSA** automatise l’implantation d’éléments depuis des plans DWG, la génération des combinaisons de charges et le prédimensionnement béton armé dans Robot Structural Analysis. Son architecture repose sur un **noyau léger** et des **extensions indépendantes** déposées dans `extensions/` : ajouter, désactiver ou supprimer un dossier suffit à gérer les onglets de l’application.

### Documentation complète
- **[Guide d’utilisation détaillé](docs/GUIDE_UTILISATION.md)** — fonctionnement pas à pas de chaque menu, bouton, tableau, réglage `.cov` et extension.
- **[Limitations RobotOM 26.0](docs/ROBOTOM_LIMITATIONS.md)** — contraintes techniques connues de l’API COM.

---

## Extensions disponibles

| Ordre | Extension | Version | Ce qu’elle fait |
|---:|---|---:|---|
| `10` | **Implantation des éléments** (`implantation_elements`) | `0.4.0` | Lit un plan **DWG** externe (`LibreDWG` + `ezdxf`), détecte poteaux, voiles et poutres, affiche un aperçu 2D interactif (IDs `P#` / `V#` / `B#` + mise en évidence de la sélection), prédimensionne les poutres (`L/10`, `L/15`, `L_max/20`) avec contrôle temps réel, et crée les éléments dans Robot. |
| `20` | **Combinaisons de charges** (`combinaisons_charges`) | `1.0.1` | Génère les combinaisons **ELU/ELS** et **personnalisées** (`CUSTOM_USER` & moteur natif `CodeCmbEngine`), détecte et remplace proprement l’existant, et exporte des rapports JSON/TXT. |
| `30` | **Prédim. poutres** (`predim_poutres`) | `1.2.0` | Analyse les files horizontales d’un modèle Robot existant (appuis nodaux, poteaux et **voiles verticaux** pris en compte), valide les sections saisies et réaffecte les étiquettes dans Robot. |
| `40` | **Prédim. poteaux** (`predim_poteaux`) | `1.1.0` | Extrait les efforts normaux ELU par niveau, calcule les sections minimales BA, contrôle les dimensions saisies et réaffecte les sections dans Robot. |

### Noyau partagé (`src/kajizmo_core/`)
- Connexion COM STA **unique** (`RobotConnector`) partagée entre toutes les extensions.
- Gestion autonome des **préférences projet `.cov`** (`config/active_profile.cov` + profil embarqué).
- **Écran de démarrage** (logo **K**), thème **Brume marine**, **jauge de chargement globale `%`**, barre d’état à pastilles fixes et menu **`⋮`** (*Préférences*, *Extensions*, *Rapports & Journaux*, *À propos*).
- **Source unique de version** dans [src/kajizmo_core/__init__.py](src/kajizmo_core/__init__.py) (utilisée automatiquement par *À propos* et `build_exe.bat`).

---

## Prérequis

- **Windows 10/11 64 bits** et **Autodesk Robot Structural Analysis Professional 2026**
- **Depuis les sources / compilation** : Python **3.12+** (testé avec `3.14.7`)
- **LibreDWG** *(lecture DWG dans `implantation_elements`)* : décompresser `libredwg-...-win64` dans `extensions/implantation_elements/libredwg/` (<https://github.com/LibreDWG/libredwg/releases>)

---

## Installation & lancement depuis les sources

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

Sans console : `pythonw.exe main.py`.

---

## Tests

```powershell
python -m pytest tests -v
```

Résultat vérifié : **`7/7` tests passés** (découverte et ordre des extensions, filtrage désactivé/`_`, isolation des pannes, chargement réel de `MainWindow`, détection des voiles verticaux comme appuis de poutres).

---

## Compilation & distribution standalone (`.exe` + `.zip`)

Le script `build_exe.bat` exécute les tests, compile l’application en `--onefile --windowed` (fichiers temporaires isolés dans `.build_tmp/` puis supprimés) et rassemble **tout** dans `build/` :

```powershell
.\build_exe.bat
```

Résultat produit :
```text
build/
├── KAJIZMO - RSA/               # Package standalone (sans Python requis)
│   ├── KAJIZMO-RSA.exe
│   ├── assets/
│   ├── config/
│   ├── extensions/              # Inclut libredwg/
│   └── logs/
└── KAJIZMO - RSA 1.2.0.zip      # Archive prête à partager
```

---

## Gérer les extensions

Chaque sous-dossier de `extensions/` contient un `extension.json` et un `__init__.py` exposant `create_tab(context) -> QWidget`.
- **Désactiver** : passer `"enabled": false` dans `extension.json` ou préfixer le dossier par `_`.
- **Retirer** : supprimer ou déplacer le dossier hors de `extensions/`.
- **Réordonner** : modifier le champ `"order"`.

---

## Versioning

Format sémantique **`MAJEUR.MINEUR.CORRECTIF`** :
- Noyau : défini à un seul endroit dans `src/kajizmo_core/__init__.py` (`__version__`).
- Extensions : définies individuellement dans `extensions/<id>/extension.json` (`"version"`).

---

## Auteur

**© 2026 Riana Stellia**
