"""Starts the art98 MCP server (art98_mcp/server.py). .mcp.json runs this file."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from art98_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
