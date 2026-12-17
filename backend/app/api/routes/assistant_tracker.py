from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import select, update

from app.api.deps import DB, CurrentUser, Forex
from app.core.errors import NotFoundError
from app.models import AIConversation, AIMessage, Notification
from app.schemas import (
    ChatIn,
    ChatOut,
    ConversationOut,
    FeesResponse,
    HistoryResponse,
    MessageOut,
    NotificationOut,
    RatesResponse,
    WatchlistIn,
    WatchlistOut,
    WatchlistUpdate,
)
from app.services import ai_service, tracker_service

assistant = APIRouter(prefix="/assistant", tags=["ai assistant"])
tracker = APIRouter(tags=["rate and fee tracker"])


# -------------------------------------------------------------------- assistant
@assistant.post(
    "/chat", response_model=ChatOut,
    summary="Ask the grounded forex assistant",
    description="Answers come from retrieved documents with citations. It never invents charges.",
)
def chat(payload: ChatIn, db: DB, user: CurrentUser):
    return ai_service.chat(db, user, payload)


@assistant.get("/conversations", response_model=list[ConversationOut], summary="Your conversations")
def conversations(db: DB, user: CurrentUser):
    return db.scalars(
        select(AIConversation).where(AIConversation.user_id == user.id).order_by(AIConversation.id.desc()).limit(50)
    ).all()


@assistant.get("/conversations/{conv_id}/messages", response_model=list[MessageOut], summary="Messages in a conversation")
def messages(conv_id: int, db: DB, user: CurrentUser):
    convo = db.get(AIConversation, conv_id)
    if not convo or convo.user_id != user.id:
        raise NotFoundError("Conversation not found")
    return db.scalars(select(AIMessage).where(AIMessage.conversation_id == conv_id).order_by(AIMessage.id)).all()


# ---------------------------------------------------------------------- tracker
@tracker.get("/tracker/rates", response_model=RatesResponse, summary="INR reference rates with % changes")
def tracker_rates(
    db: DB, forex: Forex,
    currencies: Annotated[str | None, Query(description="Comma-separated codes, default major currencies")] = None,
    include_changes: bool = True,
):
    codes = [c.strip() for c in currencies.split(",") if c.strip()][:14] if currencies else None
    return tracker_service.rates_overview(db, forex, codes, include_changes)


@tracker.get("/tracker/history", response_model=HistoryResponse, summary="Historical rates for charts")
def tracker_history(
    db: DB, forex: Forex,
    base: Annotated[str, Query(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")],
    quote: Annotated[str, Query(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")] = "INR",
    days: Annotated[int, Query(ge=2, le=365)] = 90,
):
    return tracker_service.history_response(db, forex, base, quote, days)


@tracker.get("/tracker/fees", response_model=FeesResponse, summary="Bank fee records and changes")
def tracker_fees(db: DB, include_demo: bool = True, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return tracker_service.fee_changes(db, include_demo, limit)


@tracker.get("/watchlist", response_model=list[WatchlistOut], summary="Your currency watchlist")
def get_watchlist(db: DB, forex: Forex, user: CurrentUser):
    tracker_service.evaluate_alerts(db, forex, user)
    return tracker_service.list_watchlist(db, forex, user)


@tracker.post("/watchlist", response_model=WatchlistOut, status_code=201, summary="Add a pair, optionally with alerts")
def add_watchlist(payload: WatchlistIn, db: DB, forex: Forex, user: CurrentUser):
    item = tracker_service.add_watch(db, user, payload)
    tracker_service.evaluate_alerts(db, forex, user)
    return next(w for w in tracker_service.list_watchlist(db, forex, user) if w.id == item.id)


@tracker.patch("/watchlist/{item_id}", response_model=WatchlistOut, summary="Change alert thresholds")
def update_watchlist(item_id: int, payload: WatchlistUpdate, db: DB, forex: Forex, user: CurrentUser):
    tracker_service.update_watch(db, user, item_id, payload)
    return next(w for w in tracker_service.list_watchlist(db, forex, user) if w.id == item_id)


@tracker.delete("/watchlist/{item_id}", status_code=204, summary="Remove a pair")
def delete_watchlist(item_id: int, db: DB, user: CurrentUser):
    tracker_service.delete_watch(db, user, item_id)
    return Response(status_code=204)


@tracker.get("/notifications", response_model=list[NotificationOut], summary="Your notifications")
def notifications(db: DB, forex: Forex, user: CurrentUser, unread_only: bool = False):
    tracker_service.evaluate_alerts(db, forex, user)
    q = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        q = q.where(Notification.is_read.is_(False))
    return db.scalars(q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(50)).all()


@tracker.post("/notifications/read-all", status_code=204, summary="Mark all notifications read")
def read_all(db: DB, user: CurrentUser):
    db.execute(update(Notification).where(Notification.user_id == user.id).values(is_read=True))
    db.commit()
    return Response(status_code=204)


@tracker.post("/notifications/{notification_id}/read", response_model=NotificationOut, summary="Mark one read")
def read_one(notification_id: int, db: DB, user: CurrentUser):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        raise NotFoundError("Notification not found")
    n.is_read = True
    db.commit()
    return n
