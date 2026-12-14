import os

MCP_SERVER_URL = os.getenv(
    "MCP_SERVER_URL",
    "http://mcp-server:8000/mcp",
)

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY environment variable is missing")