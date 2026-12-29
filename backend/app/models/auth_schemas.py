from __future__ import annotations

import re
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.models.schemas import BusinessCategory

_BASIC_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_and_validate_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not _BASIC_EMAIL_RE.match(cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


class RegisterRequest(BaseModel):
    """Payload to register a new Locentis user account."""

    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        return _normalize_and_validate_email(value)


class LoginRequest(BaseModel):
    """Payload to authenticate an existing user by email and password."""

    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        return _normalize_and_validate_email(value)


class UserPublic(BaseModel):
    """Public user profile returned to the frontend (never exposes password hash)."""

    id: str
    name: str
    email: str
    created_at: str


class AuthTokenResponse(BaseModel):
    """Bearer JWT access token response paired with the public user profile."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in_seconds: int
    user: UserPublic


class ProjectCreateRequest(BaseModel):
    """Payload to create a saved expansion project workspace scoped to the user."""

    name: str = Field(..., min_length=2, max_length=100)
    description: str = Field(default="", max_length=500)
    city_slug: Optional[str] = Field(default=None, max_length=40)
    default_category: Optional[BusinessCategory] = None
    target_monthly_rent_inr: Optional[float] = Field(
        default=None, gt=0, le=5_000_000
    )

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Project name must be at least 2 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("city_slug")
    @classmethod
    def _clean_city_slug(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        return cleaned or None


class ProjectUpdateRequest(BaseModel):
    """Partial update payload for an existing user project."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    city_slug: Optional[str] = Field(default=None, max_length=40)
    default_category: Optional[BusinessCategory] = None
    target_monthly_rent_inr: Optional[float] = Field(
        default=None, gt=0, le=5_000_000
    )

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Project name must be at least 2 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip()

    @field_validator("city_slug")
    @classmethod
    def _clean_city_slug(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        return cleaned or None


class ProjectSummary(BaseModel):
    """Saved expansion project metadata including scoped shortlist site count."""

    id: str
    user_id: str
    name: str
    description: str = ""
    city_slug: Optional[str] = None
    default_category: Optional[str] = None
    target_monthly_rent_inr: Optional[float] = None
    site_count: int = 0
    created_at: str
    updated_at: str


class ProjectListResponse(BaseModel):
    """List of saved expansion projects owned by the authenticated user."""

    projects: List[ProjectSummary] = Field(default_factory=list)
    total: int
