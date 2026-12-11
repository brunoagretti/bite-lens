from functools import cache
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bitelens.schemas import Command


@cache
def _iana_timezones() -> set[str]:
    return available_timezones()


class DevLogin(Command):
    handle: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]


class ProfileInput(Command):
    locale: Annotated[str, Field(pattern=r"^[a-z]{2,3}(?:-[A-Z]{2})?$")] = "es-AR"
    timezone: Annotated[str, Field(max_length=64)] = "America/Argentina/Buenos_Aires"
    units: Literal["metric", "imperial"] = "metric"

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        if value not in _iana_timezones():
            raise ValueError("use an IANA time zone")
        return value


class ProfileView(ProfileInput):
    model_config = ConfigDict(from_attributes=True)


class AccountView(BaseModel):
    id: UUID
    profile: ProfileView


class CsrfView(BaseModel):
    csrf_token: str


class SessionView(CsrfView):
    user: AccountView
