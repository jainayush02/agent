"""
DevUI Launcher — Serves the IT Service Desk Agent via Microsoft Agent Framework DevUI.

DevUI provides:
  • Interactive chat web UI for testing
  • Tool execution tracing and visualization
  • OpenAI-compatible API at /v1/*
  • Agent reasoning chain-of-thought inspection

Usage:
    python run_devui.py

Web UI:  http://localhost:8080
API:     http://localhost:8080/v1/*
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load environment before any framework imports
load_dotenv(Path(__file__).parent / ".env")

from agent_framework.devui import serve
from agent import create_agent


def main():
    """Create the agent and launch DevUI."""
    agent = create_agent()

    port = int(os.getenv("DEVUI_PORT", "8080"))
    host = os.getenv("DEVUI_HOST", "127.0.0.1")

    print(f"\n{'='*60}")
    print(f"  IT Service Desk Agent — DevUI")
    print(f"{'='*60}")
    print(f"  Web UI:  http://{host}:{port}")
    print(f"  API:     http://{host}:{port}/v1/")
    print(f"  Agent:   {agent.name}")
    print(f"{'='*60}\n")

    serve(
        entities=[agent],
        port=port,
        host=host,
        auto_open=True,
    )


if __name__ == "__main__":
    main()
