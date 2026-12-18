# Plan sur 2 jours (cochez au fur et à mesure)

Règle d'or : si vous êtes en retard, coupez le MCP et l'interface, **jamais l'évaluation**.

## Jour 1 — ML + agents
### Matin (≈4 h) — CRISP-DM
- [ ] `make setup data` (vérifier que les 2 fichiers se téléchargent)
- [ ] `make test` : les 5 tests du superviseur doivent déjà passer
- [ ] `features.explore` : chiffres du jeu de données → README
- [ ] `features.build_event_count_matrix`
- [ ] `train.py` : IsolationForest vs RandomForest dans MLflow, garder le meilleur F1
- [ ] Sauvegarder `models/detector.joblib` + remplir le tableau du README

### Après-midi (≈4 h) — agents
- [ ] `RunbookRetriever.index/search` (comme chez IT Strategix)
- [ ] `detector_node`, `diagnostic_node`, `action_node`
- [ ] `make api` puis un POST /incident qui traverse les 4 agents

## Jour 2 — garde-fous + évaluation
### Matin
- [ ] Superviseur : exécuter les actions « executed » + écrire la trace JSONL
- [ ] `run_eval.py` : `load_logs`, `apply_fault`, `check`
- [ ] Choisir de vrais blocs (normaux/anormaux) pour les scénarios

### Après-midi
- [ ] `make eval` → tableau de résultats dans le README
- [ ] Docker Compose OK, capture/GIF de la démo
- [ ] Bonus : `mcp_server.py`
- [ ] Publier sur GitHub, épingler le dépôt sur le profil
- [ ] Ajouter la ligne au CV **avec les vrais chiffres**
