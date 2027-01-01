# KAJIZMO-RSA : erreurs et points à corriger

Analyse du 30/12/2026. Aucun fichier de l’application n’a été modifié.

**Limites de l’analyse :** les 16 tests passent avec les modules Windows simulés. Rien n’a été testé dans Robot, sur un vrai DWG, ni avec l’exécutable.

| N° | Problème | Gravité |
|----|----------|---------|
| 1 | Poutres porteuses sous-dimensionnées | **Critique** |
| 2 | Annulation d’import incomplète après une erreur | Importante |
| 3 | Travail non commité dans Git | Importante |
| 4 | Coefficient 0,85 appliqué deux fois (poteaux) | À vérifier |
| 5 | Effort de traction remplacé par zéro (poteaux) | À vérifier |
| 6 | Avertissements d’affectation à l’étage | Mineure |
| 7 | Documentation en retard | Mineure |
| 8 | Remarques d’analyse statique | Mineure |

## 1. Poutres porteuses sous-dimensionnées (critique)

**Fichier :** `extensions/predim_poutres/predim_poutre.py`, fonction `_est_noeud_lie` (ligne 149)

Tout élément extérieur à la file raccordé à un nœud est compté comme un appui, y compris une poutre secondaire **portée**.

Exemple reproduit avec une poutre de 8 m :

| Cas | Typologie trouvée | h proposé |
|-----|-------------------|-----------|
| Sans poutre secondaire | Isostatique (8 m) | 55 cm |
| Avec une secondaire à mi-portée | Continue (4 + 4 m) | **20 cm** |

**Correction proposée :** ne retenir comme appuis que les appuis nodaux, les poteaux, les voiles et les poutres réellement porteuses. Ajouter un test sur ce cas.

## 2. Annulation d’import incomplète

**Fichier :** `extensions/import_revit/import_tab.py`, fonction `_on_import` (lignes 396 à 424)

Le lot d’un niveau n’est ajouté à l’historique que si tout le niveau réussit. Si une exception survient au milieu, les éléments déjà créés restent dans Robot et le bouton d’annulation ne peut pas les supprimer.

**Correction proposée :** enregistrer le lot dans un bloc `finally`, à partir de tout ce qui a été créé.

## 3. Travail non commité

Fichiers non suivis par Git :

- `extensions/implantation_elements/robot_dalles.py`
- `extensions/import_revit/`
- `tests/test_implantation_etages.py`
- `tests/test_import_revit.py`

Plusieurs fichiers suivis sont aussi modifiés, notamment dans `extensions/implantation_elements/`.

**Correction proposée :** faire un commit avant toute modification.

## 4. Coefficient 0,85 appliqué deux fois (à vérifier)

**Fichier :** `extensions/predim_poteaux/predim_poteau.py` (lignes 66 et 108 à 110)

Le 0,85 figure dans `alpha` et de nouveau dans `fbu`. La section réduite `Br` est surestimée d’environ 18 %, et les aciers sont négligés. Le résultat va dans le sens de la sécurité.

**À faire :** confirmer si cette marge est voulue. Sinon, appliquer `Br = Nu / (alpha × fc28 / (0,9 × γb))`, en décidant aussi comment traiter la part des aciers.

## 5. Traction masquée (à vérifier)

**Fichier :** `extensions/predim_poteaux/poteau_service.py` (ligne 81)

`max(0.0, n_u)` transforme une traction en effort nul, sans avertissement. Le contrôle prévu dans `calculer_predim_poteau` pour un effort négatif n’est donc jamais atteint par ce chemin.

**Correction proposée :** signaler le poteau en traction à l’utilisateur.

## 6. Avertissements dans les journaux

`logs/implantation.log` (30/12, vers 13 h 57) contient trois fois : « Affectation à l’étage 'Etage 1' impossible (Create.RemoveOne) ». Les affectations à cet étage réussissent plus tard dans le journal. La cause n’a pas été recherchée.

## 7. Documentation en retard

`docs/GUIDE_UTILISATION.md` décrit 4 extensions au lieu de 6 (« Import Revit » et « Vérification du modèle » manquent) et indique des versions dépassées.

## 8. Analyse statique (9 remarques)

| Type | Nombre | Fichiers |
|------|--------|----------|
| Imports inutilisés | 4 | `implantation_elements/interface.py`, `dialogs.py`, `main_window.py` |
| `zip()` sans `strict=` | 4 | `predim.py`, `robot_voiles.py` |
| Fonction utilisant une variable de boucle | 1 | `predim_poutre.py` (sans effet ici) |

## Ordre de correction conseillé

1. Commit de l’état actuel.
2. Règle des appuis des poutres (n° 1), avec son test.
3. Annulation d’import (n° 2).
4. Vérification des hypothèses sur les poteaux (n° 4 et 5).
5. Documentation et nettoyage.
