"""Interface d'implantation de la structure dans Robot à partir d'un DWG."""

from __future__ import annotations

import math
import sys
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGraphicsScene, QGraphicsView,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from lecture_dwg import ErreurDwg, Plan, lire_plan
import predim
import robot_dalles
import robot_poutres
import robot_voiles
from journal import demarrer, log
from robot_poteaux import Robot
from kajizmo_core.infrastructure.performance import measure_operation, timed_operation

GRIS_PRESENT = QColor("#B0B0B0")
BLEU = QColor("#1F3A5F")
VERT = QColor("#2E7D32")
ORANGE = QColor("#EF6C00")


def virgule(valeur: float) -> str:
    return f"{valeur:.2f}".replace(".", ",")


class _NoWheelSpinBox(QSpinBox):
    """SpinBox insensible à la molette : seule la table défile au scroll."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


class SchemaPoutre(QWidget):
    """Élévation d'une poutre : ▲ pour un appui, longueurs des travées au-dessus."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(62)
        self.poutre: predim.Resultat | None = None

    def montrer(self, poutre) -> None:
        self.poutre = poutre
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        r = self.poutre
        if r is None:
            return
        peintre = QPainter(self)
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        marge, y = 16.0, 28.0
        largeur = self.width() - 2 * marge

        def x(s):
            return marge + largeur * s / r.longueur

        peintre.setPen(QPen(VERT, 4))
        peintre.drawLine(QPointF(x(0), y), QPointF(x(r.longueur), y))

        appuis = set(r.appuis)
        if r.appuis or not any(a.startswith("Aucun appui") for a in r.alertes):
            for t in r.travees:
                libre_debut = t.porte_a_faux and t.debut == 0.0
                libre_fin = t.porte_a_faux and t.fin == r.longueur
                appuis |= ({t.debut} if not libre_debut else set()) | ({t.fin} if not libre_fin else set())
        peintre.setPen(Qt.PenStyle.NoPen)
        peintre.setBrush(QBrush(ORANGE))
        for s in appuis:
            peintre.drawPolygon(QPolygonF([
                QPointF(x(s), y + 3), QPointF(x(s) - 7, y + 17), QPointF(x(s) + 7, y + 17)]))

        peintre.setPen(self.palette().windowText().color())
        for t in r.travees:
            texte = virgule(t.longueur)
            taille = peintre.fontMetrics().horizontalAdvance(texte)
            milieu = x((t.debut + t.fin) / 2)
            # Travée trop étroite pour son texte : il passe sous la poutre
            dessous = taille + 4 > x(t.fin) - x(t.debut)
            peintre.drawText(QPointF(milieu - taille / 2, y + 32 if dessous else y - 9), texte)


class VuePlan(QGraphicsView):
    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)

    def dessiner(self, poteaux, presents: set[int], voiles=(), voiles_presents=frozenset(),
                 poutres=(), choisie: int | None = None,
                 poteau_choisi: int | None = None,
                 voile_choisi: str | None = None,
                 numeros: bool = True) -> None:
        scene = self.scene()
        scene.clear()
        echelle = 40.0  # pixels par mètre
        for v in voiles:
            voile_en_vue = v.nom == voile_choisi
            base_c = GRIS_PRESENT if v.nom in voiles_presents else QColor("#C2185B")
            couleur = ORANGE if voile_en_vue else base_c
            epaisseur = max(3.0, v.e_cm / 100 * echelle) + (4.0 if voile_en_vue else 0.0)
            stylo = QPen(couleur, epaisseur)
            stylo.setCapStyle(Qt.PenCapStyle.FlatCap)
            ligne = scene.addLine(v.a[0] * echelle, -v.a[1] * echelle,
                                  v.b[0] * echelle, -v.b[1] * echelle, stylo)
            ligne.setToolTip(f"{v.nom} — {v.e_cm} cm — {v.longueur:.2f} m")
            nom = scene.addSimpleText(v.nom)
            nom.setBrush(QBrush(ORANGE if voile_en_vue else base_c))
            pol_v = nom.font()
            pol_v.setPointSize(14 if voile_en_vue else 11)
            pol_v.setBold(True)
            nom.setFont(pol_v)
            nom.setPos((v.a[0] + v.b[0]) / 2 * echelle + 4, -(v.a[1] + v.b[1]) / 2 * echelle - 18)
        for r in poutres:
            en_vue = r.numero == choisie
            stylo = QPen(ORANGE if en_vue else VERT, 7.0 if en_vue else 3.0)
            ligne = scene.addLine(r.a[0] * echelle, -r.a[1] * echelle,
                                  r.b[0] * echelle, -r.b[1] * echelle, stylo)
            ligne.setToolTip(f"{r.nom} — {r.type} — {r.b_cm}×{r.h_cm or '—'} cm")
            x, y = r.point(r.longueur * 0.43)
            nom = scene.addSimpleText(r.nom)
            nom.setBrush(QBrush(ORANGE if en_vue else VERT))
            police = nom.font()
            police.setPointSize(16)
            police.setBold(True)
            nom.setFont(police)
            nom.setPos(x * echelle + 4, -y * echelle - 18)
        for p in poteaux:
            a = math.radians(p.angle)
            # Agrandis ×2 pour rester lisibles à l'échelle du bâtiment
            demi_b, demi_h = p.b_cm / 100, p.h_cm / 100
            coins = [
                QPointF((p.x + u * math.cos(a) - v * math.sin(a)) * echelle,
                        -(p.y + u * math.sin(a) + v * math.cos(a)) * echelle)
                for u, v in ((-demi_b, -demi_h), (demi_b, -demi_h),
                             (demi_b, demi_h), (-demi_b, demi_h))
            ]
            poteau_en_vue = p.numero == poteau_choisi
            base_c = GRIS_PRESENT if p.numero in presents else BLEU
            couleur = ORANGE if poteau_en_vue else base_c
            stylo_p = QPen(couleur, 3.0 if poteau_en_vue else 1.0)
            forme = scene.addPolygon(QPolygonF(coins), stylo_p, QBrush(couleur))
            forme.setToolTip(f"P{p.numero} — {p.section} cm — {p.angle}°")
            texte = scene.addSimpleText(f"P{p.numero}")
            texte.setBrush(QBrush(ORANGE if poteau_en_vue else base_c))
            pol_p = texte.font()
            pol_p.setPointSize(14 if poteau_en_vue else 11)
            pol_p.setBold(True)
            texte.setFont(pol_p)
            texte.setPos(p.x * echelle + 10, -p.y * echelle - 26)
        # Appuis (pleins) et raccords (vides) de la poutre choisie
        for r in poutres:
            if r.numero != choisie:
                continue
            for abscisses, fond in ((r.appuis, QBrush(ORANGE)), (r.raccords, QBrush(Qt.GlobalColor.white))):
                for abscisse in abscisses:
                    x, y = r.point(abscisse)
                    scene.addEllipse(x * echelle - 9, -y * echelle - 9, 18, 18, QPen(ORANGE, 3), fond)
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-20, -20, 20, 20))
        self.ajuster()

    def ajuster(self) -> None:
        if self.scene().items():
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.ajuster()


class Fenetre(QWidget):
    def __init__(self, fabrique_robot=Robot, auto_connect: bool = True, progress_callback=None) -> None:
        super().__init__()
        self._fabrique = fabrique_robot
        self._progress = progress_callback or (lambda _pct, _msg="": None)
        self._robot = None
        self._plan: Plan | None = None
        self._etages = []
        self._presents: set[int] = set()
        self._voiles_presents: set[str] = set()
        self._poutres: list[predim.Resultat] = []
        self._hauteurs: dict[int, int] = {}              # hauteurs saisies par l'utilisateur
        self._inversions: set[frozenset[int]] = set()    # croisements inversés
        self._choisie: int | None = None
        self._poteau_choisi: int | None = None
        self._voile_choisi: str | None = None
        self._etat_poutres: dict[int, tuple[int, int]] = {}
        self._cache_robot: dict | None = None
        self._historique: list[dict] = []
        self._detail_ouvert: bool = False
        self.setWindowTitle("Implantation de la structure")
        self.resize(1000, 700)
        self._construire()
        if auto_connect:
            self.connecter()
        else:
            self.etat_robot.setText("Non connecté — utilisez « Connecter » en haut.")

    def _construire(self) -> None:
        racine = QVBoxLayout(self)
        racine.setContentsMargins(10, 8, 10, 8)
        racine.setSpacing(6)

        # Ligne unique : DWG | Niveau | Matériau
        barre_haut = QHBoxLayout()
        barre_haut.setSpacing(8)
        barre_haut.addWidget(QLabel("DWG :"))
        self.champ_dwg = QLineEdit(readOnly=True)
        self.champ_dwg.setPlaceholderText("Choisir un plan .dwg…")
        barre_haut.addWidget(self.champ_dwg, stretch=2)
        parcourir = QPushButton("Parcourir…")
        parcourir.clicked.connect(self._parcourir)
        barre_haut.addWidget(parcourir)

        barre_haut.addSpacing(8)
        barre_haut.addWidget(QLabel("Niveau :"))
        self.liste_etages = QComboBox()
        self.liste_etages.setMinimumWidth(190)
        self.liste_etages.currentIndexChanged.connect(self._actualiser)
        barre_haut.addWidget(self.liste_etages, stretch=1)

        barre_haut.addSpacing(8)
        barre_haut.addWidget(QLabel("Matériau :"))
        self.liste_materiaux = QComboBox()
        self.liste_materiaux.setMinimumWidth(120)
        barre_haut.addWidget(self.liste_materiaux)
        racine.addLayout(barre_haut)

        # Ligne compacte : cases à cocher Éléments + résumé à droite
        ligne_elements = QHBoxLayout()
        ligne_elements.setSpacing(10)
        ligne_elements.addWidget(QLabel("Éléments :"))
        self.case_poteaux = QCheckBox("Poteaux", checked=True)
        self.case_voiles = QCheckBox("Voiles", checked=True)
        self.case_poutres = QCheckBox("Poutres", checked=True)
        self.case_dalles = QCheckBox("Sols / Dalles", checked=True)
        for case in (self.case_poteaux, self.case_voiles, self.case_poutres, self.case_dalles):
            case.toggled.connect(self._actualiser)
            ligne_elements.addWidget(case)
        self.spin_ep_dalle = _NoWheelSpinBox()
        self.spin_ep_dalle.setRange(8, 100)
        self.spin_ep_dalle.setSingleStep(5)
        self.spin_ep_dalle.setValue(20)
        self.spin_ep_dalle.setSuffix(" cm")
        self.spin_ep_dalle.setToolTip("Épaisseur des dalles / sols créés")
        self.spin_ep_dalle.setFixedWidth(74)
        self.case_dalles.toggled.connect(self.spin_ep_dalle.setEnabled)
        ligne_elements.addWidget(QLabel("Ép. :"))
        ligne_elements.addWidget(self.spin_ep_dalle)
        ligne_elements.addSpacing(12)
        self.resume = QLabel("Choisissez un fichier DWG.")
        self.resume.setWordWrap(True)
        ligne_elements.addWidget(self.resume, stretch=1)
        racine.addLayout(ligne_elements)

        # Conservé en interne (non affiché) : l'état Robot est affiché dans la barre d'état du noyau
        self.etat_robot = QLabel()
        self.etat_robot.setVisible(False)

        separateur = QSplitter(Qt.Orientation.Horizontal)
        self.tableau = QTableWidget(0, 6)
        self.tableau.setHorizontalHeaderLabels(["ID", "X (m)", "Y (m)", "B×H (cm)", "Angle (°)", "État"])
        self.tableau.verticalHeader().setVisible(False)
        self.tableau.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tableau.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tableau.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.tableau.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tableau.itemSelectionChanged.connect(self._choisir_poteau)
        self.tableau_voiles = QTableWidget(0, 4)
        self.tableau_voiles.setHorizontalHeaderLabels(["ID", "Épaisseur (cm)", "Longueur (m)", "État"])
        self.tableau_voiles.verticalHeader().setVisible(False)
        self.tableau_voiles.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tableau_voiles.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tableau_voiles.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.tableau_voiles.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tableau_voiles.itemSelectionChanged.connect(self._choisir_voile)
        onglets = QTabWidget()
        onglets.addTab(self.tableau, "Poteaux")
        onglets.addTab(self.tableau_voiles, "Voiles")
        self.tableau_poutres = QTableWidget(0, 7)
        self.tableau_poutres.setHorizontalHeaderLabels(
            ["ID", "Type", "L max\n(m)", "b\n(cm)", "h prop.\n(cm)", "h\n(cm)", "État"])
        self.tableau_poutres.verticalHeader().setVisible(False)
        self.tableau_poutres.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tableau_poutres.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tableau_poutres.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        hdr_p = self.tableau_poutres.horizontalHeader()
        hdr_p.setFixedHeight(52)
        hdr_p.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr_p.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr_p.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr_p.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr_p.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hdr_p.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.tableau_poutres.setColumnWidth(5, 92)
        hdr_p.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.tableau_poutres.itemSelectionChanged.connect(self._choisir_poutre)
        self.page_poutres = QWidget()
        page = QVBoxLayout(self.page_poutres)
        page.setContentsMargins(0, 0, 0, 0)
        page.addWidget(self.tableau_poutres, stretch=1)
        onglets.addTab(self.page_poutres, "Poutres")
        self.onglets = onglets
        separateur.addWidget(onglets)
        self.vue = VuePlan()
        separateur.addWidget(self.vue)
        separateur.setSizes([520, 480])
        racine.addWidget(separateur, stretch=1)

        # Carte "Détail de la poutre" (masquée par défaut, dépliable)
        self.cadre_detail = QFrame()
        self.cadre_detail.setObjectName("Card")
        self.cadre_detail.setVisible(False)
        detail_root = QVBoxLayout(self.cadre_detail)
        detail_root.setContentsMargins(14, 10, 14, 12)
        detail_root.setSpacing(8)

        # En-tête : titre + badges à gauche, chips métriques à droite
        hdr_detail = QHBoxLayout()
        hdr_detail.setSpacing(8)
        self.detail = QLabel("Détail de la poutre")
        self.detail.setStyleSheet("color: #17365D; font-size: 13px; font-weight: 700;")
        hdr_detail.addWidget(self.detail)

        self.badge_type = QLabel("")
        self.badge_type.setStyleSheet(
            "background-color: #E6F0FA; color: #17365D; border: 1px solid #C4D1DE; "
            "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
        )
        hdr_detail.addWidget(self.badge_type)

        self.badge_appuis = QLabel("")
        self.badge_appuis.setStyleSheet(
            "background-color: #F0F3F6; color: #5E6B78; border: 1px solid #D3D9DF; "
            "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
        )
        hdr_detail.addWidget(self.badge_appuis)
        hdr_detail.addStretch()

        self.chip_b = QLabel("")
        self.chip_h = QLabel("")
        self.chip_l = QLabel("")
        for chip in (self.chip_b, self.chip_h, self.chip_l):
            chip.setStyleSheet(
                "background-color: #F7F9FB; color: #1B2A3A; border: 1px solid #D3D9DF; "
                "border-radius: 10px; padding: 2px 10px; font-size: 11px; font-weight: 600;"
            )
            hdr_detail.addWidget(chip)
        detail_root.addLayout(hdr_detail)

        # Corps 2 colonnes : schéma (60%) | croisements + alerte (40%)
        corps_detail = QHBoxLayout()
        corps_detail.setSpacing(14)

        schema_frame = QFrame()
        schema_frame.setStyleSheet(
            "QFrame { background-color: #F7F9FB; border: 1px solid #DCE4EC; border-radius: 6px; }"
        )
        schema_layout = QVBoxLayout(schema_frame)
        schema_layout.setContentsMargins(8, 6, 8, 6)
        self.schema = SchemaPoutre()
        schema_layout.addWidget(self.schema)
        corps_detail.addWidget(schema_frame, stretch=3)

        droite_detail = QVBoxLayout()
        droite_detail.setSpacing(8)
        droite_detail.addWidget(QLabel("Croisement :"))
        ligne_croisement = QHBoxLayout()
        ligne_croisement.setSpacing(6)
        self.liste_croisements = QComboBox()
        ligne_croisement.addWidget(self.liste_croisements, stretch=1)
        self.bouton_inverser = QPushButton("Inverser")
        self.bouton_inverser.clicked.connect(self._inverser_choisi)
        ligne_croisement.addWidget(self.bouton_inverser)
        droite_detail.addLayout(ligne_croisement)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setMinimumWidth(1)
        self.note.setStyleSheet(
            "background-color: #FFF8E7; color: #7A4B00; border: 1px solid #F0D290; "
            "border-left: 3px solid #EF6C00; border-radius: 4px; padding: 6px 8px; font-size: 11px;"
        )
        droite_detail.addWidget(self.note)
        droite_detail.addStretch()
        corps_detail.addLayout(droite_detail, stretch=2)
        detail_root.addLayout(corps_detail)

        racine.addWidget(self.cadre_detail)
        onglets.currentChanged.connect(lambda _: self._dessiner())

        # Barre d'actions inférieure : bouton repliable à gauche | Créer dans Robot à droite
        barre_bas = QHBoxLayout()
        barre_bas.setSpacing(10)
        self.bouton_toggle_detail = QPushButton("▸ Afficher le détail de la poutre")
        self.bouton_toggle_detail.setFlat(True)
        self.bouton_toggle_detail.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bouton_toggle_detail.setStyleSheet(
            "QPushButton { background-color: #F0F3F6; color: #17365D; border: 1px solid #D3D9DF; "
            "border-radius: 6px; padding: 5px 12px; font-size: 12px; font-weight: 600; }"
            "QPushButton:hover { background-color: #E6ECF1; }"
        )
        self.bouton_toggle_detail.clicked.connect(self._basculer_detail)
        barre_bas.addWidget(self.bouton_toggle_detail)
        barre_bas.addStretch()

        self.bouton_annuler = QPushButton("↶ Annuler")
        self.bouton_annuler.setObjectName("DangerButton")
        self.bouton_annuler.setEnabled(False)
        self.bouton_annuler.setToolTip("Aucune implantation à annuler.")
        self.bouton_annuler.clicked.connect(self._annuler)
        barre_bas.addWidget(self.bouton_annuler)

        self.bouton_creer = QPushButton("Créer dans Robot")
        self.bouton_creer.setObjectName("PrimaryButton")
        self.bouton_creer.setEnabled(False)
        self.bouton_creer.clicked.connect(self._creer)
        barre_bas.addWidget(self.bouton_creer)
        racine.addLayout(barre_bas)

    def _recharger_cache_robot(self) -> None:
        """Lit en une seule passe les nœuds, barres et panneaux du modèle Robot actif."""
        if not self._robot:
            self._cache_robot = None
            return
        try:
            with measure_operation("IMPLANTATION", "LIRE_NOEUDS"):
                noeuds = self._robot._noeuds()
            with measure_operation("IMPLANTATION", "LIRE_BARRES"):
                barres = self._robot._barres()
            with measure_operation("IMPLANTATION", "LIRE_PANNEAUX"):
                panneaux = robot_voiles._panneaux_existants(self._robot)
            self._cache_robot = {
                "noeuds": noeuds,
                "barres": barres,
                "panneaux": panneaux,
            }
        except Exception as err:  # noqa: BLE001
            log.exception("Mise en cache de l'état Robot impossible")
            self._cache_robot = None
            self.etat_robot.setText(f"Lecture de Robot impossible : {err}")

    def connecter(self) -> None:
        """(Re)lit les étages et les matériaux, en gardant les choix en cours."""
        ancien_etage = self.liste_etages.currentText()
        ancien_materiau = self.liste_materiaux.currentText() or "BETON25"
        try:
            self._robot = self._fabrique()
            self._etages = self._robot.etages()
            materiaux = self._robot.materiaux()
        except Exception as err:  # noqa: BLE001
            log.exception("Connexion à Robot impossible")
            self._robot, self._etages, materiaux = None, [], []
            self._cache_robot = None
            self.etat_robot.setText(f"Robot non connecté : {err}")
        else:
            # Le modèle peut avoir changé dans Robot depuis la dernière connexion.
            self._cache_robot = None
            log.info("Robot connecté. Étages : %s",
                     [(e.nom, e.bas, e.haut, "base" if e.est_base else "") for e in self._etages])
            self.etat_robot.setText(
                "Connecté à Robot." if self._etages
                else "Connecté, mais aucun étage n'est défini dans le modèle."
            )

        self.liste_etages.blockSignals(True)
        self.liste_etages.clear()
        for e in self._etages:
            base = " — étage de base" if e.est_base else ""
            self.liste_etages.addItem(f"{e.nom} : de {e.bas:.2f} à {e.haut:.2f} m{base}")
        self.liste_etages.setCurrentIndex(max(0, self.liste_etages.findText(ancien_etage)))
        self.liste_etages.blockSignals(False)

        self.liste_materiaux.clear()
        self.liste_materiaux.addItems(materiaux)
        self.liste_materiaux.setCurrentIndex(max(0, self.liste_materiaux.findText(ancien_materiau)))
        self._actualiser()

    def _parcourir(self) -> None:
        chemin, _ = QFileDialog.getOpenFileName(self, "Choisir le plan", "", "Plans DWG (*.dwg)")
        if chemin:
            self.charger(chemin)

    def charger(self, chemin: str) -> None:
        """Analyse automatique dès que le fichier est choisi."""
        self.champ_dwg.setText(chemin)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        erreur = None
        try:
            self._progress(15, "Lecture du fichier DWG…")
            log.info("Lecture du DWG : %s", chemin)
            self._plan = lire_plan(chemin)
            self._progress(60, "Analyse des poteaux, voiles et poutres…")
            log.info("Détectés : %s poteaux, %s voiles (%s panneaux)",
                     len(self._plan.poteaux), self._plan.nb_voiles, len(self._plan.voiles))
            for a in self._plan.avertissements:
                log.warning(a)
        except ErreurDwg as err:
            log.exception("Lecture du DWG impossible")
            self._plan, erreur = None, str(err)
            self._progress(-1, "")
        finally:
            QApplication.restoreOverrideCursor()
        self._hauteurs, self._inversions, self._choisie = {}, set(), None
        self._poteau_choisi, self._voile_choisi = None, None
        self._progress(85, "Prédimensionnement des poutres…")
        self._calculer_poutres()
        if erreur is None:
            self._progress(100, "Plan DWG chargé")
            QTimer = __import__("PySide6.QtCore", fromlist=["QTimer"]).QTimer
            QTimer.singleShot(900, lambda: self._progress(-1, ""))
        for r in self._poutres:
            log.info("%s : %s, h=%s cm, travées %s, %s barres, alertes %s", r.nom, r.type, r.h_cm,
                     [round(t.longueur, 2) for t in r.travees], len(r.barres), r.alertes)
        self._actualiser()
        if erreur:
            self.resume.setText(erreur)
            QMessageBox.warning(self, "Lecture du DWG", erreur)

    def _calculer_poutres(self) -> None:
        plan = self._plan
        self._poutres = predim.analyser(plan.poutres, plan.poteaux, plan.voiles,
                                        self._inversions) if plan else []

    def hauteur(self, r) -> int | None:
        """Hauteur retenue : celle saisie, sinon celle proposée."""
        return None if r.h_cm is None else self._hauteurs.get(r.numero, r.h_cm)

    def _remplir_poutres(self) -> None:
        visibles = self._poutres if self.case_poutres.isChecked() else []
        tableau = self.tableau_poutres
        tableau.blockSignals(True)
        tableau.setRowCount(0)
        self._remplir(tableau, [
            (r.nom + (" ⚠" if r.a_verifier else ""), r.type, virgule(r.portee_max), r.b_cm,
             r.h_cm or "—", "", self._libelle_etat(r)) for r in visibles])
        for i, r in enumerate(visibles):
            if r.h_cm is None:
                continue
            saisie = _NoWheelSpinBox()
            saisie.setRange(predim.H_MIN_CM, predim.H_MAX_CM)
            saisie.setSingleStep(5)
            saisie.setKeyboardTracking(True)
            saisie.setAlignment(Qt.AlignmentFlag.AlignCenter)
            saisie.setValue(self.hauteur(r))
            self._colorer(saisie, r, i)
            saisie.valueChanged.connect(lambda v, r=r, w=saisie, row=i: self._saisir_hauteur(r, w, v, row))
            tableau.setCellWidget(i, 5, saisie)
        for i, r in enumerate(visibles):
            if r.numero == self._choisie:
                tableau.selectRow(i)
        tableau.blockSignals(False)
        self._montrer_detail()

    def _libelle_etat(self, r) -> str:
        if r.numero not in self._etat_poutres:
            return "—"
        a_creer, deja = self._etat_poutres[r.numero]
        if not a_creer:
            return "Déjà présente" if deja else "Non créée"
        return "Partielle" if deja else "À créer"

    def _colorer(self, saisie, r, row: int | None = None) -> None:
        insuffisante = saisie.value() < r.h_cm
        if insuffisante:
            saisie.setStyleSheet(
                "QSpinBox { background-color: #FFF0D6; border: 1px solid #EF6C00; "
                "border-radius: 5px; padding: 0px 2px 0px 4px; }"
            )
            tip = f"Hauteur saisie ({saisie.value()} cm) inférieure à la hauteur proposée ({r.h_cm} cm)."
        else:
            saisie.setStyleSheet("")
            tip = f"Hauteur vérifiée (≥ {r.h_cm} cm)."
        saisie.setToolTip(tip)

        # Met à jour en temps réel l'icône d'alerte sur la colonne h prop.
        if row is None:
            for idx in range(self.tableau_poutres.rowCount()):
                if self.tableau_poutres.cellWidget(idx, 5) is saisie:
                    row = idx
                    break
        if row is not None:
            item = self.tableau_poutres.item(row, 4)
            if item is not None:
                if insuffisante:
                    item.setText(f"{r.h_cm} ⚠")
                    item.setForeground(QBrush(QColor("#C65100")))
                else:
                    item.setText(f"{r.h_cm}")
                    item.setForeground(QBrush(QColor("#1B2A3A")))
                item.setToolTip(tip)

    def _saisir_hauteur(self, r, saisie, valeur: int, row: int | None = None) -> None:
        # En cours de frappe, laisse l'utilisateur taper librement mais alerte en temps réel
        self._hauteurs[r.numero] = valeur
        self._colorer(saisie, r, row)
        self._colorer(saisie, r)
        log.info("%s : hauteur saisie %s cm (proposée %s cm)", r.nom, valeur, r.h_cm)
        self._montrer_detail()
        self._dessiner()

    def _choisir_poutre(self) -> None:
        i = self.tableau_poutres.currentRow()
        if 0 <= i < len(self._poutres):
            self._choisie = self._poutres[i].numero
            self._montrer_detail()
            self._dessiner()

    def _basculer_detail(self) -> None:
        self._detail_ouvert = not self._detail_ouvert
        self._montrer_detail()

    def _montrer_detail(self) -> None:
        """Affiche/masque la carte détaillée et met à jour les badges et métriques."""
        poutres_actives = self.case_poutres.isChecked()
        self.bouton_toggle_detail.setVisible(poutres_actives)
        r = next((x for x in self._poutres if x.numero == self._choisie), None) if poutres_actives else None
        suffixe = f" ({r.nom})" if r is not None else ""
        if self._detail_ouvert and poutres_actives:
            self.bouton_toggle_detail.setText(f"▾ Masquer le détail de la poutre{suffixe}")
            self.cadre_detail.setVisible(True)
        else:
            self.bouton_toggle_detail.setText(f"▸ Afficher le détail de la poutre{suffixe}")
            self.cadre_detail.setVisible(False)

        ancien = self.liste_croisements.currentData()
        self.liste_croisements.clear()
        self.schema.montrer(r)
        if r is None:
            self.detail.setText("Détail de la poutre")
            self.badge_type.setVisible(False)
            self.badge_appuis.setVisible(False)
            self.chip_b.setVisible(False)
            self.chip_h.setVisible(False)
            self.chip_l.setVisible(False)
            self.note.setText("Cliquez sur une poutre du tableau pour afficher son schéma.")
            self.note.setToolTip("")
            self.note.setVisible(True)
        else:
            self.detail.setText(f"Détail de la poutre — {r.nom}")
            self.badge_type.setText(r.type or "—")
            self.badge_type.setVisible(True)
            nb_appuis = len(r.appuis)
            self.badge_appuis.setText(f"{nb_appuis} appui{'s' if nb_appuis > 1 else ''}")
            self.badge_appuis.setVisible(True)
            self.chip_b.setText(f"b = {r.b_cm} cm")
            self.chip_h.setText(f"h prop. = {self.hauteur(r) or '—'} cm")
            self.chip_l.setText(f"L max = {virgule(r.portee_max or r.longueur)} m")
            self.chip_b.setVisible(True)
            self.chip_h.setVisible(True)
            self.chip_l.setVisible(True)

            # Les croisements à vérifier d'abord
            for c in sorted(r.croisements, key=lambda c: not c.a_verifier):
                porteuse, portee = (c.autre, r.numero) if c.portee_par else (r.numero, c.autre)
                alerte = "  ⚠ à vérifier" if c.a_verifier else ""
                self.liste_croisements.addItem(f"B{porteuse} porte B{portee}{alerte}", (r.numero, c.autre))
            rang = next((i for i in range(self.liste_croisements.count())
                         if ancien and tuple(self.liste_croisements.itemData(i)) == tuple(ancien)), 0)
            self.liste_croisements.setCurrentIndex(rang)
            if r.alertes:
                self.note.setText("⚠ " + "  ·  ".join(r.alertes))
                self.note.setToolTip("\n".join(r.alertes))
                self.note.setVisible(True)
            else:
                self.note.setText("")
                self.note.setToolTip("")
                self.note.setVisible(False)
        a_des_croisements = self.liste_croisements.count() > 0
        if not a_des_croisements:
            self.liste_croisements.addItem("Aucun croisement")
        self.liste_croisements.setEnabled(a_des_croisements)
        self.bouton_inverser.setEnabled(a_des_croisements)

    def _inverser_choisi(self) -> None:
        paire = self.liste_croisements.currentData()
        if paire:
            self.inverser(*paire)

    def inverser(self, a: int, b: int) -> None:
        self._inversions ^= {frozenset((a, b))}
        log.info("Croisement B%s / B%s inversé", a, b)
        self._calculer_poutres()
        self._actualiser()

    def _choisir_poteau(self) -> None:
        i = self.tableau.currentRow()
        poteaux, _ = self._selection()
        self._poteau_choisi = poteaux[i].numero if 0 <= i < len(poteaux) else None
        self._dessiner()

    def _choisir_voile(self) -> None:
        i = self.tableau_voiles.currentRow()
        _, voiles = self._selection()
        self._voile_choisi = voiles[i].nom if 0 <= i < len(voiles) else None
        self._dessiner()

    def _dessiner(self) -> None:
        poteaux, voiles = self._selection()
        onglet = self.onglets.currentWidget()
        poutre_active = self._choisie if onglet is self.page_poutres else None
        poteau_actif = self._poteau_choisi if onglet is self.tableau else None
        voile_actif = self._voile_choisi if onglet is self.tableau_voiles else None
        self.vue.dessiner(
            poteaux,
            self._presents,
            voiles,
            self._voiles_presents,
            self._poutres if self.case_poutres.isChecked() else (),
            choisie=poutre_active,
            poteau_choisi=poteau_actif,
            voile_choisi=voile_actif,
            numeros=True,
        )

    def _etage(self):
        i = self.liste_etages.currentIndex()
        return self._etages[i] if 0 <= i < len(self._etages) else None

    def _selection(self):
        """Éléments du plan cochés par l'utilisateur."""
        if not self._plan:
            return (), ()
        return (self._plan.poteaux if self.case_poteaux.isChecked() else (),
                self._plan.voiles if self.case_voiles.isChecked() else ())

    def _remplir(self, tableau, lignes) -> None:
        tableau.setRowCount(len(lignes))
        for i, valeurs in enumerate(lignes):
            for j, valeur in enumerate(valeurs):
                tableau.setItem(i, j, QTableWidgetItem(str(valeur)))

    @timed_operation("IMPLANTATION", "ACTUALISER")
    def _actualiser(self, *_) -> None:
        poteaux, voiles = self._selection()
        etage = self._etage()
        self._presents, self._voiles_presents = set(), set()
        alerte_voiles = None
        if self._robot and etage and self._plan is not None:
            if self._cache_robot is None:
                self._recharger_cache_robot()
            cache = self._cache_robot
            if cache is not None:
                try:
                    if poteaux:
                        with measure_operation("IMPLANTATION", "DOUBLONS_POTEAUX"):
                            self._presents = self._robot.deja_presents(
                                poteaux, etage, noeuds=cache["noeuds"], barres=cache["barres"]
                            )
                except Exception as err:  # noqa: BLE001
                    log.exception("Lecture des poteaux existants impossible")
                    self.etat_robot.setText(f"Lecture de Robot impossible : {err}")
                    etage = None
                if etage and voiles:
                    try:
                        with measure_operation("IMPLANTATION", "DOUBLONS_VOILES"):
                            self._voiles_presents = robot_voiles.deja_presents(
                                self._robot, voiles, etage, panneaux=cache["panneaux"]
                            )
                    except Exception as err:  # noqa: BLE001
                        log.exception("Lecture des voiles existants impossible")
                        alerte_voiles = f"Doublons de voiles non vérifiables ({err})."
            else:
                etage = None
        pret = bool(self._robot and etage)
        n_poteaux = len(poteaux) - len(self._presents) if pret else 0
        n_voiles = len(voiles) - len(self._voiles_presents) if pret else 0

        poutres = self._poutres if self.case_poutres.isChecked() else []
        dalles = self._plan.dalles if (self._plan and self.case_dalles.isChecked()) else ()
        self._etat_poutres = {}
        if self._robot and etage and poutres and self._cache_robot is not None:
            try:
                with measure_operation("IMPLANTATION", "DOUBLONS_POUTRES"):
                    self._etat_poutres = robot_poutres.etat(
                        self._robot,
                        poutres,
                        self._plan.poteaux,
                        etage,
                        noeuds=self._cache_robot["noeuds"],
                        existantes=self._cache_robot["barres"],
                    )
            except Exception as err:  # noqa: BLE001
                log.exception("Lecture des poutres existantes impossible")
                self.etat_robot.setText(f"Lecture de Robot impossible : {err}")
        n_poutres = sum(1 for a_creer, _ in self._etat_poutres.values() if a_creer)

        def etat(present):
            return "—" if not etage else ("Déjà présent" if present else "À créer")

        self._remplir(self.tableau, [
            (f"P{p.numero}", f"{p.x:.3f}", f"{p.y:.3f}", p.section, f"{p.angle:.1f}",
             etat(p.numero in self._presents)) for p in poteaux])
        self._remplir(self.tableau_voiles, [
            (v.nom, v.e_cm, f"{v.longueur:.2f}", etat(v.nom in self._voiles_presents))
            for v in voiles])
        self._remplir_poutres()
        self._dessiner()

        if self._plan is None:
            self.resume.setText("Choisissez un fichier DWG.")
            self.resume.setToolTip("")
        else:
            comptes = []
            if poteaux:
                comptes.append(f"{len(poteaux)} poteaux")
            if voiles:
                comptes.append(f"{self._plan.nb_voiles} voiles")
            if self._poutres and self.case_poutres.isChecked():
                comptes.append(f"{len(self._poutres)} poutres")
            if dalles:
                comptes.append(f"{len(dalles)} dalle(s)")
            alertes = list(self._plan.avertissements) + ([alerte_voiles] if alerte_voiles else [])
            texte = " · ".join(comptes) or "Aucun élément sélectionné."
            if alertes:
                texte += f"   ⚠ {len(alertes)}"
            self.resume.setText(f"<b>{texte}</b>")
            self.resume.setToolTip("\n".join(alertes))

        n_dalles = len(dalles) if pret else 0
        parties = ([f"{n_poteaux} poteaux"] if n_poteaux else []) + (
            [f"{n_voiles} panneaux de voile"] if n_voiles else []) + (
            [f"{n_poutres} poutres"] if n_poutres else []) + (
            [f"{n_dalles} dalles"] if n_dalles else [])
        self.bouton_creer.setText("Créer les éléments")
        self.bouton_creer.setEnabled(bool(parties) and bool(self.liste_materiaux.currentText()))

    def _creer(self) -> None:
        choisi = self._etage()
        materiau = self.liste_materiaux.currentText()
        if not (self._plan and self._robot and choisi):
            return
        # Le modèle a pu changer depuis l'ouverture : on relit avant de confirmer
        self.connecter()
        etage = self._etage()
        if not self._robot or etage != choisi or materiau != self.liste_materiaux.currentText():
            QMessageBox.warning(self, "Modèle modifié", "Vérifiez le niveau et le matériau, puis relancez.")
            return
        if not self.bouton_creer.isEnabled():
            return
        reponse = QMessageBox.question(
            self, "Confirmer",
            f"{self.bouton_creer.text()} en {materiau}, de {etage.haut:.2f} à {etage.bas:.2f} m "
            f"({etage.nom}) ?")
        if reponse != QMessageBox.StandardButton.Yes:
            return

        poteaux, voiles = self._selection()
        poutres = self._poutres if self.case_poutres.isChecked() else []
        dalles = self._plan.dalles if self.case_dalles.isChecked() else ()
        ep_dalle = self.spin_ep_dalle.value()
        hauteurs = {r.numero: self.hauteur(r) for r in poutres}
        log.info("Poutres demandées : %s, hauteurs %s", len(poutres), hauteurs)
        log.info("Création demandée : %s poteaux, %s voiles, %s dalles (%s cm), %s (%.2f -> %.2f m, base=%s), %s",
                 len(poteaux), len(voiles), len(dalles), ep_dalle, etage.nom, etage.haut, etage.bas, etage.est_base, materiau)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._progress(15, f"Création des poteaux ({len(poteaux)}) dans Robot…")
            bilan = self._robot.creer(poteaux, etage, materiau)
            if voiles:
                self._progress(45, f"Création des voiles ({len(voiles)}) dans Robot…")
                robot_voiles.creer(self._robot, voiles, etage, materiau, bilan)
            if poutres:
                self._progress(70, f"Création des poutres ({len(poutres)}) dans Robot…")
                robot_poutres.creer(self._robot, poutres, hauteurs, self._plan.poteaux,
                                    etage, materiau, bilan)
            if dalles:
                self._progress(88, f"Création des dalles ({len(dalles)}) dans Robot…")
                robot_dalles.creer(self._robot, dalles, etage, materiau, bilan, epaisseur_cm=ep_dalle)
        except Exception as err:  # noqa: BLE001
            log.exception("Création interrompue")
            QApplication.restoreOverrideCursor()
            self._progress(-1, "")
            QMessageBox.critical(self, "Échec", f"{err}\nVérifiez le modèle avant de relancer.")
            return
        QApplication.restoreOverrideCursor()
        log.info("Bilan : %s", bilan)
        if bilan.barres_ids or bilan.voiles_ids or bilan.dalles_ids:
            label = (
                f"{etage.nom} — {bilan.crees} poteau(x), "
                f"{bilan.voiles_crees} voile(s), {bilan.barres_creees} barre(s) de poutre, "
                f"{bilan.dalles_crees} dalle(s)"
            )
            self._historique.append(
                {
                    "label": label,
                    "etage_nom": etage.nom,
                    "barres_ids": list(bilan.barres_ids),
                    "voiles_ids": list(bilan.voiles_ids),
                    "dalles_ids": list(bilan.dalles_ids),
                    "noeuds_ids": list(dict.fromkeys(bilan.noeuds_ids)),
                }
            )
            self._maj_bouton_annuler()
        self._progress(95, "Actualisation de l'aperçu…")
        self._recharger_cache_robot()
        self._actualiser()
        self._progress(100, "Importation terminée")
        QTimer = __import__("PySide6.QtCore", fromlist=["QTimer"]).QTimer
        QTimer.singleShot(1200, lambda: self._progress(-1, ""))
        texte = (f"Poteaux créés : {bilan.crees} (déjà présents : {bilan.ignores})\n"
                 f"Panneaux de voile créés : {bilan.voiles_crees} (déjà présents : {bilan.voiles_ignores})\n"
                 f"Poutres créées : {bilan.poutres_creees} en {bilan.barres_creees} barres "
                 f"(barres déjà présentes : {bilan.barres_ignorees})\n"
                 f"Dalles créées : {bilan.dalles_crees} (déjà présentes : {bilan.dalles_ignores})\n"
                 f"Appuis ponctuels : {bilan.appuis} — linéaires : {bilan.appuis_lineaires}")
        for titre, messages in (("Avertissements", bilan.avertissements), ("Erreurs", bilan.erreurs)):
            if messages:
                texte += f"\n\n{titre} :\n" + "\n".join(messages[:10])
        QMessageBox.information(self, "Bilan", texte)

    def _maj_bouton_annuler(self) -> None:
        if self._historique and self._robot is not None:
            dernier = self._historique[-1]
            self.bouton_annuler.setEnabled(True)
            self.bouton_annuler.setToolTip(
                f"Annuler la dernière implantation : {dernier['label']}"
            )
        else:
            self.bouton_annuler.setEnabled(False)
            self.bouton_annuler.setToolTip("Aucune implantation à annuler.")

    def _annuler(self) -> None:
        if not self._historique or not self._robot:
            self._maj_bouton_annuler()
            return
        lot = self._historique[-1]
        reponse = QMessageBox.question(
            self,
            "Annuler l'implantation",
            f"Annuler le dernier lot d'implantation ?\n\n{lot['label']}\n\n"
            "Les barres, panneaux et nœuds créés par ce lot seront supprimés dans Robot.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reponse != QMessageBox.StandardButton.Yes:
            return

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._progress(None, "Annulation de l'implantation…")
        try:
            nb_barres, nb_voiles, nb_noeuds, erreurs = self._robot.annuler_lot(lot)
        except Exception as err:  # noqa: BLE001
            log.exception("Annulation interrompue")
            QApplication.restoreOverrideCursor()
            self._progress(-1, "")
            QMessageBox.critical(self, "Échec", f"Annulation impossible : {err}")
            return
        QApplication.restoreOverrideCursor()

        self._historique.pop()
        self._maj_bouton_annuler()
        self._recharger_cache_robot()
        self._actualiser()
        self._progress(100, "Implantation annulée")
        QTimer = __import__("PySide6.QtCore", fromlist=["QTimer"]).QTimer
        QTimer.singleShot(1000, lambda: self._progress(-1, ""))

        resume = (
            f"Lot annulé : {lot['label']}\n\n"
            f"Barres supprimées : {nb_barres}\n"
            f"Voiles supprimés : {nb_voiles}\n"
            f"Nœuds supprimés : {nb_noeuds}"
        )
        if erreurs:
            resume += f"\n\nErreurs ({len(erreurs)}) :\n" + "\n".join(erreurs[:10])
            QMessageBox.warning(self, "Annulation partielle", resume)
        else:
            QMessageBox.information(self, "Implantation annulée", resume)


if __name__ == "__main__":
    demarrer()
    application = QApplication(sys.argv)
    fenetre = Fenetre()
    fenetre.show()
    sys.exit(application.exec())
