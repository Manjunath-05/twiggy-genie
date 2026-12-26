"""Sign up, log in and bearer tokens."""
import hashlib
import hmac
import secrets
import time

from sqlalchemy import func, select

from . import config
from .db import Restaurant, Session, Token, User
from .errors import AppError

DIETS = {"veg", "jain", "eggetarian", "nonveg"}
ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split("$")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def normalise_allergens(allergens: list[str]) -> list[str]:
    """An unknown allergen is rejected, never silently ignored."""
    cleaned = []
    for a in allergens:
        key = a.strip().lower().replace(" ", "_").replace("-", "_")
        key = {"peanuts": "peanut", "nuts": "tree_nut", "tree_nuts": "tree_nut", "milk": "dairy",
               "lactose": "dairy", "wheat": "gluten", "eggs": "egg", "soya": "soy",
               "prawn": "shellfish", "prawns": "shellfish"}.get(key, key)
        if key not in ALLERGENS:
            raise AppError(f"Unknown allergen '{a}'. Choose from: {', '.join(sorted(ALLERGENS))}")
        cleaned.append(key)
    return sorted(set(cleaned))


def city_centre(s, city: str) -> tuple[str, float, float]:
    """Default delivery point: the average location of that city's restaurants."""
    row = s.execute(
        select(Restaurant.city, func.avg(Restaurant.lat), func.avg(Restaurant.lng))
        .where(func.lower(Restaurant.city) == city.strip().lower())
        .group_by(Restaurant.city)
    ).first()
    if not row:
        raise AppError(f"Twiggy does not deliver in '{city}'")
    return row[0], float(row[1]), float(row[2])


def create_user(email: str, password: str, diet: str, allergens: list[str], city: str,
                budget: int = 500, address: str = "") -> User:
    diet = diet.strip().lower().replace("-", "")
    if diet not in DIETS:
        raise AppError(f"diet must be one of: {', '.join(sorted(DIETS))}")
    email = email.strip().lower()
    with Session.begin() as s:
        if s.scalar(select(User).where(User.email == email)):
            raise AppError("That email is already registered")
        city_name, lat, lng = city_centre(s, city)
        user = User(email=email, password_hash=hash_password(password), diet=diet,
                    allergens=normalise_allergens(allergens), city=city_name, lat=lat, lng=lng,
                    budget=budget, address=address or f"{city_name} city centre")
        s.add(user)
    return user


def issue_token(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with Session.begin() as s:
        s.add(Token(token_hash=_sha(token), user_id=user_id,
                    expires_at=time.time() + config.TOKEN_DAYS * 86400))
    return token


def login(email: str, password: str) -> str:
    with Session() as s:
        user = s.scalar(select(User).where(User.email == email.strip().lower()))
    if not user or not check_password(password, user.password_hash):
        raise AppError("Wrong email or password", status=401)
    return issue_token(user.id)


def user_from_header(authorization: str | None) -> User:
    """Turns 'Bearer <token>' into a user. Used by both the REST API and MCP."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() == "bearer" and token:
        with Session() as s:
            row = s.get(Token, _sha(token.strip()))
            if row and row.expires_at > time.time():
                return s.get(User, row.user_id)
    raise AppError("Missing or invalid bearer token", status=401)
