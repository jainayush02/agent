"""
Agent Logic — Orchestrates the Microsoft Agent Framework,
Skills, and Tools.

Uses TOON (Token-Oriented Object Notation) for tool output encoding.
"""

import asyncio
import os
import sys
from pathlib import Path
from typing import AsyncGenerator, List, Dict, Any

from dotenv import load_dotenv
from openai import AsyncOpenAI

# Framework imports
from agent_framework import Agent, SkillsProvider
from agent_framework.openai import OpenAIChatCompletion

# Local imports
from incident_search import search_past_incidents, add_incident_to_store
from pdf_search import search_procedures
from toon_utils import encode_for_llm
from mcp_server import create_incident, get_incident, update_incident, search_incidents

# Load environment
load_dotenv(Path(__file__).parent / ".env")

LLM_BASE_URL = os.getenv("CUSTOM_LLM_BASE_URL", "http://localhost:8080/v1")
LLM_API_KEY = os.getenv("CUSTOM_LLM_API_KEY", "no-key")
LLM_MODEL = os.getenv("CUSTOM_LLM_MODEL", "gpt-3.5-turbo")
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.75"))
SERVICENOW_TABLE_NAME = os.getenv("SERVICENOW_TABLE_NAME", "incident")

# ── Tool Wrappers (with TOON encoding) ───────────────────────────────────────

async def tool_search_past_incidents(query: str, top_k: int = 5) -> str:
    """Search past incident records for similar issues."""
    results = search_past_incidents(query, top_k)
    if not results:
        return encode_for_llm({"matches": [], "message": "No past incidents found."}, "search_results")
    return encode_for_llm(results, "matching_incidents")

async def tool_create_servicenow_incident(
    short_description: str,
    category: str = "Software",
    state: str = "New",
    raised_by: str = "",
) -> str:
    """Create a new record in ServiceNow. Use when no matching incident is found."""
    result = create_incident(
        short_description=short_description,
        category=category,
        state=state,
        raised_by=raised_by,
    )
    # Feedback loop: store new incident in vector DB
    add_incident_to_store(
        ticket_id=result.get("ticket_id", ""),
        short_description=result.get("short_description", ""),
        resolution_notes=result.get("resolution_notes", ""),
        category=result.get("category", ""),
        state=result.get("state", ""),
        raised_by=result.get("raised_by", ""),
    )
    return encode_for_llm(result, "created_incident")

async def tool_get_incident_status(ticket_id: str) -> str:
    """Check status of a ServiceNow incident by its ticket_id."""
    result = get_incident(ticket_id)
    return encode_for_llm(result, "incident_status")

async def tool_update_incident(ticket_id: str, comments: str = "", state: str = "") -> str:
    """Update an existing ServiceNow incident."""
    update_fields = {}
    if comments:
        update_fields["resolution_notes"] = comments
    if state:
        update_fields["state"] = state
    result = update_incident(ticket_id, update_fields)
    return encode_for_llm(result, "updated_incident")

async def tool_search_procedures(query: str, top_k: int = 5) -> str:
    """Search procedure PDF documents for policies and guidelines."""
    results = search_procedures(query, top_k)
    if not results:
        return encode_for_llm({"results": [], "message": "No matching procedures found."}, "procedure_results")
    return encode_for_llm(results, "procedure_results")

# List of tool functions for the Agent Framework
TOOL_FUNCTIONS = [
    tool_search_past_incidents,
    tool_create_servicenow_incident,
    tool_get_incident_status,
    tool_update_incident,
    tool_search_procedures,
]

SYSTEM_INSTRUCTIONS = f"""You are an intelligent IT Service Desk Agent. You help employees resolve
IT issues quickly and answer questions about company procedures and policies.

You have TWO specialized skills loaded via SKILL.md:
1. **incident-management** — For IT issues and tickets.
2. **procedure-qa** — For policies and how-to questions.

Tool results are provided in TOON (Token-Oriented Object Notation) for token efficiency.
ServiceNow Table: {SERVICENOW_TABLE_NAME}
"""

def create_agent() -> Agent:
    """Factory to create the Microsoft Agent Framework agent."""
    async_client = AsyncOpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)
    chat_client = OpenAIChatCompletion(client=async_client, model_id=LLM_MODEL)
    
    skills_path = Path(__file__).parent / "skills"
    skills_provider = SkillsProvider(skills_path)
    
    return Agent(
        client=chat_client,
        name="IT-ServiceDesk-Agent",
        instructions=SYSTEM_INSTRUCTIONS,
        context_providers=[skills_provider],
        tools=TOOL_FUNCTIONS,
    )

class AgentThread:
    """Manages an agent thread and session state."""
    def __init__(self, thread_id: str):
        self.thread_id = thread_id
        self.agent = create_agent()
        self.history: List[Dict[str, Any]] = []

    async def run(self, user_message: str) -> AsyncGenerator[str, None]:
        """Runs the agent and yields response chunks."""
        self.history.append({"role": "user", "content": user_message})
        
        # Invoke the agent with memory
        response = await self.agent.invoke(messages=self.history)
        
        full_content = ""
        if hasattr(response, "content"):
            content = response.content
            # Simulating streaming since standard invoke returns all at once
            # In a real scenario, use agent.stream() if available
            for chunk in content.split(" "):
                yield chunk + " "
                full_content += chunk + " "
                await asyncio.sleep(0.01)
        else:
            yield str(response)
            full_content = str(response)
            
        self.history.append({"role": "assistant", "content": full_content})

# In-memory thread storage
_threads: Dict[str, AgentThread] = {}

def get_or_create_thread(thread_id: str) -> AgentThread:
    if thread_id not in _threads:
        _threads[thread_id] = AgentThread(thread_id)
    return _threads[thread_id]
