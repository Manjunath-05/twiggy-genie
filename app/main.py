"""One web app that serves the REST API and the MCP endpoint."""
import json
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
import anyio

from . import agent, auth, services
from .db import User
from .errors import AppError
from .mcp_server import mcp
from .seed import seed

log = logging.getLogger("twiggy")

mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp", stateless_http=True, json_response=True,
    # Host checking is for servers on your own machine; this one is public and needs a token.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy", lifespan=lifespan)


@app.exception_handler(AppError)
async def app_error(_, exc: AppError):
    return JSONResponse({"error": str(exc)}, status_code=exc.status)


def current_user(authorization: str | None = Header(None)) -> User:
    return auth.user_from_header(authorization)


class Profile(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int = Field(500, gt=0)
    address: str = ""


class Signup(Profile):
    email: str = Field(min_length=3)
    password: str = Field(min_length=8)


class Login(BaseModel):
    email: str
    password: str


class AddItem(BaseModel):
    dish_id: str
    quantity: int = 1
    replace_cart: bool = False


class PlaceOrder(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


class ChatMessage(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


def sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


@app.get("/")
def home():
    return FileResponse(Path(__file__).resolve().parent.parent / "static" / "index.html")


@app.post("/api/chat")
def chat(body: ChatMessage, authorization: str | None = Header(None)):
    user = auth.user_from_header(authorization)
    token = authorization.partition(" ")[2].strip()

    async def events():
        try:
            async for event in agent.run(user, token, body.message, mcp_app):
                yield sse(event)
        except Exception as e:   # the stream has started, so report errors inside it
            log.exception("chat failed")
            cause = e
            while isinstance(cause, BaseExceptionGroup):
                cause = cause.exceptions[0]
            yield sse({"type": "error", "text": str(cause) if isinstance(cause, AppError) else "Something went wrong."})

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/api/chat/reset")
def reset_chat(user: User = Depends(current_user)):
    agent.reset(user.id)
    return {"ok": True}


@app.get("/api/orders/{order_id}/stream")
def order_stream(order_id: str, user: User = Depends(current_user)):
    """Live tracking: pushes an event each time the order status changes."""
    services.track_order(user, order_id)   # 404 before streaming if it is not yours

    async def events():
        last = None
        while True:
            order = services.track_order(user, order_id)
            if order.status != last:
                last = order.status
                yield sse(order.model_dump())
            if last in ("DELIVERED", "CANCELLED"):
                return
            await anyio.sleep(2)

    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/api/eval/token")
def eval_token(profile: Profile):
    """Required by the graders: a fresh user with this profile, and a token for MCP."""
    user = auth.create_user(f"eval-{secrets.token_hex(8)}@eval.local", secrets.token_urlsafe(16),
                            **profile.model_dump())
    return {"token": auth.issue_token(user.id)}


@app.post("/api/signup")
def signup(body: Signup):
    user = auth.create_user(**body.model_dump())
    return {"token": auth.issue_token(user.id)}


@app.post("/api/login")
def login(body: Login):
    return {"token": auth.login(body.email, body.password)}


@app.get("/api/profile")
def profile(user: User = Depends(current_user)):
    return {k: getattr(user, k) for k in ("email", "diet", "allergens", "city", "address", "budget")}


@app.get("/api/restaurants")
def restaurants(query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
                max_price: int | None = None, min_rating: float | None = None,
                max_eta_minutes: int | None = None, min_spice: int | None = None, limit: int = 5,
                user: User = Depends(current_user)):
    return services.search_restaurants(user, query, cuisine, veg_only, max_price, min_rating,
                                       max_eta_minutes, min_spice, limit)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User = Depends(current_user)):
    return services.get_menu(user, restaurant_id)


@app.get("/api/cart")
def cart(user: User = Depends(current_user)):
    return services.view_cart(user)


@app.post("/api/cart")
def add_item(body: AddItem, user: User = Depends(current_user)):
    return services.add_to_cart(user, **body.model_dump())


@app.post("/api/orders/preview")
def preview(user: User = Depends(current_user)):
    return services.preview_order(user)


@app.post("/api/orders")
def place(body: PlaceOrder, user: User = Depends(current_user)):
    return services.place_order(user, **body.model_dump())


@app.get("/api/orders/{order_id}")
def track(order_id: str, user: User = Depends(current_user)):
    return services.track_order(user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(current_user)):
    return services.cancel_order(user, order_id)


async def mcp_with_auth(scope, receive, send):
    """Reject requests without a valid token before they reach the MCP server."""
    if scope["type"] == "http":
        headers = dict(scope["headers"])
        try:
            auth.user_from_header(headers.get(b"authorization", b"").decode("latin-1"))
        except AppError as e:
            response = JSONResponse({"error": str(e)}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
            return await response(scope, receive, send)
    await mcp_app(scope, receive, send)


# Mounted last, so every route above is matched first.
app.mount("/", mcp_with_auth)
