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
from agent_framework import Agent, SkillsProvider, MCPStdioTool
from agent_framework.openai import OpenAIChatCompletionClient

# Local imports
from incident_search import search_past_incidents, add_incident_to_store
from pdf_search import search_procedures, search_policies
from toon_utils import encode_for_llm
from mcp_server import create_incident, get_incident, update_incident, search_incidents
from ingest import ingest_incidents

# Load environment
load_dotenv(Path(__file__).parent / ".env")

LLM_BASE_URL = os.getenv("CUSTOM_LLM_BASE_URL", "http://localhost:8080/v1")
LLM_API_KEY = os.getenv("CUSTOM_LLM_API_KEY", "no-key")
LLM_MODEL = os.getenv("CUSTOM_LLM_MODEL", "gpt-3.5-turbo")
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.75"))
SERVICENOW_TABLE_NAME = os.getenv("SERVICENOW_TABLE_NAME", "incident")

# ── Tool Wrappers (with TOON encoding) ───────────────────────────────────────

async def tool_search_documentation(query: str, top_k: Any = 3) -> str:
    """Search all official company documents (policies, procedures, guidelines)."""
    try:
        k = int(top_k)
    except (ValueError, TypeError):
        k = 3
        
    # Search both collections
    proc_results = search_procedures(query, k)
    poly_results = search_policies(query, k)
    
    # Merge and sort by similarity
    all_results = proc_results + poly_results
    all_results.sort(key=lambda x: x.get("similarity", 0), reverse=True)
    
    # Limit to k
    final_results = all_results[:k]
    
    if not final_results:
        return encode_for_llm({"results": [], "message": "No matching documentation found."}, "search_results")
    return encode_for_llm(final_results, "documentation_results")

async def tool_sync_incidents() -> str:
    """Sync incidents from ServiceNow table to ChromaDB vector store. Use this if the vector DB is empty or out of sync."""
    result = ingest_incidents()
    return encode_for_llm(result, "sync_status")

# List of tool functions for the Agent Framework
# Loading ServiceNow tools via MCP for better DevUI visibility
servicenow_mcp = MCPStdioTool(
    name="ServiceNow-Tools",
    description="Live ServiceNow and Incident Search tools",
    command=sys.executable,
    args=[str(Path(__file__).parent / "mcp_server.py")]
)

TOOL_FUNCTIONS = [
    servicenow_mcp,
    tool_search_documentation,
    tool_sync_incidents,
]

SYSTEM_INSTRUCTIONS = f"""You are a strict IT Service Desk Agent.

**CRITICAL RULE: SEARCH BEFORE CREATION**
- You MUST call `search_past_incidents` for EVERY symptom report before doing anything else.
- NEVER call `create_incident` on the first turn.
- If a match is found: Cite the Ticket ID and ask: "Did this resolve your issue?"
- ONLY if the user says "NO" or no match is found:
  1. Ask for Employee ID and Department.
  2. Once received, call `create_incident`.

**STRICT DATA RULE**: 
- No internal knowledge. Only tool outputs.
- Responses must be 1-3 bullet points.
- Table: {SERVICENOW_TABLE_NAME}
"""

def create_agent() -> Agent:
    """Factory to create the Microsoft Agent Framework agent."""
    async_client = AsyncOpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)
    chat_client = OpenAIChatCompletionClient(async_client=async_client, model=LLM_MODEL)
    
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
