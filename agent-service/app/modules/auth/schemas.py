import re
import unicodedata

from pydantic import BaseModel, Field, field_validator

from .models import User

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_\-一-鿿]+$")


def normalize_username(value: str) -> str:
    return unicodedata.normalize("NFKC", value.strip())


class RegisterRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=160)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)
    invite_code: str | None = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        # 先规范化再计数：避免用首尾空白凑长度，也让全角输入落到同一唯一性空间
        value = normalize_username(value)
        if not 2 <= len(value) <= 32:
            raise ValueError("用户名需为 2-32 个字符")
        if not _USERNAME_RE.match(value):
            raise ValueError("用户名只能包含中文、字母、数字、下划线或连字符")
        return value

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not _EMAIL_RE.match(value):
            raise ValueError("邮箱格式不正确")
        return value


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str) -> str:
        return normalize_username(value)


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    displayName: str | None = None
    emailVerified: bool = False


class CsrfResponse(BaseModel):
    csrf_token: str


class EmailVerificationConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=200)


class PasswordResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=160)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not _EMAIL_RE.match(value):
            raise ValueError("邮箱格式不正确")
        return value


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)


def to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        displayName=user.display_name,
        emailVerified=getattr(user, "email_verified_at", None) is not None,
    )
