"""Runtime setting validation."""
import os
import re


def _size_setting(name: str, default: str, separator: str) -> str:
    value = os.getenv(name, default).strip()

    if not re.fullmatch(
        rf"[1-9][0-9]*{re.escape(separator)}[1-9][0-9]*",
        value,
    ):
        raise ValueError(
            f"{name} must be specified as width{separator}height "
            "using positive integers"
        )

    return value
