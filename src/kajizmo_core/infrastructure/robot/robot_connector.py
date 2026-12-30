"""Connexion COM sécurisée à une instance ouverte de Robot Structural Analysis 2026.

Périmètre strict de ce module :
- Initialiser COM en mode STA sur un thread propriétaire unique.
- Vérifier qu'une et une seule instance ``robot.EXE`` est déjà démarrée.
- Établir la connexion via ``win32com.client.Dispatch("Robot.Application")``
  (seul mécanisme externe officiellement documenté par le SDK Robot 2026).
- Vérifier par comparaison des PID qu'aucun nouveau processus Robot n'a été créé.
- Lire uniquement les propriétés d'identification en lecture seule vérifiées dans
  ``robotom.tlb`` (``ProgramVersion`` et ``Version``).
- Libérer proprement les références COM sans jamais appeler ``Quit()`` ni fermer Robot.

Ce module n'accède ni au projet actif, ni à la structure, ni aux cas de charges,
ni aux combinaisons (responsabilité du futur ``RobotProjectManager``).
"""

from __future__ import annotations

import csv
import gc
import subprocess
import threading
from dataclasses import dataclass
from typing import Any

import pythoncom
import win32com.client

ROBOT_PROG_ID = "Robot.Application"
ROBOT_PROCESS_NAME = "robot.exe"
RPC_E_CHANGED_MODE = 0x80010106


class RobotConnectorError(RuntimeError):
    """Erreur de base du connecteur RobotOM."""


class RobotNotRunningError(RobotConnectorError):
    """Aucun processus Robot Structural Analysis n'est actuellement ouvert."""


class MultipleRobotInstancesError(RobotConnectorError):
    """Plusieurs processus Robot sont ouverts et la cible est ambiguë."""


class UnexpectedRobotInstanceError(RobotConnectorError):
    """Un nouveau processus Robot a été détecté (ou le PID initial a disparu) après Dispatch."""

    def __init__(
        self,
        message: str,
        *,
        pids_before: set[int],
        pids_after: set[int],
        new_pids: set[int],
    ) -> None:
        super().__init__(message)
        self.pids_before = frozenset(pids_before)
        self.pids_after = frozenset(pids_after)
        self.new_pids = frozenset(new_pids)


class RobotComError(RobotConnectorError):
    """Erreur liée à l'initialisation ou aux appels COM."""


class RobotThreadError(RobotConnectorError):
    """Appel effectué depuis un thread différent du thread propriétaire STA."""


@dataclass(frozen=True)
class RobotAppInfo:
    """Informations d'identification en lecture seule de l'instance Robot connectée."""

    pid: int
    program_version: str
    version: float


def _format_com_error(err: pythoncom.com_error) -> str:
    """Formate un ``pythoncom.com_error`` avec son code HRESULT hexadécimal."""
    code = err.hresult & 0xFFFFFFFF
    return f"HRESULT=0x{code:08X} ({err.strerror})"


def get_robot_pids() -> set[int]:
    """Retourne les PID des processus ``robot.EXE`` actifs (lecture seule)."""
    result = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {ROBOT_PROCESS_NAME}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        stderr = result.stderr.strip() or "erreur inconnue"
        raise RobotConnectorError(
            f"Impossible d'interroger la liste des processus Robot (code {result.returncode}) : {stderr}"
        )

    pids: set[int] = set()
    for row in csv.reader(result.stdout.splitlines()):
        if len(row) >= 2 and row[0].strip().lower() == ROBOT_PROCESS_NAME:
            pid_text = row[1].strip()
            if pid_text.isdigit():
                pids.add(int(pid_text))
    return pids


class RobotConnector:
    """Gère le cycle de vie de la connexion COM vers Robot Structural Analysis 2026.

    Contraintes de sécurité :
    - N'utilise jamais ``DispatchEx``.
    - N'appelle jamais ``Quit()``.
    - Ne modifie ni ``Visible``, ni ``Interactive``, ni ``UserControl``.
    - Conserve les références COM en cas d'apparition d'un PID inattendu après ``Dispatch``
      afin d'éviter une fermeture implicite avant examen manuel par l'utilisateur.
    - Impose un accès mono-thread conforme au modèle STA exigé par le SDK Robot 2026.
    """

    def __init__(self, prog_id: str = ROBOT_PROG_ID) -> None:
        self._prog_id = prog_id
        self._app: Any | None = None
        self._connected: bool = False
        self._com_initialized: bool = False
        self._owner_thread_id: int | None = None
        self._initial_pid: int | None = None
        self._app_info: RobotAppInfo | None = None
        self._has_unexpected_instance: bool = False

    @property
    def is_connected(self) -> bool:
        """Indique si une connexion validée à une instance Robot existante est active."""
        return self._connected

    @property
    def app_info(self) -> RobotAppInfo | None:
        """Retourne les informations d'identification lues lors de la connexion."""
        return self._app_info

    @property
    def initial_pid(self) -> int | None:
        """Retourne le PID de l'instance Robot ciblée avant l'appel à ``Dispatch``."""
        return self._initial_pid

    @property
    def has_unexpected_instance(self) -> bool:
        """Indique qu'un PID inattendu a été détecté et que les références sont retenues."""
        return self._has_unexpected_instance

    @property
    def application(self) -> Any | None:
        """Référence COM ``IRobotApplication`` (réservée au futur ``RobotProjectManager``)."""
        return self._app

    def _ensure_owner_thread(self) -> None:
        """Vérifie que l'appel s'exécute sur le thread STA propriétaire."""
        current_tid = threading.get_ident()
        if self._owner_thread_id is not None and current_tid != self._owner_thread_id:
            raise RobotThreadError(
                f"Appel COM interdit depuis le thread {current_tid} "
                f"(thread propriétaire STA : {self._owner_thread_id})."
            )

    def _initialize_com_sta(self) -> None:
        """Initialise COM en mode STA sur le thread courant."""
        if self._com_initialized:
            return
        try:
            pythoncom.CoInitialize()
        except pythoncom.com_error as err:
            code = err.hresult & 0xFFFFFFFF
            if code == RPC_E_CHANGED_MODE:
                raise RobotComError(
                    "Le thread courant est déjà initialisé en mode COM incompatible "
                    f"(MTA attendu vs STA requis) : {_format_com_error(err)}"
                ) from err
            raise RobotComError(
                f"Échec de l'initialisation COM STA : {_format_com_error(err)}"
            ) from err
        self._com_initialized = True
        self._owner_thread_id = threading.get_ident()

    def _uninitialize_com_sta(self) -> None:
        """Balance l'appel à ``CoInitialize()`` s'il a été effectué par cette instance."""
        if self._com_initialized:
            pythoncom.CoUninitialize()
            self._com_initialized = False
        self._owner_thread_id = None

    def connect(self) -> RobotAppInfo:
        """Se connecte de façon idempotente à l'unique instance Robot déjà ouverte.

        Raises:
            RobotThreadError: Si appelé depuis un thread différent du thread propriétaire.
            RobotNotRunningError: Si aucun processus ``robot.EXE`` n'est actif.
            MultipleRobotInstancesError: Si plusieurs processus ``robot.EXE`` sont actifs.
            UnexpectedRobotInstanceError: Si un nouveau PID apparaît ou le PID initial disparaît
                après ``Dispatch``. Les références COM sont volontairement conservées.
            RobotComError: En cas d'échec d'initialisation COM, de ``Dispatch`` ou de lecture
                des propriétés d'identification.
        """
        self._ensure_owner_thread()

        if self._has_unexpected_instance:
            raise RobotConnectorError(
                "Une instance Robot inattendue a déjà été détectée lors d'une tentative précédente. "
                "Les références COM sont conservées ; examinez et fermez manuellement l'instance "
                "supplémentaire avant de réessayer."
            )

        if self._connected and self._app is not None and self._app_info is not None:
            return self._app_info

        pids_before = get_robot_pids()
        if not pids_before:
            raise RobotNotRunningError(
                "Aucun processus robot.EXE détecté. Ouvrez Robot Structural Analysis 2026 "
                "avant de tenter la connexion."
            )
        if len(pids_before) > 1:
            sorted_pids = sorted(pids_before)
            raise MultipleRobotInstancesError(
                f"Plusieurs instances robot.EXE détectées ({sorted_pids}). "
                "Connexion annulée pour éviter toute ambiguïté sur l'instance cible."
            )

        initial_pid = next(iter(pids_before))
        self._initialize_com_sta()

        try:
            app = win32com.client.Dispatch(self._prog_id)
        except pythoncom.com_error as err:
            self._uninitialize_com_sta()
            raise RobotComError(
                f"Échec de Dispatch({self._prog_id!r}) : {_format_com_error(err)}"
            ) from err
        except Exception as err:
            self._uninitialize_com_sta()
            raise RobotComError(
                f"Échec inattendu de Dispatch({self._prog_id!r}) : {type(err).__name__}: {err}"
            ) from err

        pids_after = get_robot_pids()
        new_pids = pids_after - pids_before

        if new_pids or initial_pid not in pids_after:
            # Ne jamais appeler Quit() ni libérer prématurément l'objet :
            # la destruction de l'objet COM pourrait fermer l'instance nouvellement créée.
            self._app = app
            self._initial_pid = initial_pid
            self._connected = False
            self._app_info = None
            self._has_unexpected_instance = True
            raise UnexpectedRobotInstanceError(
                "L'attachement à l'instance Robot existante n'est pas démontré : "
                f"PID avant={sorted(pids_before)}, PID après={sorted(pids_after)}, "
                f"nouveaux PID={sorted(new_pids)}. "
                "Les références COM sont conservées ; aucun Quit() n'a été appelé. "
                "Veuillez examiner et fermer manuellement l'éventuelle instance supplémentaire.",
                pids_before=pids_before,
                pids_after=pids_after,
                new_pids=new_pids,
            )

        self._app = app
        self._initial_pid = initial_pid

        try:
            program_version = str(app.ProgramVersion)
            version = float(app.Version)
        except pythoncom.com_error as err:
            self._connected = False
            self._app_info = None
            raise RobotComError(
                "Objet COM récupéré mais échec de lecture des propriétés d'identification "
                f"(ProgramVersion / Version) : {_format_com_error(err)}"
            ) from err
        except (TypeError, ValueError) as err:
            self._connected = False
            self._app_info = None
            raise RobotComError(
                "Propriétés d'identification RobotOM inattendues "
                f"(ProgramVersion / Version) : {type(err).__name__}: {err}"
            ) from err

        self._app_info = RobotAppInfo(
            pid=initial_pid,
            program_version=program_version,
            version=version,
        )
        self._connected = True
        return self._app_info

    def check_connection(self) -> bool:
        """Vérifie que la connexion active répond toujours en lecture seule.

        Returns:
            ``True`` si le PID initial existe toujours et que ``ProgramVersion`` répond.
            ``False`` si le connecteur n'est pas connecté.

        Raises:
            RobotThreadError: Si appelé depuis un thread différent du thread propriétaire.
            RobotComError: Si le connecteur était connecté mais que Robot ne répond plus.
        """
        self._ensure_owner_thread()

        if not self._connected or self._app is None or self._initial_pid is None:
            return False

        current_pids = get_robot_pids()
        if self._initial_pid not in current_pids:
            self._connected = False
            raise RobotComError(
                f"Le processus Robot initial (PID {self._initial_pid}) n'est plus actif "
                f"(PID présents : {sorted(current_pids)})."
            )

        try:
            _ = self._app.ProgramVersion
        except pythoncom.com_error as err:
            self._connected = False
            raise RobotComError(
                f"Perte de communication COM avec Robot (PID {self._initial_pid}) : "
                f"{_format_com_error(err)}"
            ) from err

        return True

    def disconnect(self, *, force: bool = False) -> None:
        """Libère les références COM détenues sans jamais fermer Robot ni appeler ``Quit()``.

        Args:
            force: Permet de libérer explicitement les références même si un PID inattendu
                avait été détecté lors de ``connect()`` (à utiliser uniquement après
                vérification manuelle par l'utilisateur).

        Raises:
            RobotThreadError: Si appelé depuis un thread différent du thread propriétaire.
            RobotConnectorError: Si ``has_unexpected_instance`` est vrai et ``force`` est faux.
        """
        self._ensure_owner_thread()

        if self._has_unexpected_instance and not force:
            raise RobotConnectorError(
                "Déconnexion refusée automatiquement car un PID Robot inattendu a été détecté. "
                "Vérifiez et fermez manuellement l'instance supplémentaire, puis appelez "
                "disconnect(force=True) si nécessaire."
            )

        self._app = None
        self._connected = False
        self._app_info = None
        self._initial_pid = None
        self._has_unexpected_instance = False

        gc.collect()
        self._uninitialize_com_sta()
