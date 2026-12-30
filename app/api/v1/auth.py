from fastapi import APIRouter, Request, Response

from app.dependencies import CurrentUser, DbSession
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, UserResponse
from app.services.auth import login_user, logout_user, register_user

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", response_model=UserResponse, status_code=201)
def register(payload: RegisterRequest, response: Response, db: DbSession) -> User:
    """Open registration. Every new account is a regular user."""
    return register_user(db, payload, response)


@router.post("/login", response_model=UserResponse)
def login(payload: LoginRequest, response: Response, db: DbSession) -> User:
    return login_user(db, payload, response)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DbSession) -> Response:
    token = request.cookies.get("ag_session")
    authorization = request.headers.get("authorization", "")
    if not token and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    logout_user(db, token, response)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser) -> User:
    return user
