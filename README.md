<div align="center">
  <h1>KAJIZMO - RSA</h1>
  <img alt="Version" src="https://img.shields.io/badge/version-1.2.1-17365D?style=flat-square">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="PySide6" src="https://img.shields.io/badge/GUI-PySide6-41CD52?style=flat-square&logo=qt&logoColor=white">
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D4?style=flat-square&logo=windows&logoColor=white">
  <img alt="Robot" src="https://img.shields.io/badge/Autodesk%20Robot-2026%20(RobotOM%2026.0)-0696D7?style=flat-square">
</div>

Application de bureau dédiée à Autodesk Robot Structural Analysis Professional 2026. Elle permet notamment d’implanter des éléments depuis des plans DWG, de vérifier le modèle, de générer les combinaisons de charges et de prédimensionner les poteaux et poutres en béton armé. Les fonctionnalités sont organisées en extensions dans `extensions/`.

## Release

- **Version actuelle** : [1.2.1 — Releases GitHub](https://github.com/vlax-rsr/KAJIZMO-RSA/releases).
- Pour générer l’exécutable autonome et l’archive ZIP, exécutez `build_exe.bat`. Les fichiers sont placés dans `build/`.

## Démarrage

Depuis la racine du projet, avec Windows 10/11 64 bits, Autodesk Robot Structural Analysis Professional 2026 et Python 3.12 ou supérieur :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Pour la lecture des fichiers DWG avec l’extension `implantation_elements`, placez LibreDWG pour Windows 64 bits dans `extensions/implantation_elements/libredwg/`.

## Documentation

- [Guide d’utilisation](docs/GUIDE_UTILISATION.md)
- [Mesure des performances](docs/PROFILAGE.md)

## Auteur

© 2026 **Riana Stellia**
