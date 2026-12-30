from fastapi import FastAPI, HTTPException

from app.api.v1.router import api_router
from app.db import check_database

app = FastAPI(
    title="Agent Gateway",
    version="0.1.0",
    description="Multi-user, multi-agent task collaboration gateway",
)
app.include_router(api_router, prefix="/api/v1")


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready", tags=["system"])
def ready() -> dict[str, str]:
    try:
        check_database()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ready"}
