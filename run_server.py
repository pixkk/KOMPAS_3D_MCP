"""Launcher for the KOMPAS-3D MCP server (works from any working directory)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kompas_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    main()
