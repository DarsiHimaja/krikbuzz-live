import asyncio
import contextlib
import re
import json
import os
import time
from threading import Lock
from contextlib import asynccontextmanager
from collections import Counter
from typing import Literal
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, func
from . import auth, database, push
from .database import Base, Ball, Chat, InningsSummary, MatchConfig, Prediction, PushSubscription, User, ensure_schema
from .cricket import Score, delivery, commentary, commentary_choices, bucket, points
from .ai import complete, moderate
from .hub import hub

PLAYERS = ["Arjun Mehta", "Kabir Shah", "Dev Rao", "Ishan Verma", "Rohan Nair",
           "Vikram Sethi", "Aditya Das", "Neel Kapoor", "Ayaan Gill", "Harsh Patel", "Ravi Sen"]
TEAM = ["Mumbai Meteors", "Delhi Falcons"]
match_lock = Lock()


def is_serverless() -> bool:
    return os.getenv("VERCEL") == "1" or os.getenv("SERVERLESS_MODE", "").lower() == "true"


def latest(db):
    row = db.scalars(select(Ball).order_by(Ball.seq.desc()).limit(1)).first()
    return row.data if row else None


def state_from(ball):
    if not ball:
        return Score()
    if ball["legal_count"] >= 120 or ball["wickets"] >= 10:
        return Score(innings=ball["innings"] + 1)
    return Score(**{key: ball[key] for key in vars(Score())})


def is_paused(db) -> bool:
    cfg = db.get(MatchConfig, 1)
    return bool(cfg and cfg.paused)


def set_paused(db, paused: bool):
    cfg = db.get(MatchConfig, 1)
    if cfg:
        cfg.paused = paused
        cfg.updated_at = time.time()
    else:
        db.add(MatchConfig(id=1, paused=paused, updated_at=time.time()))


def advance():
    with match_lock, database.Session.begin() as db:
        previous = latest(db)
        seq = previous["seq"] + 1 if previous else 1
        ball = delivery(seq, state_from(previous))
        ball["emitted_at"] = time.time()
        db.add(Ball(seq=seq, data=ball, line=commentary(ball)))
        ended = ball["legal_count"] >= 120 or ball["wickets"] >= 10
        if (ball["legal"] and ball["legal_count"] % 6 == 0) or ended:
            rows = db.scalars(select(Ball).where(
                Ball.data["innings"].as_integer() == ball["innings"],
                Ball.data["over"].as_integer() == ball["over"])).all()
            total = sum(r.data["bat"] + r.data["extra"] for r in rows)
            predictions = db.scalars(select(Prediction).where(
                Prediction.innings == ball["innings"], Prediction.over == ball["over"],
                Prediction.settled == False)).all()
            for p in predictions:
                p.score = points(p.choice, bucket(total))
                p.settled = True
            if ended:
                pending = db.scalars(select(Prediction).where(
                    Prediction.innings == ball["innings"], Prediction.settled == False)).all()
                for p in pending:
                    p.settled = True
        return ball


async def enrich(ball):
    try:
        choices = commentary_choices(ball)
        selected = await complete(
            "Choose the more natural short commentary sentence from the supplied pair. "
            "Return only the JSON integer 0 or 1.",
            json.dumps({"delivery": {k: ball[k] for k in ("kind", "bat", "extra", "legal")},
                        "choices": choices}))
        index = json.loads(selected)
        if type(index) is not int or index not in (0, 1):
            return
        line = choices[index]
        with database.Session.begin() as db:
            row = db.get(Ball, ball["seq"])
            if row and line:
                row.line = line[:240]
        await hub.publish()
    except Exception:
        pass  # The stored deterministic line remains available.


async def summarize(ball):
    with database.Session() as db:
        rows = [r.data for r in db.scalars(select(Ball).where(
            Ball.data["innings"].as_integer() == ball["innings"]).order_by(Ball.seq))]
    if not rows:
        return
    scores = Counter()
    for row in rows:
        scores[row["batter"]] += row["bat"]
    batter, runs = scores.most_common(1)[0]
    boundaries = sum(r["bat"] in (4, 6) for r in rows)
    highlights = [
        f"{TEAM[(ball['innings'] - 1) % 2]} finished on {ball['runs']}/{ball['wickets']}.",
        f"{PLAYERS[batter]} led the innings with {runs} runs.",
        f"The innings included {boundaries} boundaries."
    ]
    highlights = await phrase_verified(highlights)
    with database.Session.begin() as db:
        if not db.get(InningsSummary, ball["innings"]):
            db.add(InningsSummary(innings=ball["innings"], highlights=highlights))


async def phrase_verified(facts):
    # Select among equivalent, locally generated sentences. The model cannot
    # introduce numbers or claims outside the verified alternatives.
    choices = []
    for fact in facts:
        alternatives = [fact, "Match update: " + fact]
        top = re.fullmatch(r"(.+) is the top scorer with (\d+) runs\.", fact)
        rate = re.fullmatch(r"The current run rate is (\d+\.\d+) runs per over\.", fact)
        if top:
            alternatives[1] = f"With {top[2]} runs, {top[1]} leads the scoring."
        elif rate:
            alternatives[1] = f"The team is scoring at {rate[1]} runs per over."
        choices.append(alternatives)
    try:
        result = await asyncio.wait_for(complete(
            "Choose the most natural wording for each pair of verified cricket sentences. "
            "Return only a JSON array of 0 or 1 indices, one per pair.", json.dumps(choices)), 3)
        indices = json.loads(result)
        if len(indices) == len(choices) and all(type(i) is int and i in (0, 1) for i in indices):
            return [pair[i] for pair, i in zip(choices, indices)]
    except Exception:
        pass
    return facts


async def emit_ball(ball: dict):
    asyncio.create_task(enrich(ball))
    asyncio.create_task(hub.publish())
    asyncio.create_task(push.send_wicket_push(ball))
    if ball["legal_count"] >= 120 or ball["wickets"] >= 10:
        asyncio.create_task(summarize(ball))


async def maybe_advance_serverless():
    """In serverless mode (e.g. Vercel), advance one delivery if >= 3s elapsed and not paused."""
    if not is_serverless():
        return None
    with database.Session() as db:
        if is_paused(db):
            return None
        last = latest(db)
    if last and time.time() - last.get("emitted_at", 0) < 3.0:
        return None
    ball = advance()
    await emit_ball(ball)
    return ball


async def simulate():
    while True:
        try:
            with database.Session() as db:
                paused = is_paused(db)
            if not paused:
                ball = advance()
                await emit_ball(ball)
        except Exception:
            import logging
            logging.exception("Simulation tick failed")
        await asyncio.sleep(3)


@asynccontextmanager
async def lifespan(app):
    ensure_schema(database.engine)
    auth.seed_admin()
    await hub.start()
    run_sim = not is_serverless() and os.getenv("SIMULATOR_ENABLED", "true").lower() == "true"
    task = asyncio.create_task(simulate()) if run_sim else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    await hub.stop()


app = FastAPI(title="Krikbuzz Live", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("FRONTEND_URL", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


def require_match(id):
    if id != "demo":
        raise HTTPException(404, "Match not found")


def public_ball(row):
    return {**row.data, "commentary": row.line}


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "mode": "serverless" if is_serverless() else "realtime",
        "push_enabled": push.push_enabled(),
    }


# --- Authentication ---

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=8, max_length=72)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=72)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


@app.post("/api/auth/signup")
def signup(payload: SignupRequest, request: Request, response: Response):
    auth.check_rate_limit("signup", _client_ip(request), limit=10, window_seconds=60)
    name = payload.name.strip()
    email = payload.email.strip().lower()
    if not name:
        raise HTTPException(422, "Full name is required")
    if not EMAIL_RE.match(email):
        raise HTTPException(422, "Enter a valid email address")
    if len(payload.password.encode("utf-8")) > 72:
        raise HTTPException(422, "Password must be 72 bytes or fewer")
    with database.Session.begin() as db:
        if db.scalar(select(User).where(User.email == email)):
            raise HTTPException(409, "An account with this email already exists")
        user = User(
            name=name,
            email=email,
            password_hash=auth.hash_password(payload.password),
            role="fan",
            is_active=True,
            created_at=time.time(),
        )
        db.add(user)
        db.flush()
        token = auth.create_token(user)
        auth.set_auth_cookie(response, token)
        return {"token": token, "user": auth.auth_user_payload(user)}


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request, response: Response):
    email = payload.email.strip().lower()
    ip = _client_ip(request)
    auth.check_rate_limit("login_ip", ip, limit=15, window_seconds=60)
    auth.check_rate_limit("login_email", email, limit=10, window_seconds=60)
    with database.Session() as db:
        user = db.scalar(select(User).where(User.email == email))
        if not user or not auth.verify_password(payload.password, user.password_hash):
            raise HTTPException(401, "Invalid email or password")
        if not user.is_active:
            raise HTTPException(403, "Account is disabled")
        token = auth.create_token(user)
        auth.set_auth_cookie(response, token)
        return {"token": token, "user": auth.auth_user_payload(user)}


@app.post("/api/auth/logout")
def logout(response: Response, user: User = Depends(auth.require_user)):
    with database.Session.begin() as db:
        db_user = db.get(User, user.id)
        if db_user:
            db_user.token_version += 1
    auth.clear_auth_cookie(response)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User = Depends(auth.require_user)):
    return {"user": auth.public_user(user)}


# --- Match & Gameplay ---

@app.get("/api/matches")
async def matches():
    await maybe_advance_serverless()
    with database.Session() as db:
        ball = latest(db)
    return [{"id": "demo", "teams": TEAM, "format": "T20", "venue": "Wankhede Stadium",
             "state": ball}]


@app.get("/api/matches/{id}/balls")
async def balls(id: str, since: int = Query(0, ge=0)):
    require_match(id)
    await maybe_advance_serverless()
    with database.Session() as db:
        return [public_ball(r) for r in db.scalars(
            select(Ball).where(Ball.seq > since).order_by(Ball.seq).limit(1000))]


class Pick(BaseModel):
    choice: int = Field(ge=0, le=2)
    innings: int
    over: int


def next_over(ball):
    # A completed over leaves the following over open until its first delivery.
    if ball["legal"] and ball["legal_count"] % 6 == 0:
        return ball["legal_count"] // 6
    return ball["legal_count"] // 6 + 1


@app.post("/api/matches/{id}/predictions")
def predict(id: str, pick: Pick, user: User = Depends(auth.require_user)):
    require_match(id)
    with match_lock, database.Session.begin() as db:
        ball = latest(db)
        if not ball:
            raise HTTPException(409, "Match has not started")
        target = next_over(ball)
        if pick.innings != ball["innings"] or pick.over != target or target >= 20 or ball["wickets"] >= 10:
            raise HTTPException(409, "Prediction window has closed")
        exists = db.scalar(select(Prediction).where(Prediction.name == user.name,
                            Prediction.innings == pick.innings, Prediction.over == pick.over))
        if exists:
            raise HTTPException(409, "Prediction already submitted")
        db.add(Prediction(name=user.name, **pick.model_dump()))
    return {"accepted": True}


@app.get("/api/matches/{id}/leaderboard")
def leaderboard(id: str):
    require_match(id)
    with database.Session() as db:
        rows = db.execute(select(Prediction.name, func.sum(Prediction.score).label("points"))
                          .group_by(Prediction.name).order_by(func.sum(Prediction.score).desc())).all()
        return [{"name": r.name, "points": r.points} for r in rows]


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@app.get("/api/matches/{id}/chat")
def chat_history(id: str):
    require_match(id)
    with database.Session() as db:
        rows = db.scalars(select(Chat).order_by(Chat.id.desc()).limit(50)).all()
        return [{"id": r.id, "name": r.name, "message": r.message} for r in reversed(rows)]


@app.post("/api/matches/{id}/chat")
async def chat(id: str, message: Message, user: User = Depends(auth.require_user)):
    require_match(id)
    now = time.time()
    with database.Session() as db:
        count = db.scalar(select(func.count()).select_from(Chat).where(
            Chat.name == user.name, Chat.timestamp > now - 10))
    if count >= 5:
        raise HTTPException(429, "Please wait before sending more messages")
    try:
        allowed = await moderate(message.message)
    except Exception:
        raise HTTPException(503, "Chat moderation is unavailable")
    if not allowed:
        raise HTTPException(422, "Message was rejected by moderation")
    with match_lock, database.Session.begin() as db:
        count = db.scalar(select(func.count()).select_from(Chat).where(
            Chat.name == user.name, Chat.timestamp > time.time() - 10))
        if count >= 5:
            raise HTTPException(429, "Please wait before sending more messages")
        row = Chat(name=user.name, message=message.message, timestamp=now)
        db.add(row)
        db.flush()
        result = {"id": row.id, "name": user.name, "message": message.message, "timestamp": now}
    asyncio.create_task(hub.publish())
    return result


@app.get("/api/matches/{id}/summary")
def summary(id: str):
    require_match(id)
    with database.Session() as db:
        row = db.scalars(select(InningsSummary).order_by(InningsSummary.innings.desc()).limit(1)).first()
        return {"innings": row.innings, "highlights": row.highlights} if row else {"innings": None, "highlights": []}


def batting_card(rows):
    if not rows:
        return {"batters": [], "extras": 0, "runs": 0, "wickets": 0, "legal_count": 0}
    batters = {}
    for ball in rows:
        index = ball["batter"]
        if index not in batters:
            batters[index] = {"name": PLAYERS[index], "runs": 0, "balls": 0,
                              "fours": 0, "sixes": 0, "out": False}
        batter = batters[index]
        batter["runs"] += ball["bat"]
        batter["balls"] += int(ball["legal"])
        batter["fours"] += int(ball["bat"] == 4)
        batter["sixes"] += int(ball["bat"] == 6)
        batter["out"] |= ball["kind"] == "wicket"
    for batter in batters.values():
        batter["strike_rate"] = round(100 * batter["runs"] / batter["balls"], 2) if batter["balls"] else None
    last = rows[-1]
    return {"batters": list(batters.values()), "extras": sum(r["extra"] for r in rows),
            "runs": last["runs"], "wickets": last["wickets"], "legal_count": last["legal_count"]}


@app.get("/api/matches/{id}/scorecard")
def scorecard(id: str, innings: int | None = Query(None, ge=1)):
    require_match(id)
    with database.Session() as db:
        last = latest(db)
        if not last:
            return {"innings": None, **batting_card([])}
        number = innings or last["innings"]
        rows = [r.data for r in db.scalars(select(Ball).where(
            Ball.data["innings"].as_integer() == number).order_by(Ball.seq))]
    return {"innings": number, "team": TEAM[(number - 1) % 2], **batting_card(rows)}


def over_analysis(rows):
    overs = {}
    for ball in rows:
        over = overs.setdefault(ball["over"], {"over": ball["over"] + 1, "runs": 0,
                                               "wickets": 0, "extras": 0, "legal_balls": 0})
        over["runs"] += ball["bat"] + ball["extra"]
        over["extras"] += ball["extra"]
        over["wickets"] += int(ball["kind"] == "wicket")
        over["legal_balls"] += int(ball["legal"])
    return list(overs.values())


@app.get("/api/matches/{id}/analysis")
def analysis(id: str, innings: int | None = Query(None, ge=1)):
    require_match(id)
    with database.Session() as db:
        last = latest(db)
        if not last:
            return {"innings": None, "overs": []}
        number = innings or last["innings"]
        rows = [r.data for r in db.scalars(select(Ball).where(
            Ball.data["innings"].as_integer() == number).order_by(Ball.seq))]
    return {"innings": number, "overs": over_analysis(rows)}


@app.get("/api/matches/{id}/pulse")
def match_pulse(id: str):
    require_match(id)
    with database.Session() as db:
        ball = latest(db)
        deliveries = db.scalar(select(func.count()).select_from(Ball)) or 0
        recent_chat = db.scalar(select(func.count()).select_from(Chat).where(
            Chat.timestamp > time.time() - 60)) or 0
    return {"last_delivery": ball.get("emitted_at") if ball else None,
            "deliveries": deliveries, "connected_here": hub.connected,
            "chat_last_minute": recent_chat}


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


def verified_answer(question, rows):
    if not rows:
        return "Match data is unavailable."
    last = rows[-1]
    innings = [r for r in rows if r["innings"] == last["innings"]]
    scores = Counter()
    for r in innings:
        scores[r["batter"]] += r["bat"]
    q = question.lower()
    if "last over" in q:
        over = last["over"] if last["legal_count"] % 6 == 0 and last["legal"] else last["over"] - 1
        if over < 0:
            return "A full over has not been completed yet."
        balls = [r for r in innings if r["over"] == over]
        return f"Over {over + 1} produced {sum(r['bat'] + r['extra'] for r in balls)} runs and {sum(r['kind'] == 'wicket' for r in balls)} wickets."
    for i, name in enumerate(PLAYERS):
        if name.lower() in q or name.split()[0].lower() in q:
            return f"{name} has scored {scores[i]} runs in this innings." if i in scores else f"No batting data is available for {name} yet."
    if "top scorer" in q:
        i, runs = scores.most_common(1)[0]
        return f"{PLAYERS[i]} is the top scorer with {runs} runs."
    if "run rate" in q:
        rate = last["runs"] * 6 / last["legal_count"] if last["legal_count"] else 0
        return f"The current run rate is {rate:.2f} runs per over."
    if "wicket" in q:
        return f"{last['wickets']} wickets have fallen."
    if any(term in q for term in ("team scored", "team score", "current score", "total runs", "match score")) or q.strip() == "score":
        return f"{TEAM[(last['innings'] - 1) % 2]} have scored {last['runs']} runs for {last['wickets']} wickets."
    return "That information is unavailable. Ask about the score, wickets, run rate, a batter or the last over."


@app.post("/api/matches/{id}/ask")
async def ask(id: str, question: Question):
    require_match(id)
    with database.Session() as db:
        last = latest(db)
        rows = [r.data for r in db.scalars(select(Ball).where(
            Ball.data["innings"].as_integer() == last["innings"]).order_by(Ball.seq))] if last else []
    answer = verified_answer(question.question, rows)
    return {"answer": (await phrase_verified([answer]))[0]}


# --- Background Web Push ---

class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class PushSubPayload(BaseModel):
    endpoint: str = Field(min_length=1)
    keys: PushKeys


class PushUnsubPayload(BaseModel):
    endpoint: str = Field(min_length=1)


@app.get("/api/push/vapid-key")
def push_vapid_key():
    pub, _, _ = push.vapid_config()
    return {"publicKey": pub, "enabled": push.push_enabled()}


@app.post("/api/push/subscribe")
def push_subscribe(payload: PushSubPayload, user: User | None = Depends(auth.get_optional_user)):
    with database.Session.begin() as db:
        existing = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint))
        if existing:
            existing.p256dh = payload.keys.p256dh
            existing.auth = payload.keys.auth
            if user:
                existing.user_id = user.id
        else:
            db.add(
                PushSubscription(
                    endpoint=payload.endpoint,
                    p256dh=payload.keys.p256dh,
                    auth=payload.keys.auth,
                    user_id=user.id if user else None,
                    created_at=time.time(),
                )
            )
    return {"subscribed": True}


@app.post("/api/push/unsubscribe")
def push_unsubscribe(payload: PushUnsubPayload):
    with database.Session.begin() as db:
        db.execute(delete(PushSubscription).where(PushSubscription.endpoint == payload.endpoint))
    return {"subscribed": False}


# --- Admin Dashboard, Moderation & Simulator Controls ---

class UserPatch(BaseModel):
    role: Literal["fan", "admin"] | None = None
    is_active: bool | None = None


@app.get("/api/admin/users")
def admin_list_users(_: User = Depends(auth.require_admin)):
    with database.Session() as db:
        users = db.scalars(select(User).order_by(User.id.asc())).all()
        return [auth.public_user(u) for u in users]


@app.patch("/api/admin/users/{user_id}")
def admin_update_user(user_id: int, patch: UserPatch, admin: User = Depends(auth.require_admin)):
    if user_id == admin.id and (patch.role == "fan" or patch.is_active is False):
        raise HTTPException(400, "Cannot demote or disable your own admin account")
    with database.Session.begin() as db:
        target = db.get(User, user_id)
        if not target:
            raise HTTPException(404, "User not found")
        if patch.role is not None:
            target.role = patch.role
        if patch.is_active is not None:
            target.is_active = patch.is_active
            if not patch.is_active:
                target.token_version += 1
        return {"user": auth.public_user(target)}


@app.delete("/api/admin/chat/{chat_id}")
async def admin_delete_chat(chat_id: int, _: User = Depends(auth.require_admin)):
    with database.Session.begin() as db:
        row = db.get(Chat, chat_id)
        if not row:
            raise HTTPException(404, "Chat message not found")
        db.delete(row)
    await hub.publish()
    return {"deleted": chat_id}


def _simulator_status() -> dict:
    with database.Session() as db:
        ball = latest(db)
        paused = is_paused(db)
        total_balls = db.scalar(select(func.count()).select_from(Ball)) or 0
    return {
        "paused": paused,
        "mode": "serverless" if is_serverless() else "realtime",
        "deliveries": total_balls,
        "state": ball,
    }


@app.get("/api/admin/simulator")
def admin_simulator_status(_: User = Depends(auth.require_admin)):
    return _simulator_status()


@app.post("/api/admin/simulator/pause")
async def admin_simulator_pause(_: User = Depends(auth.require_admin)):
    with database.Session.begin() as db:
        set_paused(db, True)
    return _simulator_status()


@app.post("/api/admin/simulator/resume")
async def admin_simulator_resume(_: User = Depends(auth.require_admin)):
    with database.Session.begin() as db:
        set_paused(db, False)
    return _simulator_status()


@app.post("/api/admin/simulator/tick")
async def admin_simulator_tick(_: User = Depends(auth.require_admin)):
    ball = advance()
    await emit_ball(ball)
    return {"ball": ball, "status": _simulator_status()}


@app.post("/api/admin/simulator/reset")
async def admin_simulator_reset(_: User = Depends(auth.require_admin)):
    with match_lock, database.Session.begin() as db:
        db.execute(delete(Ball))
        db.execute(delete(Prediction))
        db.execute(delete(InningsSummary))
        set_paused(db, False)
    ball = advance()
    await emit_ball(ball)
    return {"ball": ball, "status": _simulator_status()}


@app.api_route("/api/cron/tick", methods=["GET", "POST"])
async def cron_tick(authorization: str | None = Header(default=None)):
    secret = os.getenv("CRON_SECRET", "").strip()
    if secret and authorization != f"Bearer {secret}":
        raise HTTPException(401, "Invalid cron secret")
    with database.Session() as db:
        if is_paused(db):
            return {"skipped": True, "reason": "paused"}
    ball = advance()
    await emit_ball(ball)
    return {"ok": True, "seq": ball["seq"]}


# --- WebSocket Realtime ---

@app.websocket("/ws")
async def websocket(ws: WebSocket, matchId: str = "demo", since: int = 0, chatSince: int | None = None):
    await ws.accept()
    if matchId != "demo" or since < 0:
        await ws.close(code=1008)
        return
    cursor = since
    with database.Session() as db:
        chat_cursor = chatSince if chatSince is not None else (db.scalar(select(func.max(Chat.id))) or 0)
    sent_lines = {}
    known_chat_ids = set()
    hub.connected += 1
    try:
        while True:
            version = hub.version
            with database.Session() as db:
                batch = [public_ball(r) for r in db.scalars(select(Ball).where(
                    Ball.seq > cursor).order_by(Ball.seq).limit(250))]
                messages = [{"id": r.id, "name": r.name, "message": r.message} for r in db.scalars(
                    select(Chat).where(Chat.id > chat_cursor).order_by(Chat.id).limit(100))]
                if known_chat_ids:
                    existing_ids = set(db.scalars(select(Chat.id).where(Chat.id.in_(known_chat_ids))).all())
                    deleted_ids = sorted(known_chat_ids - existing_ids)
                else:
                    deleted_ids = []
            for ball in batch:
                await ws.send_json({"type": "ball", **ball})
                cursor = ball["seq"]
                sent_lines[cursor] = ball["commentary"]
            with database.Session() as db:
                updates = db.scalars(select(Ball).where(Ball.seq <= cursor)
                                     .order_by(Ball.seq.desc()).limit(12)).all()
            for row in updates:
                if row.seq in sent_lines and sent_lines[row.seq] != row.line:
                    await ws.send_json({"type": "commentary", "seq": row.seq, "commentary": row.line})
                    sent_lines[row.seq] = row.line
            sent_lines = {seq: line for seq, line in sent_lines.items() if seq > cursor - 12}
            for did in deleted_ids:
                await ws.send_json({"type": "chat_deleted", "id": did})
                known_chat_ids.discard(did)
            for message in messages:
                await ws.send_json({"type": "chat", **message})
                chat_cursor = message["id"]
                known_chat_ids.add(message["id"])
                if len(known_chat_ids) > 100:
                    known_chat_ids.remove(min(known_chat_ids))
            if len(batch) < 250 and len(messages) < 100:
                await hub.wait(version)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.connected -= 1


_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _DIST_DIR.is_dir():
    if (_DIST_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(_DIST_DIR / "assets")), name="assets")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(404, "Not Found")
        candidate = _DIST_DIR / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_DIST_DIR / "index.html")
