# Krikbuzz Live

A cricket match-centre prototype with a React dashboard and a persistent FastAPI simulator.

## Current scope

The application includes a deterministic T20-style demo, database-backed delivery history, WebSocket replay, batting scorecards, predictions, standings, fan chat, innings highlights, and statistics-based questions. Groq provides optional asynchronous commentary, selects verified answer phrasings, and moderates chat. Without a Groq key, commentary uses its deterministic fallback and chat submissions return a service-unavailable response.

**Important limitations** — Account signup, login, role enforcement, and the admin dashboard are not implemented. Fan names are self-declared and can be impersonated. The app is unsuitable for public deployment in its current form. Run exactly one simulator across all backend instances. Redis relay support has not been tested against a live Redis service. Wicket notifications work while the page is open. Background push delivery is not implemented.

## Local setup

Requirements are Python 3.11 or newer, Node.js 20 or newer, and PostgreSQL if using the deployment database.

1. From the repository root, install Python dependencies with `python -m pip install -r backend/requirements.txt`.
2. Copy `.env.example` to `.env` and set `DATABASE_URL` to your PostgreSQL connection URL. Without a URL the backend uses a local SQLite database for development.
3. Set `GROQ_API_KEY` to enable moderation and AI commentary. Keep the key in the backend environment.
4. Start the backend with `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`.
5. In another terminal, enter `frontend`, run `npm install`, then `npm run dev`.
6. Open the Vite address printed in the terminal. The development proxy forwards API and WebSocket requests.

## Checks

Run `python -m pytest -q` from the root. Run `npm run build` inside `frontend` to type-check and produce the frontend bundle.

With the backend running locally on port 8000, run `python work/realtime_check.py` to measure 50 concurrent fans and check replay. A local run measured 0.486 seconds maximum delivery delay. This result covers one local delivery and does not establish production latency.

Run `python work/smoke_check.py --origin http://127.0.0.1:8000` for read-only API, scoring and WebSocket replay checks. The script also accepts a deployed API origin. It does not test login, push delivery or live chat submission.

## Architecture

- `backend/cricket.py` generates reproducible deliveries and calculates legal balls, runs and wickets.
- `backend/database.py` defines SQLAlchemy models for deliveries, chat and predictions.
- `backend/main.py` runs the three-second simulator, settles over predictions, serves the API and streams persisted events in sequence. Replay and live delivery share a database cursor.
- `backend/ai.py` calls Groq for commentary and moderation.
- `backend/hub.py` wakes local readers and optionally relays change notifications through Redis. Database cursors recover missed events.
- `frontend/src/App.tsx` manages navigation, the live connection and match interactions.
- The production frontend includes a PWA shell, a cached last score, and optional browser voice input.
- The Analysis page charts runs by over and lists wickets, extras and legal balls from stored deliveries.
- Match pulse displays delivery totals, recent chat activity and connected fans on the current server.
- `tests/` covers scoring, basic API contracts, prediction locking, replay and grounded answers.

## Deployment preparation

For a two-instance, long-running setup, point both instances at the same PostgreSQL and Redis services. Set `SIMULATOR_ENABLED=true` on exactly one instance and `false` on the other. Set `REDIS_URL` on both. The database remains the source of truth for replay.

The repository includes a Vercel frontend configuration. The current FastAPI simulator and WebSocket hub require a long-running process. They cannot run unchanged in Vercel Functions. A Vercel-only deployment needs a durable simulation schedule and a compatible real-time transport before the backend can be deployed. The existing `render.yaml` is a legacy local project file and is not part of a Vercel deployment.

These files are preparation only. No cloud resources have been provisioned or deployed. Continuous simulation requires an always-on backend service. Production identity, administration, database migrations, and operational monitoring remain outstanding.

## Walkthrough

Start with the `Score` state and `delivery` function. Follow one tick through `advance`, which persists the ball and settles any completed over. Then follow the WebSocket cursor and the frontend reconnect loop. Finally, inspect `verified_answer` to see how answers are derived from stored deliveries.
