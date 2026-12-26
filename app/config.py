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

# LLM settings. Both providers speak the OpenAI chat format, so one client serves either.
if os.getenv("GEMINI_API_KEY"):
    LLM_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
    LLM_API_KEY = os.getenv("GEMINI_API_KEY")
    LLM_MODEL = "gemini-3.5-flash-lite"
elif os.getenv("GROQ_API_KEY"):
    LLM_BASE_URL = "https://api.groq.com/openai/v1"
    LLM_API_KEY = os.getenv("GROQ_API_KEY")
    LLM_MODEL = "openai/gpt-oss-120b"
else:
    LLM_BASE_URL, LLM_API_KEY, LLM_MODEL = "", "", ""
LLM_BASE_URL = os.getenv("LLM_BASE_URL", LLM_BASE_URL)
LLM_API_KEY = os.getenv("LLM_API_KEY", LLM_API_KEY)
LLM_MODEL = os.getenv("LLM_MODEL", LLM_MODEL)
