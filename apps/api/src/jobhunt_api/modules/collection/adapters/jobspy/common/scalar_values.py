"""Convert pandas/NumPy scalars into deliberately supported Python values."""

from datetime import date, datetime
from typing import cast

import numpy as np
import pandas as pd

from ....contracts import InvalidJobPostingError, JobSourceName

ScalarValue = str | int | float | bool | date | datetime | None


def read_optional_scalar(
    value: object,
    field_name: str,
    source: JobSourceName,
) -> ScalarValue:
    """Read a scalar/missing value; reject structured or unsupported input."""

    if isinstance(value, np.datetime64):
        return _read_numpy_datetime(value)
    if isinstance(value, np.generic):
        value = value.item()
    if value is None:
        return None
    if isinstance(value, datetime):
        return None if pd.isna(value) else value
    if isinstance(value, date):
        return value
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return None if pd.isna(value) else value
    if pd.isna(value) is True:
        return None
    raise InvalidJobPostingError(source, f"{field_name} has an unsupported value.")


def _read_numpy_datetime(value: np.datetime64) -> datetime | None:
    if np.isnat(value):
        return None
    return cast("datetime", pd.Timestamp(value).to_pydatetime())
