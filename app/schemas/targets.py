from datetime import datetime
from typing import Optional
from pydantic import BaseModel, HttpUrl, field_validator
from app.models import HttpMethod


class TargetBase(BaseModel):
    url:                     str
    method:                  HttpMethod
    headers:                 Optional[dict]  = None
    body:                    Optional[dict]  = None
    timeout_connect_seconds: float           = 5.0
    timeout_read_seconds:    float           = 10.0
    timeout_total_seconds:   float           = 30.0

    @field_validator("url")
    @classmethod
    def url_must_be_http(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("url must start with http:// or https://")
        return v

    @field_validator("timeout_total_seconds")
    @classmethod
    def total_must_exceed_parts(cls, v: float, info) -> float:
        connect = info.data.get("timeout_connect_seconds", 5.0)
        read    = info.data.get("timeout_read_seconds", 10.0)
        if v < connect or v < read:
            raise ValueError(
                "timeout_total_seconds must be >= connect and read timeouts"
            )
        return v


class TargetCreate(TargetBase):
    pass


class TargetUpdate(BaseModel):
    """All fields optional — supports partial updates via PATCH."""
    url:                     Optional[str]        = None
    method:                  Optional[HttpMethod] = None
    headers:                 Optional[dict]       = None
    body:                    Optional[dict]       = None
    timeout_connect_seconds: Optional[float]      = None
    timeout_read_seconds:    Optional[float]      = None
    timeout_total_seconds:   Optional[float]      = None


class TargetResponse(TargetBase):
    id:         int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}  # allows ORM model → schema


class TargetListResponse(BaseModel):
    items:   list[TargetResponse]
    total:   int
    page:    int
    limit:   int