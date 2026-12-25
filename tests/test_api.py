import asyncio
import time
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import backend.auth as auth
import backend.database as database
import backend.main as main


@pytest.fixture
def client(monkeypatch):
    auth.reset_rate_limits()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    database.ensure_schema(engine)
    session_factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "Session", session_factory)
    main.advance()
    with TestClient(main.app) as client:
        yield client
    engine.dispose()


def signup_headers(client, name="Fan One", email="fan1@example.com", password="password123"):
    res = client.post("/api/auth/signup", json={"name": name, "email": email, "password": password})
    assert res.status_code == 200
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def create_admin_headers(name="Admin One", email="admin@example.com", password="adminpassword"):
    with database.Session.begin() as db:
        user = database.User(
            name=name,
            email=email,
            password_hash=auth.hash_password(password),
            role="admin",
            is_active=True,
            created_at=time.time(),
        )
        db.add(user)
        db.flush()
        token = auth.create_token(user)
    return {"Authorization": f"Bearer {token}"}


def test_health_and_match(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/matches").json()[0]["id"] == "demo"
    balls = client.get("/api/matches/demo/balls?since=0").json()
    assert [b["seq"] for b in balls] == sorted({b["seq"] for b in balls})
    assert client.get("/api/matches/missing/balls").status_code == 404


def test_auth_signup_login_cookie_and_validation(client):
    # Unauthenticated protected calls fail with 401
    assert client.post("/api/matches/demo/predictions", json={"choice": 1, "innings": 1, "over": 1}).status_code == 401
    assert client.post("/api/matches/demo/chat", json={"message": "hi"}).status_code == 401
    assert client.get("/api/admin/users").status_code == 401

    # Invalid email and weak password rejected
    assert client.post("/api/auth/signup", json={"name": "Bad", "email": "not-an-email", "password": "password123"}).status_code == 422
    assert client.post("/api/auth/signup", json={"name": "Bad", "email": "bad@example.com", "password": "short"}).status_code == 422

    # Signup succeeds with exact contract and always assigns role="fan"
    res = client.post(
        "/api/auth/signup",
        json={"name": "Alice Fan", "email": "Alice@Example.com", "password": "password123", "role": "admin"},
    )
    assert res.status_code == 200
    data = res.json()
    assert set(data.keys()) == {"token", "user"}
    assert set(data["user"].keys()) == {"id", "name", "email", "role"}
    assert data["user"]["name"] == "Alice Fan"
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["role"] == "fan"
    assert auth.COOKIE_NAME in res.cookies
    headers = {"Authorization": f"Bearer {data['token']}"}

    # Duplicate email rejected
    assert client.post("/api/auth/signup", json={"name": "Alice 2", "email": "alice@example.com", "password": "password123"}).status_code == 409

    # Fan forbidden on admin endpoints
    assert client.get("/api/admin/users", headers=headers).status_code == 403

    # Cookie-based session persists on refresh (no Authorization header)
    me_cookie = client.get("/api/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["user"]["email"] == "alice@example.com"

    # Invalid token and expired token rejected
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.token"}).status_code == 401
    with database.Session() as db:
        alice = db.scalar(main.select(database.User).where(database.User.email == "alice@example.com"))
        expired = auth.create_token(alice, ttl_seconds=-10)
    client.cookies.clear()
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # Logout invalidates server-side session
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401

    # Incorrect password fails; correct login succeeds
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrongpassword"}).status_code == 401
    login_res = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "password123"})
    assert login_res.status_code == 200
    assert login_res.json()["user"]["role"] == "fan"
    assert auth.COOKIE_NAME in login_res.cookies


def test_login_rate_limiting(client):
    signup_headers(client, "Rate User", "rate@example.com", "password123")
    for _ in range(10):
        r = client.post("/api/auth/login", json={"email": "rate@example.com", "password": "wrongpassword"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"email": "rate@example.com", "password": "wrongpassword"})
    assert r.status_code == 429


def test_prediction_lock(client):
    headers = signup_headers(client, "Fan", "fan@example.com")
    ball = client.get("/api/matches").json()[0]["state"]
    pick = {"choice": 1, "innings": ball["innings"], "over": main.next_over(ball)}
    assert client.post("/api/matches/demo/predictions", json=pick, headers=headers).status_code == 200
    assert client.post("/api/matches/demo/predictions", json=pick, headers=headers).status_code == 409
    pick["over"] = 0
    assert client.post("/api/matches/demo/predictions", json=pick, headers=headers).status_code == 409


def test_replay_and_grounding(client):
    with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
        event = ws.receive_json()
        assert event["type"] == "ball" and event["seq"] == 1
    response = client.post("/api/matches/demo/ask", json={"question": "What is the run rate?"})
    assert response.status_code == 200
    assert "runs per over" in response.json()["answer"]
    assert "unavailable" in main.verified_answer("What is the weather?", [])


def test_moderation_and_chat_limit(client, monkeypatch):
    headers = signup_headers(client, "ChatFan", "chatfan@example.com")

    async def reject(message):
        return False
    monkeypatch.setattr(main, "moderate", reject)
    payload = {"message": "Hello"}
    assert client.post("/api/matches/demo/chat", json=payload, headers=headers).status_code == 422

    async def accept(message):
        return True
    monkeypatch.setattr(main, "moderate", accept)
    for _ in range(5):
        assert client.post("/api/matches/demo/chat", json=payload, headers=headers).status_code == 200
    assert client.post("/api/matches/demo/chat", json=payload, headers=headers).status_code == 429
    assert len(client.get("/api/matches/demo/chat").json()) == 5


def test_admin_users_chat_and_simulator(client, monkeypatch):
    fan_headers = signup_headers(client, "Bob Fan", "bob@example.com")
    admin_headers = create_admin_headers("Super Admin", "superadmin@example.com")

    async def accept(message):
        return True
    monkeypatch.setattr(main, "moderate", accept)

    # Bob posts chat
    msg_res = client.post("/api/matches/demo/chat", json={"message": "Nice shot!"}, headers=fan_headers)
    assert msg_res.status_code == 200
    msg_id = msg_res.json()["id"]

    # Admin lists users and disables bob
    users = client.get("/api/admin/users", headers=admin_headers).json()
    bob = next(u for u in users if u["email"] == "bob@example.com")
    patch_res = client.patch(f"/api/admin/users/{bob['id']}", json={"is_active": False}, headers=admin_headers)
    assert patch_res.status_code == 200
    assert patch_res.json()["user"]["is_active"] is False
    assert client.get("/api/auth/me", headers=fan_headers).status_code == 403

    # Admin deletes chat message
    assert client.delete(f"/api/admin/chat/{msg_id}", headers=admin_headers).status_code == 200
    assert client.get("/api/matches/demo/chat").json() == []

    # Admin simulator controls: pause, tick, resume, reset
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret")
    assert client.post("/api/admin/simulator/pause", headers=admin_headers).json()["paused"] is True
    assert client.post("/api/cron/tick").status_code == 401
    assert client.post("/api/cron/tick", headers={"Authorization": "Bearer test-cron-secret"}).json()["skipped"] is True
    before_seq = client.get("/api/admin/simulator", headers=admin_headers).json()["state"]["seq"]
    tick_res = client.post("/api/admin/simulator/tick", headers=admin_headers).json()
    assert tick_res["ball"]["seq"] == before_seq + 1
    assert client.post("/api/admin/simulator/resume", headers=admin_headers).json()["paused"] is False
    reset_res = client.post("/api/admin/simulator/reset", headers=admin_headers).json()
    assert reset_res["ball"]["seq"] == 1


def test_push_subscription_lifecycle(client):
    assert "enabled" in client.get("/api/push/vapid-key").json()
    sub = {"endpoint": "https://push.example/sub/1", "keys": {"p256dh": "k1", "auth": "a1"}}
    assert client.post("/api/push/subscribe", json=sub).json()["subscribed"] is True
    assert client.post("/api/push/unsubscribe", json={"endpoint": sub["endpoint"]}).json()["subscribed"] is False


def test_reconnect_after_cursor(client):
    ball = main.advance()
    with client.websocket_connect(f"/ws?matchId=demo&since={ball['seq'] - 1}") as ws:
        assert ws.receive_json()["seq"] == ball["seq"]


def test_prediction_settles_after_target_over(client):
    headers = signup_headers(client, "Predictor", "predictor@example.com")
    ball = client.get("/api/matches").json()[0]["state"]
    target = main.next_over(ball)
    pick = {"choice": 1, "innings": ball["innings"], "over": target}
    assert client.post("/api/matches/demo/predictions", json=pick, headers=headers).status_code == 200
    for _ in range(100):
        ball = main.advance()
        if ball["innings"] != pick["innings"] or (ball["over"] == target and ball["legal"] and ball["legal_count"] % 6 == 0):
            break
    with database.Session() as db:
        prediction = db.scalar(main.select(main.Prediction).where(main.Prediction.name == "Predictor"))
        assert prediction.settled


def test_verified_phrase_rejects_model_additions(monkeypatch):
    async def invented(system, content):
        return "[99]"
    monkeypatch.setattr(main, "complete", invented)
    assert asyncio.run(main.phrase_verified(["The score is 20/1."])) == ["The score is 20/1."]


def test_scorecard_matches_delivery_totals(client):
    card = client.get("/api/matches/demo/scorecard").json()
    assert sum(b["runs"] for b in card["batters"]) + card["extras"] == card["runs"]
    assert sum(b["balls"] for b in card["batters"]) == card["legal_count"]
    assert sum(b["out"] for b in card["batters"]) == card["wickets"]
    assert client.get("/api/matches/demo/scorecard?innings=0").status_code == 422


def test_over_analysis_matches_score(client):
    analysis = client.get("/api/matches/demo/analysis").json()
    card = client.get("/api/matches/demo/scorecard?innings=" + str(analysis["innings"])).json()
    assert sum(o["runs"] for o in analysis["overs"]) == card["runs"]
    assert sum(o["wickets"] for o in analysis["overs"]) == card["wickets"]
    assert sum(o["legal_balls"] for o in analysis["overs"]) == card["legal_count"]


def test_match_pulse(client):
    pulse = client.get("/api/matches/demo/pulse").json()
    assert pulse["deliveries"] >= 1
    assert pulse["last_delivery"] is not None
    assert pulse["connected_here"] >= 0
    assert pulse["chat_last_minute"] == 0
