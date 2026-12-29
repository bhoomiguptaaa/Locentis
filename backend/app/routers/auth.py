from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.db.auth_project_store import (
    create_project,
    create_user,
    get_user_by_email,
)
from app.models.auth_schemas import (
    AuthTokenResponse,
    LoginRequest,
    ProjectCreateRequest,
    RegisterRequest,
    UserPublic,
)
from app.services.auth_service import (
    create_access_token,
    hash_password,
    require_current_user,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(payload: RegisterRequest) -> AuthTokenResponse:
    """Register a new Locentis user, create a Default Workspace project, and issue a JWT."""
    if get_user_by_email(payload.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "email_already_registered",
                "message": "An account with this email already exists.",
            },
        )

    password_hash = hash_password(payload.password)
    try:
        user = create_user(
            name=payload.name,
            email=payload.email,
            password_hash=password_hash,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "email_already_registered",
                "message": str(exc),
            },
        ) from exc

    create_project(
        user_id=user.id,
        req=ProjectCreateRequest(
            name="Default Workspace",
            description="Starter workspace for saved commercial expansion shortlists.",
        ),
    )

    token, expires_in = create_access_token(user.id, user.email, user.name)
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=expires_in,
        user=user,
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
)
def login_user(payload: LoginRequest) -> AuthTokenResponse:
    """Authenticate an existing user by email and password and issue a Bearer JWT."""
    record = get_user_by_email(payload.email)
    if record is None or not verify_password(
        payload.password, record["password_hash"]
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = UserPublic(
        id=record["id"],
        name=record["name"],
        email=record["email"],
        created_at=record["created_at"],
    )
    token, expires_in = create_access_token(user.id, user.email, user.name)
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=expires_in,
        user=user,
    )


@router.get(
    "/me",
    response_model=UserPublic,
)
def get_current_user_profile(
    current_user: UserPublic = Depends(require_current_user),
) -> UserPublic:
    """Return the authenticated user's profile."""
    return current_user
