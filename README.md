# Agent Kora V3

**Agent autonome proactif** construit au-dessus des briques fiables de Kora V2 (`churn_service`, `collector_service`, `strategy_service`, `poster_exporter`, `email_service`).

Le marketeur reste toujours le **Human-in-the-Loop** : l'agent prépare, audite et livre par e-mail le **pack complet de 4 pièces** (affiche PNG multi-formats + SMS prêt à modifier + Excel hors Jeu Responsable + PDF cahier des charges). Il n'envoie **jamais** de SMS directement aux joueurs.

## Architecture (`Supervisor + Parallel Fan-Out / Fan-In + Critic QA Gate`)

1. **`Trigger & Idempotency Lock`** (`agent_runs`) : empêche tout e-mail en double sur la même clé `idempotency_key`. Si un précédent run a réussi la QA mais échoué à l'envoi SMTP, il reprend **directement à la livraison** grâce au checkpoint SQL.
2. **`Fan-Out` collecte en parallèle** (`ThreadPoolExecutor`) :
   - **Agent Data/Churn** (`run_data_churn_agent`) : lit/entraîne le modèle ML et isole les joueurs protégés RG.
   - **Agent Veille Sportive** (`run_sports_scout_agent`) : rafraîchit The Odds API (ou bascule sur le cache SQL) et sélectionne le meilleur match.
3. **`Creation + Critic QA Gate`** (max 2 corrections) :
   - **Agent Stratège & Directeur Artistique** (`run_creative_pack_agent`) : produit PDF, Excel, SMS et affiche PNG multi-formats/multi-palettes (zéro faux logo).
   - **Agent Critic QA** (`run_critic_qa_agent`) : vérifie les fichiers, dimensions PNG, cohérence SMS, absence de jargon CRM interne, exclusion RG et peut relire l'affiche avec **Gemini Vision** (`analyze_image_structured`).
4. **Livraison** (`run_delivery_agent`) : envoie le pack 4 pièces par e-mail via `email_service` (ou archive `.eml` en local si SMTP est vide).

## Lancement rapide (PowerShell)

```powershell
# Utiliser le venv existant de la V2 ou créer un .venv dédié
..\betting-ai-analytics-v2\.venv\Scripts\python.exe scripts/run_agent.py --tenant plateforme-bet-1 --dry-run

# Exécution complète (e-mail SMTP ou .eml local)
..\betting-ai-analytics-v2\.venv\Scripts\python.exe scripts/run_agent.py --tenant plateforme-bet-1 --language fr --promo "Bonus +100%"

# Serveur API FastAPI V3
..\betting-ai-analytics-v2\.venv\Scripts\uvicorn.exe app.main:app --reload
```

## Endpoints V3 (cloisonnés par marque)

- `POST /api/v1/workspace/{slug}/agent/run` — Déclenche un cycle autonome complet
- `GET  /api/v1/workspace/{slug}/agent/runs` — Historique des exécutions
- `GET  /api/v1/workspace/{slug}/agent/runs/{run_id}` — Détail + journal d'étapes (`agent_step_logs`)

## Tests

```powershell
..\betting-ai-analytics-v2\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
