"""All settings in one place. Every value can be overridden with an environment variable."""
import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./twiggy.db")
# Neon gives a "postgresql://" URL; SQLAlchemy needs the driver named explicitly.
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

TOKEN_DAYS = 7
CONFIRMATION_MINUTES = 10
HIGH_VALUE_LIMIT = 2000      # rupees; above this the user is asked a second time
MAX_QUANTITY = 20            # per dish
ORDER_STEP_SECONDS = int(os.getenv("ORDER_STEP_SECONDS", "30"))
SPEED_KMPH = 20              # assumed city delivery speed
PICKUP_MINUTES = 5
# The is_open flag is always enforced. Opening hours are optional, so that
# automated tests run at night are not refused by every restaurant.
ENFORCE_OPEN_HOURS = os.getenv("ENFORCE_OPEN_HOURS", "false").lower() == "true"
