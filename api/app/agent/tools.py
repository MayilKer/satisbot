import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db.models import Conversation, Order, Product, Store
from app.db.session import SessionLocal
from app.schemas.search import SearchFilters
from app.services.customers import get_or_create_customer, remember_contacts
from app.services.faq import search_faq
from app.services.notify import notify_new_order
from app.services.pricing import quote
from app.services.search import search_products

PHONE_RE = re.compile(r"^\+994(10|50|51|55|60|70|77|99)\d{7}$")
DUPLICATE_WINDOW = timedelta(minutes=10)
SAVED = "saved"  # модель передаёт это слово вместо телефона/адреса из профиля


def normalize_phone(raw: str) -> str | None:
    """'050 123-45-67' -> '+994501234567'. None, если номер неверный."""
    digits = re.sub(r"[^\d+]", "", raw)
    if digits.startswith("0"):
        digits = "+994" + digits[1:]
    elif digits.startswith("994"):
        digits = "+" + digits
    return digits if PHONE_RE.match(digits) else None


def is_saved(value: str | None) -> bool:
    return (value or "").strip().lower() == SAVED


class SearchProductsInput(BaseModel):
    query_ru: str = Field(description="Что ищет покупатель, на русском: характер аромата, ноты, повод, бренд. Без цены и пола — они идут в фильтры")
    gender: Literal["female", "male", "unisex"] | None = Field(None, description="Для кого аромат, если покупатель сказал явно")
    concentration: Literal["EDP", "EDT", "EDC", "Parfum"] | None = Field(None, description="Концентрация, если покупатель назвал явно")
    min_price: float | None = Field(None, description="Минимальная цена в AZN")
    max_price: float | None = Field(None, description="Максимальная цена в AZN")


class GetProductInput(BaseModel):
    product_id: int = Field(description="id товара из результатов search_products")


class FaqLookupInput(BaseModel):
    question: str = Field(description="Вопрос покупателя о доставке, оплате, возврате, оригинальности, режиме работы и т.п.")


Delivery = Literal["pickup", "courier", "region"]


class PreviewOrderInput(BaseModel):
    product_id: int = Field(description="id товара из search_products или get_product")
    quantity: int = Field(1, description="количество, от 1 до 5")
    delivery: Delivery = Field(description="pickup — самовывоз, courier — курьер по Баку, region — доставка в регионы")


class CreateOrderInput(BaseModel):
    product_id: int = Field(description="id товара из search_products или get_product")
    quantity: int = Field(1, description="количество, от 1 до 5")
    customer_name: str = Field(description="имя покупателя")
    phone: str = Field(description="телефон, как его написал покупатель, или 'saved', если покупатель подтвердил сохранённый номер из профиля")
    delivery: Delivery = Field(description="pickup — самовывоз, courier — курьер по Баку, region — доставка в регионы")
    address: str | None = Field(None, description="адрес для courier/region, или 'saved', если покупатель подтвердил сохранённый адрес из профиля")
    comment: str | None = Field(None, description="пожелания покупателя")


def build_tools(store_id: int, thread_id: str | None = None) -> list:
    """Фабрика: tools «привязаны» к магазину и диалогу. store_id и thread_id модель не видит и подменить не может."""

    @tool("search_products", args_schema=SearchProductsInput)
    def search_products_tool(query_ru: str, gender=None, concentration=None,
                             min_price=None, max_price=None) -> list | dict:
        """Ищет духи в каталоге магазина по описанию и фильтрам. Возвращает до 5 товаров с актуальной ценой и наличием.
        Используй, когда покупатель ищет аромат или уточняет поиск."""
        try:
            filters = SearchFilters(gender=gender, concentration=concentration,
                                    min_price=min_price, max_price=max_price)
            with SessionLocal() as db:
                hits = search_products(db, store_id, query_ru, filters)
            if not hits:
                return {"result": "Ничего не найдено. Предложи покупателю смягчить условия: цену, пол или описание."}
            return [h.model_dump(exclude={"score"}) for h in hits]
        except Exception as e:
            return {"error": f"Поиск временно недоступен ({type(e).__name__}). Извинись и предложи позвать менеджера."}

    @tool("get_product", args_schema=GetProductInput)
    def get_product_tool(product_id: int) -> dict:
        """Подробности о товаре: описание, ноты, цена, старая цена, наличие.
        Используй перед тем, как называть цену или отвечать на детальный вопрос о конкретном аромате."""
        with SessionLocal() as db:
            p = db.get(Product, product_id)
            if p is None or p.store_id != store_id:
                return {"error": f"Товар {product_id} не найден в этом магазине"}
            attrs = p.attributes or {}
            return {
                "product_id": p.id,
                "title": p.title,
                "brand": p.brand,
                "price_azn": float(p.price_azn) if p.price_azn is not None else None,
                "old_price_azn": float(p.old_price_azn) if p.old_price_azn is not None else None,
                "price_is_demo": bool(attrs.get("price_is_demo")),
                "in_stock": p.in_stock,
                "attributes": attrs,
                "description": (p.description or "")[:1000],
                "image_urls": (p.image_urls or [])[:3],
            }

    @tool("faq_lookup", args_schema=FaqLookupInput)
    def faq_lookup_tool(question: str) -> list | dict:
        """Ищет ответ в FAQ магазина: доставка, оплата, рассрочка, возврат, оригинальность, тестеры, упаковка, контакты, самовывоз.
        Отвечай покупателю только на основе найденного; если ответа нет — предложи менеджера."""
        try:
            return search_faq(store_id, question)
        except Exception as e:
            return {"error": f"FAQ временно недоступен ({type(e).__name__})"}

    @tool("preview_order", args_schema=PreviewOrderInput)
    def preview_order_tool(product_id: int, delivery: str, quantity: int = 1) -> dict:
        """Считает итог заказа: цена × количество + доставка, срок доставки, сколько осталось до бесплатной доставки.
        Вызывай ПЕРЕД итоговой сводкой заказа. Все суммы в сводке бери только отсюда — сам ничего не считай."""
        if not 1 <= quantity <= 5:
            return {"error": "Количество должно быть от 1 до 5"}
        with SessionLocal() as db:
            p = db.get(Product, product_id)
            if p is None or p.store_id != store_id:
                return {"error": f"Товар {product_id} не найден в этом магазине"}
            store = db.get(Store, store_id)
            result = quote(store.delivery_rules or {}, p.price_azn, quantity, delivery)
            result["title"] = p.title
            result["in_stock"] = p.in_stock
            return result

    @tool("create_order_request", args_schema=CreateOrderInput)
    def create_order_request_tool(product_id: int, customer_name: str, phone: str, delivery: str,
                                  quantity: int = 1, address: str | None = None,
                                  comment: str | None = None) -> dict:
        """Создаёт заявку на заказ. Вызывай ТОЛЬКО после того, как покупатель явно
        подтвердил товар, количество, имя, телефон и способ получения."""
        # 1. Проверки без БД: дёшево и быстро
        if thread_id is None:
            return {"error": "Заказ можно оформить только внутри диалога"}
        if not 1 <= quantity <= 5:
            return {"error": "Количество должно быть от 1 до 5"}
        if not customer_name.strip():
            return {"error": "Нужно имя покупателя"}
        if not is_saved(phone):
            phone_norm = normalize_phone(phone)
            if phone_norm is None:
                return {"error": "Неверный телефон. Нужен азербайджанский номер, например 050 123 45 67"}

        with SessionLocal() as db:
            # 2. Товар есть, он из ЭТОГО магазина и в наличии
            p = db.get(Product, product_id)
            if p is None or p.store_id != store_id:
                return {"error": f"Товар {product_id} не найден в этом магазине"}
            if not p.in_stock:
                return {"error": f"«{p.title}» сейчас нет в наличии. Предложи похожий аромат."}

            # 3. Диалог и профиль покупателя
            conv = db.scalar(select(Conversation).where(Conversation.thread_id == thread_id))
            if conv is None:
                return {"error": "Диалог не найден"}
            customer = get_or_create_customer(db, conv)

            # 4. 'saved' -> берём из профиля. Полный номер модель не видит и не повторяет
            if is_saved(phone):
                if not customer.phone:
                    return {"error": "Сохранённого телефона нет. Спроси номер у покупателя."}
                phone_norm = customer.phone
            if is_saved(address):
                if not customer.address:
                    return {"error": "Сохранённого адреса нет. Спроси адрес у покупателя."}
                address = customer.address
            if delivery in ("courier", "region") and not (address or "").strip():
                return {"error": "Для доставки нужен адрес"}

            # 5. Итог считает код (тот же quote, что в preview_order) — модель цифры не передаёт
            store = db.get(Store, store_id)
            q = quote(store.delivery_rules or {}, p.price_azn, quantity, delivery)
            if "error" in q:
                return q

            # 6. Защита от дублей — та же заявка за последние 10 минут
            since = datetime.now(timezone.utc) - DUPLICATE_WINDOW
            dup = db.scalar(
                select(Order).where(
                    Order.conversation_id == conv.id,
                    Order.product_id == p.id,
                    Order.status == "new",
                    Order.created_at >= since,
                )
            )
            if dup is not None:
                return {
                    "order_id": dup.id,
                    "title": p.title,
                    "status": dup.status,
                    "duplicate": True,
                    "message": "Такая заявка уже создана. Не создавай новую, просто напомни номер.",
                }

            # 7. Заявка (цена и доставка из БД, а не от модели) + запоминаем контакты в профиле
            clean_address = (address or "").strip() or None
            needs_address = delivery in ("courier", "region")
            order = Order(
                store_id=store_id,
                conversation_id=conv.id,
                product_id=p.id,
                quantity=quantity,
                price_azn=p.price_azn,
                delivery_fee=q.get("delivery_fee_azn"),  # None для region: сумму уточнит менеджер
                customer_name=customer_name.strip(),
                phone=phone_norm,
                delivery=delivery,
                address=clean_address if needs_address else None,
                comment=(comment or "").strip() or None,
            )
            db.add(order)
            remember_contacts(customer, customer_name.strip(), phone_norm,
                              clean_address if needs_address else None)
            db.commit()
            notify_new_order(store, conv, order, p.title)

            return {
                "order_id": order.id,
                "title": p.title,
                **{k: v for k, v in q.items() if k != "delivery_days"},
                "status": "new",
                "message": "Заявка создана. Менеджер свяжется для подтверждения.",
            }

    return [search_products_tool, get_product_tool, faq_lookup_tool, preview_order_tool, create_order_request_tool]