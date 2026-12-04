from datetime import datetime
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator


class LinkCreate(BaseModel):
    original_url: str = Field(max_length=2048)

    @field_validator("original_url")
    @classmethod
    def validate_original_url(cls, value: str) -> str:
        try:
            parsed_url = urlsplit(value)
            hostname = parsed_url.hostname
        except ValueError as exc:
            raise ValueError("URL must be a valid HTTP or HTTPS URL with a host.") from exc

        if parsed_url.scheme.lower() not in {"http", "https"} or not hostname:
            raise ValueError("URL must be a valid HTTP or HTTPS URL with a host.")

        return value


class LinkCreated(BaseModel):
    short_code: str
    short_url: str


class LinkRead(BaseModel):
    short_code: str
    original_url: str
    created_at: datetime
    expires_at: datetime | None
    is_active: bool
