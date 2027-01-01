# Mesure des performances

Les journaux de session dans `logs/sessions/` contiennent les durées en millisecondes. Les étapes terminées figurent aussi dans `logs/application.log`. Les débuts sont enregistrés au niveau DEBUG dans le journal de session.

Depuis la racine du projet, cette commande classe les étapes de la dernière session par durée cumulée.

```powershell
python -m kajizmo_core.infrastructure.performance_report
```

Si le paquet n’est pas installé, définir le chemin des sources avant la commande.

```powershell
$env:PYTHONPATH = "src"
python -m kajizmo_core.infrastructure.performance_report
```

On peut aussi fournir un ou plusieurs chemins de journaux après le nom du module. La synthèse affiche le nombre d’appels, les erreurs, le temps cumulé, le 95e percentile et le maximum. Les durées des étapes parentes incluent celles de leurs enfants. Il faut donc éviter de les additionner pour estimer le temps total écoulé.

Les champs `operation_id` et `parent_id` permettent de suivre les étapes imbriquées. `slow=true` signale une étape d’au moins une seconde. Au démarrage, `WINDOW_SHOWN` mesure le délai jusqu’à l’appel d’affichage de la fenêtre et `SPLASH_CLOSED` inclut le délai programmé de fermeture de l’écran de démarrage.

Pour comparer deux versions, répéter les mêmes opérations sur un modèle comparable et examiner les étapes les plus longues ainsi que les maxima. Les mesures sont synchrones et incluent les attentes de Robot.
