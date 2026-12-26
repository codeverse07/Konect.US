from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(..., min_length=1, max_length=120)
    website_url: Optional[str] = Field(None, max_length=255)  # Honeypot trap for bots


class RegisterResponse(BaseModel):
    user_id: str
    email: str
    username: str
    is_verified: bool
    verification_token_preview: Optional[str] = None  # Returned only when SMTP is not configured
    message: str


class LoginRequest(BaseModel):
    email_or_username: str = Field(..., min_length=2)
    password: str = Field(..., min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user_id: str
    username: str
    is_verified: bool
    onboarding_completed: bool


class VerifyEmailRequest(BaseModel):
    token: str = Field(..., min_length=8)


class ResendVerificationRequest(BaseModel):
    email_or_username: str = Field(..., min_length=2)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=8)
    new_password: str = Field(..., min_length=8, max_length=128)


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1)
    confirmation_text: str = Field(..., pattern=r"^DELETE$")
