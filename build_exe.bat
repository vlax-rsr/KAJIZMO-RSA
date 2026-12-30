@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"

set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
if not exist ".venv\Scripts\python.exe" if exist "..\RSA\combinaison_charges\.venv\Scripts\python.exe" set "PYTHON=..\RSA\combinaison_charges\.venv\Scripts\python.exe"

for /f "tokens=2 delims==" %%V in ('findstr /B /C:"__version__" "src\kajizmo_core\__init__.py"') do set "VERSION=%%V"
if not defined VERSION (
    echo ECHEC : impossible de lire la version dans src\kajizmo_core\__init__.py.
    exit /b 1
)
set "VERSION=%VERSION: =%"
set "VERSION=%VERSION:"=%"

set "APP_NAME=KAJIZMO - RSA"
set "OUT_DIR=build"
set "PKG_DIR=%OUT_DIR%\%APP_NAME%"
set "TMP_DIR=.build_tmp"
set "ZIP_PATH=%OUT_DIR%\%APP_NAME% %VERSION%.zip"

echo === %APP_NAME% v%VERSION% ===
echo.
echo [1/4] Execution des tests unitaires...
"%PYTHON%" -m pytest tests -q
if errorlevel 1 (
    echo ECHEC des tests unitaires.
    exit /b 1
)

echo.
echo [2/4] Preparation des dossiers...
if exist "%OUT_DIR%" rmdir /s /q "%OUT_DIR%"
if exist "%TMP_DIR%" rmdir /s /q "%TMP_DIR%"
mkdir "%PKG_DIR%"
mkdir "%TMP_DIR%"

echo.
echo [3/4] Compilation de KAJIZMO-RSA.exe (standalone)...
"%PYTHON%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name KAJIZMO-RSA ^
    --distpath "%PKG_DIR%" ^
    --workpath "%TMP_DIR%\work" ^
    --specpath "%TMP_DIR%" ^
    --paths src ^
    --icon "%CD%\assets\kajizmo_rsa.ico" ^
    --add-data "%CD%\assets\kajizmo_rsa.ico;assets" ^
    --add-data "%CD%\assets\kajizmo_rsa.png;assets" ^
    --add-data "%CD%\assets\chevron_down.svg;assets" ^
    --add-data "%CD%\assets\chevron_down_disabled.svg;assets" ^
    --add-data "%CD%\assets\chevron_up.svg;assets" ^
    --add-data "%CD%\assets\chevron_up_disabled.svg;assets" ^
    --add-data "%CD%\src\kajizmo_core\infrastructure\persistence\default_profile.cov;kajizmo_core\infrastructure\persistence" ^
    --hidden-import win32com.client ^
    --hidden-import pythoncom ^
    --hidden-import pywintypes ^
    --hidden-import ezdxf ^
    --hidden-import ezdxf.recover ^
    --hidden-import logging.handlers ^
    --hidden-import shutil ^
    --hidden-import tempfile ^
    --hidden-import kajizmo_core ^
    --hidden-import kajizmo_core.domain.models ^
    --hidden-import kajizmo_core.domain.models.poteaux ^
    --hidden-import kajizmo_core.domain.models.poutres ^
    --hidden-import kajizmo_core.domain.models.operation_report ^
    --hidden-import kajizmo_core.domain.models.project_preferences ^
    --hidden-import kajizmo_core.domain.models.robot_load_case ^
    --hidden-import kajizmo_core.domain.models.robot_norm_info ^
    --hidden-import kajizmo_core.domain.models.robot_project_info ^
    --hidden-import kajizmo_core.infrastructure.robot.robot_structure_extractor ^
    --hidden-import kajizmo_core.infrastructure.robot.robot_section_assigner ^
    --hidden-import kajizmo_core.infrastructure.robot.robot_load_case_manager ^
    --hidden-import kajizmo_core.infrastructure.robot.robot_norm_manager ^
    --hidden-import kajizmo_core.infrastructure.robot.robot_project_manager ^
    --hidden-import kajizmo_core.infrastructure.robot.robot_preferences_manager ^
    --hidden-import kajizmo_core.infrastructure.reporting.report_writer ^
    --hidden-import kajizmo_core.infrastructure.logging_config ^
    --hidden-import kajizmo_core.presentation.theme ^
    --hidden-import kajizmo_core.presentation.dialogs ^
    --hidden-import kajizmo_core.presentation.extensions_dialog ^
    --hidden-import kajizmo_core.presentation.splash ^
    --hidden-import PySide6.QtGui ^
    --hidden-import PySide6.QtCore ^
    --hidden-import PySide6.QtWidgets ^
    main.py

if errorlevel 1 (
    echo ECHEC de la compilation de KAJIZMO-RSA.exe.
    if exist "%TMP_DIR%" rmdir /s /q "%TMP_DIR%"
    exit /b 1
)

echo.
echo [4/4] Assemblage du package et creation de l'archive ZIP...
robocopy "assets" "%PKG_DIR%\assets" /E /NFL /NDL /NJH /NJS /NC /NS > nul
robocopy "config" "%PKG_DIR%\config" /E /NFL /NDL /NJH /NJS /NC /NS > nul
robocopy "extensions" "%PKG_DIR%\extensions" /E /XD __pycache__ .pytest_cache logs /XF *.pyc *.pyo *.log /NFL /NDL /NJH /NJS /NC /NS > nul
mkdir "%PKG_DIR%\logs"

if exist "%TMP_DIR%" rmdir /s /q "%TMP_DIR%"

powershell -NoProfile -Command "Compress-Archive -Path '%PKG_DIR%' -DestinationPath '%ZIP_PATH%' -Force"
if errorlevel 1 (
    echo ECHEC de la creation de l'archive ZIP.
    exit /b 1
)

echo.
echo SUCCES !
echo   Version : %VERSION%
echo   Dossier : %CD%\%PKG_DIR%
echo   Archive : %CD%\%ZIP_PATH%
endlocal
