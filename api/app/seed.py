import os

from sqlalchemy import select

from app.db.models import Store
from app.db.session import Base, SessionLocal, engine

MARTHOUSE = {
    "name": "Marthouse",
    "source_type": "mssql",
    "source_url": "MARTHOUSE_DB_URL",  # имя переменной окружения, пароль — только в .env
    "attribute_schema": {
        "concentration": {"type": "enum", "values": ["EDP", "EDT", "EDC"], "label_ru": "концентрация"},
        "gender": {"type": "enum", "values": ["female", "male", "unisex"], "label_ru": "для кого"},
        "release_year": {"type": "number", "label_ru": "год выпуска"},
    },
    "languages": ["az", "ru"],
    "delivery_rules": {
        "pickup": {"fee": 0, "days": "bu gün / сегодня"},
        "courier": {"fee": 5, "free_from": 100, "days": "1 iş günü / 1 рабочий день"},
        "region": {"fee_min": 7, "fee_max": 12, "days": "2–4 iş günü / 2–4 рабочих дня"},
    },
    "operator_chat_id": os.environ.get("OPERATOR_CHAT_ID"),
}


def main():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not db.scalar(select(Store).where(Store.name == MARTHOUSE["name"])):
            db.add(Store(**MARTHOUSE))
            db.commit()
            print("Store created")
        else:
            print("Store already exists")


if __name__ == "__main__":
    main()