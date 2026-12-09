"""Model settings for every model call of the method, in one place (2026-10-10).

These values go into each request. A run's retained requests are compared with
requests rebuilt from these values when the run is resumed or replayed, so a change
applies to new runs; resuming an older run needs the values it was made with.
"""

MODEL = "gpt-5.6-sol"
REASONING_EFFORT = "xhigh"
CALL_TIMEOUT_SECONDS = 600

# Output token ceilings per call.
INTERACTION_MAX_OUTPUT_TOKENS = 60_000
DECLARATION_MAX_OUTPUT_TOKENS = 40_000
LINK_MAX_OUTPUT_TOKENS = 96_000
