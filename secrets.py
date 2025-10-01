# secrets.py
import os

# optional: load .env during local development if python-dotenv installed
try:
    from dotenv import load_dotenv
    load_dotenv()  # will load variables from a local .env file (for dev only)
except Exception:
    pass

# Read secrets from environment
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN")  # required
HF_TOKEN      = os.environ.get("HF_TOKEN")      # optional
HF_MODEL      = os.environ.get("HF_MODEL", "mosaicml/mpt-1b-redpajama-200b-dolly")
PORT          = int(os.environ.get("PORT", 8080))
