"""Creates the tables and loads the dataset the first time the app starts."""
import json
from pathlib import Path

from sqlalchemy import func, select

from .db import Base, Dish, Restaurant, Session, engine

DATA = Path(__file__).resolve().parent.parent / "data"


def seed() -> None:
    Base.metadata.create_all(engine)
    with Session.begin() as s:
        if s.scalar(select(func.count()).select_from(Restaurant)):
            return
        s.add_all(Restaurant(**r) for r in json.loads((DATA / "restaurants.json").read_text()))
        s.flush()
        s.add_all(Dish(**d) for d in json.loads((DATA / "dishes.json").read_text()))
