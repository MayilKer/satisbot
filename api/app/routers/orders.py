from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.db.models import Conversation, Order, Product
from app.db.session import SessionLocal

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderStatusUpdate(BaseModel):
    status: Literal["confirmed", "cancelled"]


def order_dict(o: Order, title: str, channel: str, external_user_id: str) -> dict:
    price = float(o.price_azn) if o.price_azn is not None else None
    return {
        "id": o.id,
        "status": o.status,
        "title": title,
        "product_id": o.product_id,
        "quantity": o.quantity,
        "price_azn": price,
        "delivery_fee": float(o.delivery_fee) if o.delivery_fee is not None else None,
        "total_azn": (round(price * o.quantity + float(o.delivery_fee or 0), 2) if price is not None else None),
        "customer_name": o.customer_name,
        "phone": o.phone,
        "delivery": o.delivery,
        "address": o.address,
        "comment": o.comment,
        "conversation_id": o.conversation_id,
        "channel": channel,
        "external_user_id": external_user_id,
        "created_at": o.created_at.isoformat(),
    }


@router.get("")
def list_orders(store_id: int, status: str | None = None, limit: int = 100):
    """Заявки магазина, новые сверху. Один запрос с JOIN, без N+1."""
    q = (
        select(Order, Product.title, Conversation.channel, Conversation.external_user_id)
        .join(Product, Product.id == Order.product_id)
        .join(Conversation, Conversation.id == Order.conversation_id)
        .where(Order.store_id == store_id)
        .order_by(Order.created_at.desc())
        .limit(min(limit, 500))
    )
    if status:
        q = q.where(Order.status == status)
    with SessionLocal() as db:
        return [order_dict(*row) for row in db.execute(q).all()]


@router.post("/{order_id}/status")
def set_order_status(order_id: int, body: OrderStatusUpdate):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order.status != "new":
            raise HTTPException(status_code=409, detail=f"Order is already {order.status}")
        order.status = body.status
        db.commit()
        return {"id": order.id, "status": order.status}