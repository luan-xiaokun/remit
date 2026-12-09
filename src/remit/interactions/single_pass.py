"""The selected single-pass reconstruction request (prompt, schema and settings)."""

from __future__ import annotations

from remit.settings import (
    INTERACTION_MAX_OUTPUT_TOKENS,
    MODEL,
    REASONING_EFFORT,
)

from .common import canonical
from .contract import Reconstruction
from .instructions import PROMPT
from .provider import response_schema


def request_for(payload):
    return {
        "model": MODEL,
        "reasoning": {"effort": REASONING_EFFORT},
        "store": False,
        "max_output_tokens": INTERACTION_MAX_OUTPUT_TOKENS,
        "input": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": canonical(payload).decode()},
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "Reconstruction",
                "strict": True,
                "schema": response_schema(Reconstruction, payload),
            }
        },
    }
