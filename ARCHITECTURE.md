# Krikbuzz Live — Architecture

## 1. System Overview

Krikbuzz Live is a full-stack real-time cricket match-centre application built with a **React + TypeScript** frontend (PWA-enabled) and a **FastAPI + SQLAlchemy** backend. It supports two execution topologies from the same codebase:

- **Realtime Mode (Local / Always-on Server):** A background simulation loop emits a deterministic delivery every 3 seconds, broadcasts updates over WebSockets (`/ws`) via `Hub` (with optional Redis pub/sub), and delivers background Web Push notifications.
- **Serverless Mode (Vercel):** `SERVERLESS_MODE=true` (or `VERCEL=1`) disables the background loop; deliveries advance on demand (`maybe_advance_serverless`) or via `/api/cron/tick`, while the frontend automatically falls back from WebSockets to HTTP polling (`/api/matches/demo/balls` + `/api/matches/demo/chat`) after 2 failed socket attempts.

```mermaid
flowchart LR
    Browser["React PWA (App.tsx, sw.js)"] -->|HTTPS / REST + Cookie/Bearer| API["FastAPI (backend/main.py)"]
    Browser -->|WS /ws or 2.5s Poll Fallback| API
    API --> Auth["Auth & RBAC (backend/auth.py)"]
    API --> Sim["Cricket Engine (backend/cricket.py)"]
    API --> AI["Groq Client (backend/ai.py)"]
    API --> Push["Web Push / VAPID (backend/push.py)"]
    API --> Hub["Event Hub (backend/hub.py)"]
    Hub -.->|Optional Pub/Sub| Redis["Redis"]
    API --> DB["SQLAlchemy (backend/database.py)"]
    DB --> Postgres["PostgreSQL (or SQLite dev / /tmp)"]
```

---

## 2. Repository Layout

| Path | Responsibility |
| --- | --- |
| `backend/main.py` | FastAPI app, lifespan, simulator loop, serverless catch-up, REST & WebSocket endpoints, static SPA fallback (`frontend/dist`) |
| `backend/database.py` | SQLAlchemy engine/session setup, ORM models, `ensure_schema()` startup migration |
| `backend/auth.py` | `bcrypt` password hashing, HMAC-SHA256 signed tokens, HttpOnly cookie helpers, rate limiting, `require_user` / `require_admin` |
| `backend/seed_admin.py` | CLI script (`python -m backend.seed_admin`) to provision or update the admin account from env vars |
| `backend/cricket.py` | Deterministic `delivery(seq, previous)` generator, `Score` state, over bucketing, prediction scoring, commentary choices |
| `backend/ai.py` | Async `httpx` client for Groq (`/openai/v1/chat/completions`) for commentary phrasing and chat moderation |
| `backend/hub.py` | Asyncio `Condition` wakeup hub with optional Redis `krikbuzz:demo` pub/sub relay |
| `backend/push.py` | `pywebpush` VAPID delivery on wickets and stale subscription cleanup (`404`/`410`) |
| `frontend/src/App.tsx` | Auth state restoration, routing (`/`, `/login`, `/signup`, `/admin`), WebSocket + polling fallback, dashboard views |
| `frontend/src/AuthView.tsx` | Login & Signup UI, client-side validation, password visibility toggles, inline & backend error handling |
| `frontend/src/AdminPanel.tsx` | Admin dashboard: simulator pause/resume/tick/reset, user role/status management, chat moderation |
| `frontend/src/MatchPulse.tsx` | Live match telemetry panel (`/api/matches/demo/pulse`) |
| `frontend/src/OverAnalysis.tsx` | Over-by-over runs/wickets/extras breakdown (`/api/matches/demo/analysis`) |
| `frontend/public/sw.js` | Service worker for offline app shell caching, `push` notifications, and `notificationclick` focus/open |
| `pyproject.toml` & `vercel.json` | Vercel Python entrypoint (`backend.main:app`) and frontend Vite build command |
| `tests/test_api.py` & `tests/test_cricket.py` | Pytest suite covering cricket rules, auth, RBAC, rate limits, admin controls, push, replay, and stats |

---

## 3. Data Model (`backend/database.py`)

All persistence is backed by SQLAlchemy 2.0 (`postgresql+psycopg://` in production, `sqlite:///./krikbuzz.db` locally, or `sqlite:////tmp/krikbuzz.db` on Vercel when `DATABASE_URL` is unset):

- **`users` (`User`)**: `id`, `name`, `email` (unique, indexed), `password_hash` (bcrypt), `role` (`"fan"` or `"admin"`), `is_active`, `token_version` (incremented on logout/disable to revoke tokens), `created_at`.
- **`balls` (`Ball`)**: `seq` (PK), `data` (JSON delivery snapshot + `emitted_at`), `line` (commentary text).
- **`chat` (`Chat`)**: `id` (PK), `name`, `message`, `timestamp`.
- **`predictions` (`Prediction`)**: `id` (PK), `name`, `innings`, `over`, `choice` (`0`/`1`/`2`), `score`, `settled`, unique constraint on `(name, innings, over)`.
- **`innings_summaries` (`InningsSummary`)**: `innings` (PK), `highlights` (JSON list of verified summary strings).
- **`push_subscriptions` (`PushSubscription`)**: `id` (PK), `endpoint` (unique), `p256dh`, `auth`, `user_id`, `created_at`.
- **`match_config` (`MatchConfig`)**: `id` (PK), `paused` (boolean), `updated_at`.

---

## 4. Authentication & Security Flow (`backend/auth.py`)

```mermaid
sequenceDiagram
    participant U as Browser
    participant F as FastAPI (/api/auth/*)
    participant D as Database (users)

    U->>F: POST /api/auth/signup {name, email, password}
    F->>F: Rate limit check + validate email & password (>=8 chars)
    F->>D: Insert User (role="fan", bcrypt hash)
    F-->>U: Set HttpOnly cookie + return {token, user}

    U->>F: GET /api/auth/me (Cookie or Bearer token)
    F->>F: Verify HMAC-SHA256 signature & exp
    F->>D: Check user.is_active and token_version == payload.ver
    F-->>U: 200 {user}
```

- **Role Enforcement**: Public signup always assigns `role="fan"` and ignores any client-supplied role. Admin accounts are provisioned via `ADMIN_EMAIL` / `ADMIN_PASSWORD` (`seed_admin()` on startup or `python -m backend.seed_admin`) or promoted by an existing admin.
- **Session Persistence & Revocation**: Tokens are accepted via `Authorization: Bearer <token>` or the `krikbuzz_token` HttpOnly cookie (`SameSite=Lax`, `Secure` in production/Vercel). Logging out or disabling a user increments `token_version`, immediately invalidating previously issued tokens.
- **Rate Limiting**: In-memory sliding-window rate limits protect `/api/auth/signup` (by IP) and `/api/auth/login` (by IP and email), alongside per-user chat throttling (max 5 messages per 10 seconds).

---

## 5. Match Simulation, AI Grounding & Realtime Sync

1. **Deterministic Simulation (`backend/cricket.py`)**: `delivery(seq, previous)` seeds `random.Random(seq * 7919)` so each sequence number produces a reproducible delivery, updating runs, wickets, legal balls, strike rotation, and innings transitions (120 legal balls or 10 wickets).
2. **Prediction Settlement (`advance()` in `backend/main.py`)**: When an over completes (or an innings ends), unsettled `Prediction` rows for that over are scored (`10` pts exact bucket, `3` pts adjacent bucket, `0` otherwise).
3. **Grounded AI (`backend/ai.py`, `phrase_verified`, `verified_answer`)**:
   - **Ask the Match AI (`/api/matches/demo/ask`)**: Computes exact answers strictly from stored `Ball` rows (`verified_answer`), then asks Groq to choose between locally generated equivalent phrasings (`0` or `1`). Invalid/out-of-range model outputs fall back to the deterministic string.
   - **Chat Moderation (`/api/matches/demo/chat`)**: Messages are classified by Groq (`{"allowed": true|false}`) before persistence; if Groq is unavailable, chat returns `503`.
4. **Cursor-Based Replay & Delivery (`/ws`)**: Clients track `since` (`Ball.seq`) and `chatSince` (`Chat.id`). On reconnect, missed deliveries, updated AI commentary lines, new chat messages, and `chat_deleted` events are streamed in order.

---

## 6. API Surface

- **Auth**: `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
- **Match & Stats**: `GET /api/health`, `GET /api/matches`, `GET /api/matches/{id}/balls`, `GET /api/matches/{id}/scorecard`, `GET /api/matches/{id}/analysis`, `GET /api/matches/{id}/pulse`, `GET /api/matches/{id}/summary`, `POST /api/matches/{id}/ask`
- **Fan Actions (Auth Required)**: `POST /api/matches/{id}/predictions`, `GET /api/matches/{id}/leaderboard`, `GET /api/matches/{id}/chat`, `POST /api/matches/{id}/chat`
- **Web Push**: `GET /api/push/vapid-key`, `POST /api/push/subscribe`, `POST /api/push/unsubscribe`
- **Admin (Admin Role Required)**: `GET /api/admin/users`, `PATCH /api/admin/users/{user_id}`, `DELETE /api/admin/chat/{chat_id}`, `GET /api/admin/simulator`, `POST /api/admin/simulator/{pause|resume|tick|reset}`
- **Serverless Tick**: `GET|POST /api/cron/tick` (protected by `CRON_SECRET` when configured)

---

## 7. Deployment Topology (Vercel)

- `vercel.json` runs `cd frontend && npm install && npm run build` to produce `frontend/dist`.
- `pyproject.toml` configures `[tool.vercel] entrypoint = "backend.main:app"` and lists Python dependencies for `uv`.
- `backend/main.py` serves `/api/*` endpoints directly and mounts `frontend/dist/assets` plus an SPA fallback (`index.html`) for client routes (`/`, `/login`, `/signup`, `/admin`).
- In production, set `DATABASE_URL` to a managed PostgreSQL instance for durable persistence across serverless cold starts.
