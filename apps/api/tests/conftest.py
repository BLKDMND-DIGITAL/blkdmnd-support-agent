import os

# Tests always run keyless in mock mode.
os.environ.pop("GEMINI_API_KEY", None)
