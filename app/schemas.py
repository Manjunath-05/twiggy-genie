"""Typed outputs. FastAPI and the MCP SDK both build JSON schemas from these."""
from pydantic import BaseModel


class RestaurantOut(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    eta_minutes: int
    matching_dishes: list["DishOut"] = []


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    rating: float
    eta_minutes: int
    safe_for_you: bool
    unsafe_reason: str | None = None


class SearchOut(BaseModel):
    restaurants: list[RestaurantOut]


class MenuOut(BaseModel):
    restaurant_id: str
    restaurant_name: str
    is_open: bool
    dishes: list[DishOut]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    total: int
    eta_minutes: int | None
    warnings: list[str]


class PreviewOut(CartOut):
    confirmation_id: str
    expires_in_seconds: int
    delivery_address: str
    needs_high_value_confirmation: bool


class OrderOut(BaseModel):
    order_id: str
    status: str
    restaurant_id: str
    items: list[CartLine]
    total: int
    eta_minutes: int
    can_cancel: bool
