# Limitations techniques connues — RobotOM 26.0

1. **`GetActiveObject("Robot.Application")` échoue** (`0x800401E3`) dans cet environnement : la connexion utilise `win32com.client.Dispatch("Robot.Application")` après vérification du nombre de processus `robot.EXE`.
2. **Thread COM STA unique obligatoire** : aucun appel RobotOM ne doit être exécuté depuis plusieurs threads ou un `QThread` sans architecture dédiée validée.
3. **Getter `CodeCmbEngine.Params.GenType` non fiable** : ne distingue pas la valeur `3` (`I_CCGT_MANUAL`). L'application ne réécrit donc jamais la valeur observée et signale honnêtement `partial_gentype_unverifiable`.
4. **Suppression non atomique** : RobotOM n'expose pas de suppression conditionnée atomiquement par `(Number, UniqueId)`. Une réutilisation concurrente de `Number` entre `GetUniqueId` et `Delete` ne peut être strictement exclue.
5. **Absence de transaction atomique garantie** : `BeginMultiOperation` / `EndMultiOperation` ne garantissent pas un rollback transactionnel en cas d'échec de `Generate()`.
6. **Absence de marqueur d'origine natif** : RobotOM ne distingue pas de manière fiable toutes les combinaisons `Type=1` manuelles des combinaisons générées. La traçabilité applicative repose sur `(Number, UniqueId)` (`UniqueId` de type `I4` / `int`).
7. **`ActiveCases.IsSelected` ignoré en mode MANUAL** : le filtrage natif s'effectue via `Relations` lorsqu'il est compatible avec la partition des groupes existants.
8. **`CaseFactors.New` permissif** : accepte les doublons, les cas inexistants (stockés en `CaseNumber=0`) et ignore silencieusement `0.0`. Les validations applicatives et la relecture post-création sont donc obligatoires.
9. **`Cases.FreeNumber` ne décroît pas** automatiquement après suppression.
10. **`Group.CaseCount` incohérent** : `inspect_group_partition()` s'appuie donc sur `ActiveCases`.
