"""
MCP Server for ServiceNow — exposes ServiceNow Table API operations as MCP tools.

Columns: ticket_id, created_date, category, state, raised_by, resolved_by,
         short_description, resolution_notes

Table name is read from SERVICENOW_TABLE_NAME env var.
All operations go directly to the live ServiceNow instance.

Run standalone:
    python mcp_server.py
"""

import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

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

mcp = FastMCP("ServiceNow", json_response=True)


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
def create_incident(
    short_description: str,
    category: str = "Software",
    state: str = "New",
    raised_by: str = "",
    resolution_notes: str = "",
) -> dict:
    """
    Create a new incident record in ServiceNow.

    Args:
        short_description: Brief title of the issue.
        category: Software / Hardware / Network / Access.
        state: New / In Progress / Resolved / Closed.
        raised_by: Name or ID of the person reporting the issue.
        resolution_notes: Initial resolution notes (if any).

    Returns:
        Dict with ticket_id, created_date, category, state, raised_by,
        resolved_by, short_description, resolution_notes.
    """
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
def get_incident(ticket_id: str) -> dict:
    """
    Get the current status and details of a ServiceNow incident by ticket_id.

    Args:
        ticket_id: The ticket ID (e.g., INC0012345).

    Returns:
        Dict with all incident fields or an error message.
    """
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
def update_incident(ticket_id: str, update_fields: dict) -> dict:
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
def search_incidents(query: str, limit: int = 10) -> list:
    """
    Search incidents in ServiceNow using a text query on short_description.

    Args:
        query: Text to search in short_description field.
        limit: Maximum number of results (default 10).

    Returns:
        List of matching incident dicts.
    """
    url = (
        f"{_table_url()}"
        f"?sysparm_query=short_descriptionLIKE{query}"
        f"&sysparm_limit={limit}"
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
def list_incidents(limit: int = 20, state: str = "") -> list:
    """
    List recent incidents from ServiceNow, optionally filtered by state.

    Args:
        limit: Maximum number of results (default 20).
        state: Filter by state (e.g., 'New', 'In Progress', 'Resolved').

    Returns:
        List of incident dicts.
    """
    query_parts = []
    if state:
        query_parts.append(f"state={state}")

    query_str = "^".join(query_parts) if query_parts else ""
    url = (
        f"{_table_url()}"
        f"?sysparm_query={query_str}"
        f"&sysparm_limit={limit}"
        f"&sysparm_orderby=created_date"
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


# ── Run ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()
