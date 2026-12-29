# Guide d’utilisation — KAJIZMO - RSA

> Guide détaillé pas à pas de toutes les fonctionnalités disponibles dans **KAJIZMO - RSA `v1.2.0`** et ses 4 extensions.
>
> Retour à la page principale : [README](../README.md) · Contraintes techniques : [ROBOTOM_LIMITATIONS](ROBOTOM_LIMITATIONS.md)

---

## Sommaire

1. [Démarrage, connexion et barre d’état](#1-démarrage-connexion-et-barre-détat)
2. [Menu `⋮` (préférences, extensions, journaux, à propos)](#2-menu--préférences-extensions-journaux-à-propos)
3. [Onglet 1 — Implantation des éléments (`v0.4.0`)](#3-onglet-1--implantation-des-éléments-v040)
4. [Onglet 2 — Combinaisons de charges (`v1.0.1`)](#4-onglet-2--combinaisons-de-charges-v101)
5. [Onglet 3 — Prédim. poutres (`v1.2.0`)](#5-onglet-3--prédim-poutres-v120)
6. [Onglet 4 — Prédim. poteaux (`v1.1.0`)](#6-onglet-4--prédim-poteaux-v110)
7. [Calcul global et jauge de chargement](#7-calcul-global-et-jauge-de-chargement)
8. [Bonnes pratiques et dépannage](#8-bonnes-pratiques-et-dépannage)

---

## 1. Démarrage, connexion et barre d’état

### Ouvrir l’application
1. Ouvrez **Autodesk Robot Structural Analysis Professional 2026** avec **une seule instance** et votre projet (`.rtd`) chargé. *(Travaillez de préférence sur une copie.)*
2. Double-cliquez sur **`KAJIZMO-RSA.exe`** (version standalone dans `build\KAJIZMO - RSA\`) ou lancez `pythonw.exe main.py`.
3. Un **écran de démarrage** affiche le logo **K** et l’avancement du chargement des journaux, du noyau et des extensions.

### Barre de session (en haut)
| Bouton | Action |
|---|---|
| **`Connecter`** | Établit la connexion COM STA unique avec l’instance Robot ouverte et lit le projet, la norme active, les cas de charges, les niveaux et les matériaux. |
| **`Rafraîchir`** | Relit toutes les données du projet actif et actualise chaque extension chargée (avec progression `%` dans la jauge). |
| **`Déconnecter`** | Ferme proprement la session sans fermer Autodesk Robot. |
| **`Calculer`** | Lance le calcul de la structure dans Robot (`CalcEngine.Calculate()`) et met à jour l’indicateur d’état. |

### Barre d’état (en bas, pastilles à position fixe)
Une ligne supérieure de `2 px` change de couleur selon l’état : **vermillon** (déconnecté) ou **vert** (connecté).
- **Pastille gauche** : `○ DÉCONNECTÉ` (rouge clair) ou `● CONNECTÉ` (vert clair), suivie du **nom du projet actif**.
- **Pastille calcul** : `● Modèle calculé` (vert) ou `● Non calculé` (vermillon).
- **Pastille préférences `.cov`** : `✓ Préf. conformes` (vert) ou `⚠ Paramètres différents` (vermillon — **cliquable** pour ouvrir directement *Préférences du projet*).

---

## 2. Menu `⋮` (préférences, extensions, journaux, à propos)

Accessible en haut à droite de la fenêtre principale :

### Préférences du projet (profil `.cov`)
Permet de vérifier et d’harmoniser les préférences du modèle Robot actif par rapport à un **profil `.cov` mémorisé en interne** (`config/active_profile.cov`).
- **Nom du profil actif** affiché en haut à gauche.
- **Tableau de comparaison** : `Paramètre` · `Projet actif` · `Profil par défaut` · `Statut` (`Conforme`, `Différent`, `Non exposé`).
- **`Changer le .cov…`** : sélectionne un fichier `.cov` externe, vérifie sa validité et le **copie en interne**. Le fichier d’origine peut ensuite être déplacé ou supprimé sans casser l’application.
- **`Revenir au défaut`** : restaure le profil embarqué (`default_profile.cov`).
- **`Appliquer au projet`** *(disponible quand connecté)* : applique les paramètres supportés par RobotOM (norme de combinaisons, norme BA, norme sismique, base matériaux) après confirmation, puis relit immédiatement les valeurs pour vérifier la conformité.

> Certaines options fines du `.cov` (maillage détaillé, unités non exposées par RobotOM 26.0) restent gérées directement dans Robot et sont signalées honnêtement comme **`Non exposé`**.

### Extensions
- Affiche le compteur (**actives / désactivées / en erreur**).
- Liste pour chaque extension : `Ordre`, `Onglet`, `Dossier / Description`, `Version`, `État`.
- **`Ouvrir le dossier extensions/`** : ouvre directement le dossier dans l’Explorateur Windows pour ajouter, désactiver (`_préfixe` ou `"enabled": false` dans `extension.json`) ou retirer un module.

### Rapports & Journaux
- **Historique des rapports** : consultation en lecture seule des rapports `.txt` générés (avec bouton `Rafraîchir`).
- **Journaux d’exécution** : sélecteur de fichier (**`application.log`**, **`errors.log`**, **`implantation.log`**) et filtre par niveau (`TOUS`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`).
- **`Ouvrir dossier`** : ouvre le répertoire `logs/`.

### À propos
Affiche la version du noyau (`1.2.0`), l’environnement (`Python`, `PySide6`, `ezdxf`, `RobotOM 26.0`), le système d’exploitation, la liste des extensions actives et la signature **`© 2026 Riana Stellia`**.

---

## 3. Onglet 1 — Implantation des éléments (`v0.4.0`)

Permet de lire un plan **DWG** exporté (ex. depuis Revit/AutoCAD), de prédimensionner les poutres, de visualiser l’implantation et de créer les éléments dans Robot.

### Barre de configuration (une seule ligne)
- **`DWG` + `Parcourir…`** : sélectionne un fichier `.dwg` sur le disque. L’analyse démarre automatiquement (avec jauge de progression `%`).
- **`Niveau`** : liste déroulante des étages lus dans Robot (avec indication de la cote basse, haute et de l’étage de base).
- **`Matériau`** : liste déroulante des matériaux disponibles dans Robot (les bétons sont placés en tête).

### Filtre des éléments
Cases à cocher **`Poteaux`**, **`Voiles`**, **`Poutres`** : contrôlent simultanément l’aperçu, les tableaux et ce qui sera créé dans Robot. Un résumé affiche les quantités détectées (et le nombre d’alertes éventuelles en infobulle).

### Tableaux (`Poteaux`, `Voiles`, `Poutres`)
Chaque tableau commence par une colonne **`ID`** uniformisée :
- **Poteaux** : `P1`, `P2`, `P3`… — coordonnées `X (m)`, `Y (m)`, section `B×H (cm)`, `Angle (°)`, `État`.
- **Voiles** : `V1`, `V2`, `V3`… — `Épaisseur (cm)`, `Longueur (m)`, `État`.
- **Poutres** : `B1`, `B2`, `B3`… — `Type`, `L max (m)`, `b (cm)`, `h prop. (cm)`, **`h (cm)`**, `État`.

> Les éléments déjà présents à la même position dans Robot sont reconnus (en gris sur le plan) et **ignorés** à la création.

### Visualisation graphique 2D (à droite)
- Affiche en permanence **tous les IDs** (`P#`, `V#`, `B#`), quel que soit l’onglet actif (`Poteaux`, `Voiles` ou `Poutres`).
- Cliquer sur une ligne dans **n’importe quel tableau** (poteaux, voiles ou poutres) met l’élément correspondant en **orange** sur le plan avec son étiquette agrandie (et, pour une poutre, ses points d’appuis pleins et raccords vides).

### Ajustement de la hauteur des poutres (`h (cm)`)
- Modifiable via les **flèches haut/bas du spinbox** (pas de `5 cm`) ou par **saisie au clavier**.
- La **molette de la souris est désactivée** sur les spinboxes pour éviter toute modification accidentelle lors du défilement du tableau.
- **Vérification en temps réel** : si la hauteur saisie est inférieure à `h prop.`, une icône **`⚠`** apparaît immédiatement sur la colonne **`h prop.`** (et le champ passe en ambre avec une infobulle). **La création reste autorisée** afin de laisser le choix à l’ingénieur.

### Panneau *Détail de la poutre* (masqué par défaut)
Cliquez sur **`▸ Afficher le détail de la poutre`** (en bas à gauche) pour déplier la fiche complète de la poutre sélectionnée :
- Badges (`Type`, nombre d’appuis) et métriques (`b`, `h prop.`, `L max`).
- Schéma d’élévation avec longueurs de travées et triangles d’appuis (`▲`).
- Sélecteur **`Croisement`** + bouton **`Inverser`** (inverse la poutre porteuse et la poutre portée).
- Bandeau d’alerte ambre si la géométrie nécessite une vérification.

### Création dans Robot
Cliquez sur **`Créer les éléments`** :
1. L’application relit le modèle pour vérifier que le niveau et le matériau sont toujours valides.
2. Une confirmation rappelle le matériau, le niveau et les cotes (`haut → bas`).
3. La jauge `%` suit l’avancement (`poteaux` → `voiles` → `poutres` → actualisation).
4. Un bilan final indique le nombre d’éléments créés, ignorés, et les appuis posés.

### Calques DWG attendus
- **Voiles** : `Axe_voile` (axes) et `Murs` (faces pour l’épaisseur).
- **Poutres** : `Axe_poutre` (axes) et `Ossature` (faces pour la largeur).

---

## 4. Onglet 2 — Combinaisons de charges (`v1.0.1`)

### Sous-onglet `ELU/ELS`
- Liste tous les cas de charges actifs du projet (hors combinaisons).
- Boutons rapides de sélection : `Tout sélectionner`, `Vider`, `Permanentes`, `Exploitation`.
- Bouton **`Créer les combinaisons`** : génère les combinaisons **ELU** et **ELS** avec rapports JSON/TXT enregistrés dans `logs/reports/`.
- Si le modèle contient déjà des combinaisons ELU/ELS, une **bannière** s’affiche pour proposer leur remplacement sécurisé (suppression vérifiée par `(Number, UniqueId)`).

### Sous-onglet `Personnalisée`
- Saisissez le **Nom**, choisissez le **Type** (`ELU`, `ELS`, `ACC`, `SIS`) et la **Nature** (`Permanente`, `Exploitation`, `Vent`, `Neige`).
- Cochez les cas de charges à inclure et ajustez les **Coefficients** directement dans le tableau.
- Cliquez sur **`Créer dans Robot`**.

---

## 5. Onglet 3 — Prédim. poutres (`v1.2.0`)

Permet d’analyser et de réaffecter les sections des poutres **d’un modèle Robot déjà existant** (même sans fichier DWG).
- Regroupe les barres horizontales colinéaires en files continues.
- Détecte les appuis via les **appuis nodaux**, les **poteaux / autres barres** et les **voiles verticaux** (panneaux Robot verticaux — les dalles horizontales sont ignorées).
- Classe chaque file (`Porte-à-faux L/10`, `Isostatique L/15`, `Continue L_max/20`, `Continue avec porte-à-faux`).
- Vérifie les sections saisies (multiples de `5 cm`, `b ≥ 15 cm`, `20 ≤ h ≤ 150 cm`, `h ≥ h_min`) et réaffecte les étiquettes de sections dans Robot.
- Alimente la **jauge de chargement globale `%`**.

---

## 6. Onglet 4 — Prédim. poteaux (`v1.1.0`)

Permet de prédimensionner les poteaux béton armé à partir des résultats de calcul Robot.
- Extrait les poteaux par niveau et leurs efforts normaux ELU (`N_u`).
- Calcule la section minimale requise et propose des dimensions carrées/rectangulaires normalisées (multiples de `5 cm`).
- Permet de vérifier et de réaffecter les nouvelles sections dans Robot.
- Alimente la **jauge de chargement globale `%`**.

---

## 7. Calcul global et jauge de chargement

- La **jauge de chargement** située juste au-dessus de la barre d’état (hauteur fixe, aucun déplacement d’interface) affiche la progression pour :
  - la **connexion** et le **rafraîchissement**,
  - le **calcul Robot** (mode indéterminé pendant `Calculate()`),
  - l’**import DWG** et la **création dans Robot**,
  - l’extraction dans **Prédim. poutres** et **Prédim. poteaux**.

---

## 8. Bonnes pratiques et dépannage

- **Toujours travailler sur une copie** du modèle `.rtd` avant une implantation ou une réaffectation de masse.
- **« Il faut exactement une instance de Robot ouverte »** : fermez les instances supplémentaires de `robot.exe` ou ouvrez un seul projet Robot avant de cliquer sur `Connecter`.
- **Erreur de lecture DWG / `libredwg` manquant** : vérifiez que les fichiers `dwg2dxf.exe` et DLL de LibreDWG se trouvent bien dans `extensions/implantation_elements/libredwg/`.
- **Consulter un problème précis** : ouvrez **`⋮ → Rapports & Journaux`**, sélectionnez le fichier concerné (`application.log`, `errors.log` ou `implantation.log`) et filtrez sur `ERROR`.
- **Revenir au état calculé après modification** : toute création ou réaffectation d’élément invalide les résultats Robot ; la pastille passe à `● Non calculé`. Cliquez sur **`Calculer`** en haut à droite pour relancer le calcul.
