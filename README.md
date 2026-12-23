# Agent Kora V3

**Agent autonome proactif** construit dans un **dépôt Git indépendant de la V2**, réutilisant les briques fiables de Kora (`churn_service`, `collector_service`, `strategy_service`, `email_service`) et intégrant le **moteur d'affiches niveau agence** (`Gemini Image` + `HTML/CSS` → `Playwright/Chromium`).

Le marketeur reste toujours le **Human-in-the-Loop** : l'agent prépare, audite (`Critic QA Gate` + **Gemini Vision**) et livre par e-mail le **pack complet de 4 pièces** (affiche PNG 100 % marque blanche de la plateforme partenaire + SMS prêt à modifier + Excel hors Jeu Responsable + PDF cahier des charges).

## Lancement rapide (PowerShell)

```powershell
cd c:\Users\U.Nfoto\Documents\primebet\Agent_Kora_v3

# Nouvelle génération immédiate (force une clé unique à chaque appel)
..\betting-ai-analytics-v2\.venv\Scripts\python.exe scripts/run_agent.py --tenant plateforme-bet-1 --dry-run --force

# Avec promotion personnalisée et envoi e-mail
..\betting-ai-analytics-v2\.venv\Scripts\python.exe scripts/run_agent.py --tenant plateforme-bet-1 --force --language fr --promo "Bonus +100% ce soir !"

# Serveur API FastAPI V3
..\betting-ai-analytics-v2\.venv\Scripts\uvicorn.exe app.main:app --reload
```

## Moteur d'affiches niveau agence (`app/ai/agency_poster.py`)

- **100 % marque blanche partenaire** : couleurs (`primary_color`, `secondary_color`, `accent_color`), logo (`logo_path`), footer et CTA mentionnent exclusivement la **plateforme de paris partenaire** (zéro charte Kora codée en dur).
- **Fonds atmosphériques IA** via Gemini Native Image (`gemini-3.1-flash-image` / `gemini-3.1-flash-lite-image` / `gemini-2.5-flash-image`), repli propre vers photo Unsplash floutée ou mesh studio CSS.
- **4 formats agence** : `agency_gameweek_slate` (`1080×1350`), `agency_banner_crest` (`1080×1350`), `agency_broadcast_wide` (`1280×720`), `agency_clash_square` (`1080×1080`).

## Dépôt Git indépendant (séparé de la V2)

```powershell
git remote add origin https://github.com/<TON_USER>/Agent_Kora_v3.git
git push -u origin main
```

## Endpoints V3 (cloisonnés par marque)

- `POST /api/v1/workspace/{slug}/agent/run` — Déclenche un cycle autonome complet
- `GET  /api/v1/workspace/{slug}/agent/runs` — Historique des exécutions
- `GET  /api/v1/workspace/{slug}/agent/runs/{run_id}` — Détail + journal d'étapes (`agent_step_logs`)

## Tests

```powershell
..\betting-ai-analytics-v2\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
