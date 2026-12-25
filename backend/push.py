"""Background Web Push subscription management and VAPID delivery."""
import asyncio
import json
import logging
import os
from sqlalchemy import delete, select
from . import database

try:
    from pywebpush import webpush, WebPushException
except ImportError:  # pragma: no cover
    webpush = None
    WebPushException = Exception


def vapid_config() -> tuple[str | None, str | None, str]:
    pub = os.getenv("VAPID_PUBLIC_KEY", "").strip() or None
    priv = os.getenv("VAPID_PRIVATE_KEY", "").strip() or None
    subject = os.getenv("VAPID_SUBJECT", "mailto:admin@krikbuzz.local").strip()
    return pub, priv, subject


def push_enabled() -> bool:
    pub, priv, _ = vapid_config()
    return bool(pub and priv and webpush is not None)


def _send_one(sub_info: dict, payload: str, priv: str, subject: str) -> int | None:
    try:
        webpush(
            subscription_info=sub_info,
            data=payload,
            vapid_private_key=priv,
            vapid_claims={"sub": subject},
            ttl=60,
        )
        return None
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (404, 410):
            return status
        logging.warning("Web push failed (%s): %s", status, exc)
        return None
    except Exception:
        logging.exception("Unexpected web push error")
        return None


async def send_wicket_push(ball: dict):
    """Send background push notifications to all subscribed clients on a wicket."""
    if ball.get("kind") != "wicket" or not push_enabled():
        return
    _, priv, subject = vapid_config()
    if not priv:
        return
    with database.Session() as db:
        subs = db.scalars(select(database.PushSubscription)).all()
    if not subs:
        return
    payload = json.dumps({
        "title": "Wicket!",
        "body": f"Score {ball['runs']}/{ball['wickets']} (Innings {ball['innings']})",
        "tag": f"wicket-{ball['seq']}",
        "url": "/",
    })
    expired_ids = []
    for sub in subs:
        info = {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}
        status = await asyncio.to_thread(_send_one, info, payload, priv, subject)
        if status in (404, 410):
            expired_ids.append(sub.id)
    if expired_ids:
        with database.Session.begin() as db:
            db.execute(delete(database.PushSubscription).where(database.PushSubscription.id.in_(expired_ids)))
