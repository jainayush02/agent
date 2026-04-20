"""
Agent MCP — Exposes the IT Service Desk Agent as an MCP Server.
This allows other MCP clients (like Claude Desktop) to use the 
complete agent as a single tool.
"""

from mcp.server.fastmcp import FastMCP
from agent_framework import Agent
# Import the agent creation logic
from agent import create_agent

# Initialize FastMCP
mcp = FastMCP("IT-Service-Desk", title="IT Service Desk Agent")

@mcp.tool()
async def chat_with_agent(message: str) -> str:
    """
    Send a message to the IT Service Desk Agent.
    
    Args:
        message: The user's request (e.g., 'VPN is not working').
    """
    from agent import get_or_create_thread
    thread = get_or_create_thread("mcp_session")
    
    final_text = ""
    async for chunk in thread.run(message):
        final_text += chunk
            
    return final_text.strip()

if __name__ == "__main__":
    mcp.run()
