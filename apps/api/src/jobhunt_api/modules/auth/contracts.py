"""Domain models and data contracts for master PIN security."""

from pydantic import BaseModel, ConfigDict, Field


class PinStatusResponse(BaseModel):
    """Reports whether master PIN is configured."""

    model_config = ConfigDict(frozen=True)

    is_configured: bool


class PinSetupRequest(BaseModel):
    """Payload to configure initial master PIN."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    pin: str = Field(min_length=4, max_length=4, pattern=r"^\d{4}$")


class PinVerifyRequest(BaseModel):
    """Payload to verify an entered master PIN."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    pin: str = Field(min_length=4, max_length=4, pattern=r"^\d{4}$")


class PinVerifyResponse(BaseModel):
    """Result of master PIN verification."""

    model_config = ConfigDict(frozen=True)

    valid: bool


class PinResetRequest(BaseModel):
    """Payload to update an existing master PIN."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    current_pin: str = Field(min_length=4, max_length=4, pattern=r"^\d{4}$")
    new_pin: str = Field(min_length=4, max_length=4, pattern=r"^\d{4}$")
