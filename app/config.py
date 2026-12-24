"""All settings come from environment variables (ConfigMap and Secret in Kubernetes)."""
import os

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://quiz:quiz@localhost:5432/quizarena")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
ADMIN_KEY = os.getenv("ADMIN_KEY", "")  # empty means: nobody may add questions
APP_VERSION = os.getenv("APP_VERSION", "dev")
QUESTION_SECONDS = int(os.getenv("QUESTION_SECONDS", "20"))
ROOM_TTL_SECONDS = int(os.getenv("ROOM_TTL_SECONDS", "7200"))
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")  # used in invite links; empty means: the address in the browser

CATEGORIES = ["DevOps", "Machine Learning", "Artificial Intelligence", "Computer Science"]
MIXED = "Mixed"
MAX_PLAYERS = 8
MIN_PLAYERS = 2  # a room for friends starts only when this many have joined
MIN_QUESTIONS, MAX_QUESTIONS, QUESTION_STEP = 10, 100, 5  # the quiz lengths a player can choose
POINTS_PER_CORRECT = 10
