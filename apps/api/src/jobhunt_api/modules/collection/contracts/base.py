"""Small validation primitives shared by collection contracts."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CollectionContract(BaseModel):
    """Reject accidental field additions at every public contract boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)
