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

# Serveur Web + API + Agent Kora V3 (interface accessible sur http://127.0.0.1:8000/)
# Si le .venv est déjà activé :
python -m uvicorn app.main:app --reload
# Sinon directement via le python du .venv :
..\betting-ai-analytics-v2\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

### Comptes locaux de démonstration (créés automatiquement en dev)

- **Administrateur groupe** (bascule entre toutes les plateformes) : `admin@bet-group.local` / `AdminPass#2026`
- **Manager Plateforme Bet 1** : `manager@bet-platform-1.local` / `BetPlat1#2026`
- **Manager Plateforme Bet 2** : `manager@bet-platform-2.local` / `BetPlat2#2026`

## Mini-UI Web Kora V3 (`app/ui/`)

Servie directement par FastAPI sur **`/`** (zéro Node.js requis), en **mode Clair & Sombre** et **bilingue FR / EN** :

- **Connexion** : e-mail + mot de passe (plateforme détectée automatiquement), *Mot de passe oublié ?*, *Se souvenir de moi*.
- **Workspace Chat + Livrables** : questions libres sur les joueurs & matchs via l'outil SQL lecture seule (`app/agent/analyst.py`), génération de packs en mode aperçu (`dry_run=True`), aperçu affiche + SMS modifiable + PDF/Excel, boutons séparés **Télécharger le pack (`.zip`)** et **Recevoir par e-mail**.
- **Réglages · Plateforme (grille 2×2)** : source de données (`API REST`, `SQL lecture seule`, `Webhook`, `CSV` + test connexion), planification & e-mails, kit marque blanche (logo, 3 couleurs, domaine, paiements), budget API The Odds (`Mode Éco` / `Mode Complet`).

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
