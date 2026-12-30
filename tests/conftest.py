import os

os.environ.setdefault("APP_SECRET_KEY", "test-only-secret-key-at-least-32-characters")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
