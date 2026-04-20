"""
MCP Server for ServiceNow — exposes ServiceNow Table API operations as MCP tools.

Columns: ticket_id, created_date, category, state, raised_by, resolved_by,
         short_description, resolution_notes

Table name is read from SERVICENOW_TABLE_NAME env var.
All operations go directly to the live ServiceNow instance.

Run standalone:
    python mcp_server.py
"""

import os
import sys
from pathlib import Path
from typing import Any, List, Dict

# Fix sys.path for MCP subprocess execution
sys.path.append(str(Path(__file__).parent))

import json
import warnings
import requests
from mcp.server.fastmcp import FastMCP
from dotenv import load_dotenv

# Suppress warnings to avoid breaking the MCP protocol on stdout
warnings.filterwarnings("ignore")
os.environ["PYTHONWARNINGS"] = "ignore"

from incident_search import search_past_incidents as vector_search_incidents

# ── Load environment ─────────────────────────────────────────────────────────
load_dotenv(Path(__file__).parent / ".env")

SERVICENOW_INSTANCE_URL = os.getenv("SERVICENOW_INSTANCE_URL", "")
SERVICENOW_USERNAME = os.getenv("SERVICENOW_USERNAME", "")
SERVICENOW_PASSWORD = os.getenv("SERVICENOW_PASSWORD", "")
SERVICENOW_TABLE_NAME = os.getenv("SERVICENOW_TABLE_NAME", "incident")

_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
}

# ── Field list (consistent across all operations) ───────────────────────────
FIELDS = "ticket_id,created_date,category,state,raised_by,resolved_by,short_description,resolution_notes"

# ── MCP Server ───────────────────────────────────────────────────────────────

mcp = FastMCP("ServiceNow")


def _table_url(path: str = "") -> str:
    """Build the ServiceNow Table API URL using SERVICENOW_TABLE_NAME from env."""
    base = f"{SERVICENOW_INSTANCE_URL}/api/now/table/{SERVICENOW_TABLE_NAME}"
    return f"{base}/{path}" if path else base


def _normalize_record(data: dict) -> dict:
    """Normalize a ServiceNow record to our standard column schema."""
    return {
        "ticket_id": data.get("ticket_id", data.get("number", "")),
        "created_date": data.get("created_date", data.get("sys_created_on", "")),
        "category": data.get("category", ""),
        "state": data.get("state", ""),
        "raised_by": data.get("raised_by", data.get("caller_id", "")),
        "resolved_by": data.get("resolved_by", data.get("assigned_to", "")),
        "short_description": data.get("short_description", ""),
        "resolution_notes": data.get("resolution_notes", data.get("close_notes", "")),
    }


# ── MCP Tools ────────────────────────────────────────────────────────────────


@mcp.tool()
async def create_incident(
    short_description: str,
    category: str = "Software",
    state: str = "Pending",
    raised_by: str = "",
    resolution_notes: str = "",
) -> dict:
    """Create a ServiceNow incident."""
    payload = {
        "short_description": short_description,
        "category": category,
        "state": state,
    }
    if raised_by:
        payload["raised_by"] = raised_by
    if resolution_notes:
        payload["resolution_notes"] = resolution_notes

    response = requests.post(
        _table_url(),
        auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
        headers=_HEADERS,
        data=json.dumps(payload),
        timeout=30,
    )
    response.raise_for_status()

    return _normalize_record(response.json()["result"])


@mcp.tool()
async def get_incident(ticket_id: str) -> dict:
    """Get incident details by ticket_id."""
    url = (
        f"{_table_url()}"
        f"?sysparm_query=ticket_id={ticket_id}"
        f"&sysparm_limit=1"
        f"&sysparm_fields={FIELDS}"
    )
    response = requests.get(
        url,
        auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
        headers=_HEADERS,
        timeout=30,
    )
    response.raise_for_status()

    results = response.json().get("result", [])
    if not results:
        return {"error": f"Incident {ticket_id} not found."}

    return _normalize_record(results[0])


@mcp.tool()
async def update_incident(ticket_id: str, update_fields: dict) -> dict:
    """
    Update fields on an existing ServiceNow incident.

    Args:
        ticket_id: The ticket ID (e.g., INC0012345).
        update_fields: Dict of field:value pairs to update.
            Valid fields: state, resolved_by, resolution_notes, category.

    Returns:
        Dict with updated incident details.
    """
    # First get the sys_id by ticket_id
    query_url = (
        f"{_table_url()}"
        f"?sysparm_query=ticket_id={ticket_id}"
        f"&sysparm_limit=1&sysparm_fields=sys_id"
    )
    query_resp = requests.get(
        query_url,
        auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
        headers=_HEADERS,
        timeout=30,
    )
    query_resp.raise_for_status()
    results = query_resp.json().get("result", [])
    if not results:
        return {"error": f"Incident {ticket_id} not found."}

    sys_id = results[0]["sys_id"]

    response = requests.patch(
        _table_url(sys_id),
        auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
        headers=_HEADERS,
        data=json.dumps(update_fields),
        timeout=30,
    )
    response.raise_for_status()

    return _normalize_record(response.json()["result"])


@mcp.tool()
async def search_incidents(query: str, limit: Any = 10) -> list:
    """Search incidents by title."""
    try:
        lim = int(limit)
    except (ValueError, TypeError):
        lim = 10
    url = (
        f"{_table_url()}"
        f"?sysparm_query=short_descriptionLIKE{query}"
        f"&sysparm_limit={lim}"
        f"&sysparm_fields={FIELDS}"
    )
    response = requests.get(
        url,
        auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
        headers=_HEADERS,
        timeout=30,
    )
    response.raise_for_status()

    return [_normalize_record(r) for r in response.json().get("result", [])]


@mcp.tool()
async def list_incidents(limit: Any = 20, state: str = "") -> list:
    """
    List recent incidents from ServiceNow, optionally filtered by state.

    Args:
        limit: Maximum number of results (default 20).
        state: Filter by state (e.g., 'New', 'In Progress', 'Resolved').

    Returns:
        List of incident dicts.
    """
    try:
        lim = int(limit)
    except (ValueError, TypeError):
        lim = 20
    query_parts = []
    if state:
        query_parts.append(f"state={state}")

    query_str = "^".join(query_parts) if query_parts else ""
    url = (
        f"{_table_url()}"
        f"?sysparm_query={query_str}"
        f"&sysparm_limit={lim}"
        f"&sysparm_orderby=created_date"
        f"&sysparm_fields={FIELDS}"
    )
    response = requests.get(
        url,
        auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
        headers=_HEADERS,
        timeout=30,
    )
    return [_normalize_record(r) for r in response.json().get("result", [])]


@mcp.tool()
async def search_past_incidents(query: str, top_k: Any = 3) -> list:
    """Search vector DB for past incidents."""
    try:
        k = int(top_k)
    except (ValueError, TypeError):
        k = 3
    print(f"MCP DEBUG: Searching for {query}", file=sys.stderr)
    matches = vector_search_incidents(query, k)
    if not matches:
        return {"message": "No matching past incidents found for this symptom.", "matches": []}
    return matches


# ── Run ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()
