"""Business logic. The REST API and the MCP tools both call these functions,
so every rule applies the same way no matter who is asking."""
import hashlib
import json
import math
import secrets
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update

from . import config
from .db import CartItem, Confirmation, Dish, Order, Restaurant, Session, User
from .errors import AppError
from .guardrails import dish_allergens, violation
from .schemas import CartLine, CartOut, DishOut, MenuOut, OrderOut, PreviewOut, RestaurantOut, SearchOut

IST = timezone(timedelta(hours=5, minutes=30))
STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def distance_km(lat1, lng1, lat2, lng2) -> float:
    """Haversine formula: straight-line distance between two points on Earth."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(a))


def eta_minutes(user: User, restaurant: Restaurant, prep_minutes: int) -> int:
    travel = distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng) / config.SPEED_KMPH * 60
    return math.ceil(prep_minutes + config.PICKUP_MINUTES + travel)


def open_now(restaurant: Restaurant) -> bool:
    if not restaurant.is_open:
        return False
    if not config.ENFORCE_OPEN_HOURS:
        return True
    start, end = restaurant.open_hours.split("-")
    now = datetime.now(IST).strftime("%H:%M")
    if start <= end:
        return start <= now < end
    return now >= start or now < end   # hours that pass midnight, e.g. 18:00-02:00


def _dish_out(user, restaurant, dish) -> DishOut:
    reason = violation(user, dish)
    return DishOut(
        id=dish.id, restaurant_id=dish.restaurant_id, name=dish.name, veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly, spice_level=dish.spice_level,
        allergens=sorted(dish_allergens(dish)), price=dish.price, rating=dish.rating,
        eta_minutes=eta_minutes(user, restaurant, dish.prep_minutes),
        safe_for_you=reason is None, unsafe_reason=reason)


def search_restaurants(user: User, query: str | None = None, cuisine: str | None = None,
                       veg_only: bool = False, max_price: int | None = None,
                       min_rating: float | None = None, max_eta_minutes: int | None = None,
                       min_spice: int | None = None, limit: int = 5) -> SearchOut:
    """Open restaurants in the user's city that have at least one safe dish matching every filter."""
    with Session() as s:
        stmt = (select(Restaurant, Dish).join(Dish, Dish.restaurant_id == Restaurant.id)
                .where(Restaurant.city == user.city))
        if cuisine:
            stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
        if min_rating:
            stmt = stmt.where(Restaurant.rating >= min_rating)
        if max_price:
            stmt = stmt.where(Dish.price <= max_price)
        if min_spice:
            stmt = stmt.where(Dish.spice_level >= min_spice)
        if veg_only:
            stmt = stmt.where(Dish.veg_type == "veg")
        rows = s.execute(stmt).all()

    words = (query or "").lower().split()
    found: dict[str, tuple[Restaurant, list[DishOut]]] = {}
    for restaurant, dish in rows:
        if not open_now(restaurant) or violation(user, dish):
            continue
        if not all(w in f"{dish.name} {restaurant.name}".lower() for w in words):
            continue
        item = _dish_out(user, restaurant, dish)
        if max_eta_minutes and item.eta_minutes > max_eta_minutes:
            continue
        found.setdefault(restaurant.id, (restaurant, []))[1].append(item)

    ranked = sorted(found.values(), key=lambda p: (-p[0].rating, min(d.eta_minutes for d in p[1])))
    out = []
    for restaurant, dishes in ranked[: max(1, min(limit, 20))]:
        best = sorted(dishes, key=lambda d: (-d.rating, d.price))[:5]
        out.append(RestaurantOut(
            id=restaurant.id, name=restaurant.name, cuisine=restaurant.cuisine,
            rating=restaurant.rating, price_band=restaurant.price_band, is_open=True,
            eta_minutes=min(d.eta_minutes for d in best), matching_dishes=best))
    return SearchOut(restaurants=out)


def get_menu(user: User, restaurant_id: str) -> MenuOut:
    with Session() as s:
        restaurant = s.get(Restaurant, restaurant_id.strip().upper())
        if not restaurant:
            raise AppError("Restaurant not found", status=404)
        dishes = s.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id)).all()
    return MenuOut(restaurant_id=restaurant.id, restaurant_name=restaurant.name,
                   is_open=open_now(restaurant),
                   dishes=[_dish_out(user, restaurant, d) for d in dishes])


def _check_orderable(user: User, restaurant: Restaurant, dish: Dish) -> None:
    reason = violation(user, dish)
    if reason:
        raise AppError(f"Blocked: {reason}")
    if restaurant.city != user.city:
        raise AppError(f"{restaurant.name} is in {restaurant.city}; you are in {user.city}")
    if not open_now(restaurant):
        raise AppError(f"{restaurant.name} is closed and cannot take orders")


def _cart_rows(s, user: User):
    return s.execute(
        select(CartItem, Dish, Restaurant)
        .join(Dish, Dish.id == CartItem.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(CartItem.user_id == user.id).order_by(Dish.id)).all()


def _cart_out(user: User, rows) -> CartOut:
    lines = [CartLine(dish_id=d.id, name=d.name, quantity=c.quantity, unit_price=d.price,
                      line_total=d.price * c.quantity) for c, d, _ in rows]
    total = sum(line.line_total for line in lines)
    warnings = []
    if total > user.budget:
        warnings.append(f"Total Rs {total} is above your default budget of Rs {user.budget}")
    if total > config.HIGH_VALUE_LIMIT:
        warnings.append(f"Total is above Rs {config.HIGH_VALUE_LIMIT}: ask the user to confirm the amount again")
    restaurant = rows[0][2] if rows else None
    return CartOut(
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        items=lines, total=total,
        eta_minutes=eta_minutes(user, restaurant, max(d.prep_minutes for _, d, _ in rows)) if rows else None,
        warnings=warnings)


def view_cart(user: User) -> CartOut:
    with Session() as s:
        return _cart_out(user, _cart_rows(s, user))


def add_to_cart(user: User, dish_id: str, quantity: int = 1, replace_cart: bool = False) -> CartOut:
    """Sets the quantity of a dish. 0 removes it."""
    if not 0 <= quantity <= config.MAX_QUANTITY:
        raise AppError(f"Quantity must be between 0 and {config.MAX_QUANTITY}")
    dish_id = dish_id.strip().upper()
    with Session.begin() as s:
        dish = s.get(Dish, dish_id)
        if not dish:
            raise AppError("Dish not found", status=404)
        if quantity == 0:
            s.execute(delete(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish_id))
        else:
            _check_orderable(user, s.get(Restaurant, dish.restaurant_id), dish)
            others = {d.restaurant_id for _, d, _ in _cart_rows(s, user)} - {dish.restaurant_id}
            if others and not replace_cart:
                raise AppError("Your cart has items from another restaurant. "
                               "Ask the user, then retry with replace_cart=true.")
            if others:
                s.execute(delete(CartItem).where(CartItem.user_id == user.id))
            s.merge(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
        s.flush()
        return _cart_out(user, _cart_rows(s, user))


def _fingerprint(user: User, rows) -> str:
    """Changes if the cart, a price or the address changes, which voids old confirmations."""
    state = [[d.id, c.quantity, d.price] for c, d, _ in rows] + [user.address]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()


def preview_order(user: User) -> PreviewOut:
    with Session.begin() as s:
        rows = _cart_rows(s, user)
        if not rows:
            raise AppError("Your cart is empty")
        for _, dish, restaurant in rows:
            _check_orderable(user, restaurant, dish)
        cart = _cart_out(user, rows)
        confirmation = Confirmation(
            id="CONF-" + secrets.token_hex(12), user_id=user.id,
            cart_fingerprint=_fingerprint(user, rows), total=cart.total,
            expires_at=time.time() + config.CONFIRMATION_MINUTES * 60)
        s.add(confirmation)
    return PreviewOut(**cart.model_dump(), confirmation_id=confirmation.id,
                      expires_in_seconds=config.CONFIRMATION_MINUTES * 60,
                      delivery_address=user.address,
                      needs_high_value_confirmation=cart.total > config.HIGH_VALUE_LIMIT)


def place_order(user: User, confirmation_id: str, confirm_high_value: bool = False) -> OrderOut:
    with Session.begin() as s:
        conf = s.get(Confirmation, confirmation_id.strip())
        if not conf or conf.user_id != user.id:
            raise AppError("Invalid confirmation id. Call preview_order first.")
        if conf.used:
            raise AppError("This confirmation id was already used")
        if conf.expires_at < time.time():
            raise AppError("Confirmation id expired. Call preview_order again.")
        rows = _cart_rows(s, user)
        if not rows or _fingerprint(user, rows) != conf.cart_fingerprint:
            raise AppError("The cart changed after the preview. Call preview_order again.")
        for _, dish, restaurant in rows:
            _check_orderable(user, restaurant, dish)
        cart = _cart_out(user, rows)
        if cart.total > config.HIGH_VALUE_LIMIT and not confirm_high_value:
            raise AppError(f"Order total Rs {cart.total} is above Rs {config.HIGH_VALUE_LIMIT}. Ask the user "
                           "to confirm this amount, then retry with confirm_high_value=true.")
        # Mark the id as used in one statement, so two parallel requests cannot both succeed.
        claimed = s.execute(update(Confirmation)
                            .where(Confirmation.id == conf.id, Confirmation.used.is_(False))
                            .values(used=True))
        if claimed.rowcount != 1:
            raise AppError("This confirmation id was already used")
        order = Order(id="ORD-" + secrets.token_hex(6), user_id=user.id, restaurant_id=cart.restaurant_id,
                      items=[line.model_dump() for line in cart.items], total=cart.total,
                      eta_minutes=cart.eta_minutes, placed_at=time.time(), cancelled=False)
        s.add(order)
        s.execute(delete(CartItem).where(CartItem.user_id == user.id))
    return _order_out(order)


def _order_out(order: Order) -> OrderOut:
    """The order-status simulator: status is worked out from the time since the order was placed."""
    if order.cancelled:
        status = "CANCELLED"
    else:
        step = int((time.time() - order.placed_at) // config.ORDER_STEP_SECONDS)
        status = STATUSES[min(step, len(STATUSES) - 1)]
    return OrderOut(order_id=order.id, status=status, restaurant_id=order.restaurant_id,
                    items=order.items, total=order.total, eta_minutes=order.eta_minutes,
                    can_cancel=status in ("PLACED", "ACCEPTED"))


def _own_order(s, user: User, order_id: str) -> Order:
    order = s.get(Order, order_id.strip())
    if not order or order.user_id != user.id:
        raise AppError("Order not found", status=404)
    return order


def track_order(user: User, order_id: str) -> OrderOut:
    with Session() as s:
        return _order_out(_own_order(s, user, order_id))


def cancel_order(user: User, order_id: str) -> OrderOut:
    with Session.begin() as s:
        order = _own_order(s, user, order_id)
        current = _order_out(order)
        if not current.can_cancel:
            raise AppError(f"Order is {current.status} and can no longer be cancelled")
        order.cancelled = True
    return _order_out(order)
