import json
from datetime import datetime
from hashlib import sha256
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, or_, select

from app.api.deps import CurrentUser, DbSession
from app.models.booking import Booking
from app.models.offer import Offer
from app.models.trust import Message
from app.models.user import User

router = APIRouter(prefix="/messages", tags=["messages"])
ContextId = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: ContextId | None = None
    offer_id: ContextId | None = None
    booking_id: ContextId | None = None
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    thread_id: str
    offer_id: str
    booking_id: str | None
    sender_user_id: str
    recipient_user_id: str
    body: str
    created_at: datetime


class InboxEntry(MessageOut):
    offer_title: str
    counterpart_name: str
    sent_by_you: bool


@router.get("", response_model=list[InboxEntry])
def get_messages(
    db: DbSession,
    user: CurrentUser,
    thread_id: ContextId | None = None,
    offer_id: ContextId | None = None,
    booking_id: ContextId | None = None,
    before_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    if sum(value is not None for value in (thread_id, offer_id, booking_id)) > 1:
        raise HTTPException(422, "Choose one conversation, booking, or offer.")

    participant = or_(Message.sender_user_id == user.id, Message.recipient_user_id == user.id)
    query = select(Message, Offer.title, User.full_name).join(Offer, Message.offer_id == Offer.id)
    query = query.join(
        User,
        or_(
            (Message.sender_user_id == user.id) & (User.id == Message.recipient_user_id),
            (Message.recipient_user_id == user.id) & (User.id == Message.sender_user_id),
        ),
    ).where(participant)
    if thread_id is not None:
        query = query.where(Message.thread_id == thread_id)
    elif booking_id is not None:
        query = query.join(Booking, Booking.id == Message.booking_id).where(
            Booking.id == booking_id,
            or_(
                (Booking.guest_user_id == user.id) & (User.id == Offer.owner_id),
                (Offer.owner_id == user.id) & (User.id == Booking.guest_user_id),
            ),
        )
    elif offer_id is not None:
        # The offer action opens the caller's enquiry with the host.
        query = query.where(
            Message.offer_id == offer_id,
            Message.booking_id.is_(None),
            User.id == Offer.owner_id,
        )
    else:
        # One latest message per conversation for the inbox.
        latest = select(func.max(Message.id)).where(participant).group_by(Message.thread_id)
        query = query.where(Message.id.in_(latest))
    if before_id is not None:
        query = query.where(Message.id < before_id)
    rows = db.execute(query.order_by(Message.id.desc()).limit(limit))
    return [
        InboxEntry(
            **MessageOut.model_validate(message).model_dump(),
            offer_title=title,
            counterpart_name=name,
            sent_by_you=message.sender_user_id == user.id,
        )
        for message, title, name in rows
    ]


@router.post("", response_model=MessageOut, status_code=201)
def send_message(body: MessageIn, db: DbSession, user: CurrentUser):
    if sum(value is not None for value in (body.thread_id, body.booking_id, body.offer_id)) != 1:
        raise HTTPException(422, "Choose one conversation, booking, or offer.")

    existing = None
    booking_id = body.booking_id
    offer_id = body.offer_id
    if body.thread_id:
        existing = db.scalar(
            select(Message)
            .where(
                Message.thread_id == body.thread_id,
                or_(Message.sender_user_id == user.id, Message.recipient_user_id == user.id),
            )
            .order_by(Message.id.desc())
            .limit(1)
        )
        if existing is None:
            raise HTTPException(404, "Conversation not found.")
        offer_id, booking_id = existing.offer_id, existing.booking_id

    booking = db.get(Booking, booking_id) if booking_id else None
    offer = (
        db.get(Offer, booking.offer_id if booking else offer_id) if booking or offer_id else None
    )
    if offer is None or offer.owner_id is None or (booking_id is not None and booking is None):
        raise HTTPException(404, "Conversation not available.")

    if booking:
        if user.id == booking.guest_user_id:
            recipient = offer.owner_id
        elif user.id == offer.owner_id and booking.guest_user_id:
            recipient = booking.guest_user_id
        else:
            raise HTTPException(404, "Conversation not available.")
    elif existing:
        recipient = (
            existing.recipient_user_id
            if existing.sender_user_id == user.id
            else existing.sender_user_id
        )
        if offer.owner_id not in {user.id, recipient}:
            raise HTTPException(404, "Conversation not available.")
    elif offer.is_active:
        # A signed-in guest can start a private enquiry on a published host's offer.
        recipient = offer.owner_id
    else:
        raise HTTPException(404, "Conversation not available.")

    account = db.get(User, recipient)
    if recipient == user.id or account is None or not account.is_active:
        raise HTTPException(409, "There is no available counterpart for this conversation.")
    thread_key = [offer.id, booking_id, *sorted([user.id, recipient])]
    thread_id = sha256(json.dumps(thread_key, separators=(",", ":")).encode()).hexdigest()
    if existing and existing.thread_id != thread_id:
        raise HTTPException(404, "Conversation not available.")
    message = Message(
        thread_id=thread_id,
        offer_id=offer.id,
        booking_id=booking_id,
        sender_user_id=user.id,
        recipient_user_id=recipient,
        body=body.body,
    )
    db.add(message)
    db.commit()
    return message
