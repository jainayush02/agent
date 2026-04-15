"""
AG-UI Server — FastAPI implementation of the Agent User Interaction Protocol.

Exposes the ServiceNow IT Agent via a standardized event stream.
"""

import json
import uuid
import logging
from typing import AsyncGenerator

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sse_starlette.sse import EventSourceResponse

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ag-ui-server")

# AG-UI core types
try:
    from ag_ui.core import RunAgentInput, EventType
except ImportError:
    class EventType:
        RUN_STARTED = "RUN_STARTED"
        TEXT_MESSAGE_START = "TEXT_MESSAGE_START"
        TEXT_MESSAGE_CONTENT = "TEXT_MESSAGE_CONTENT"
        TEXT_MESSAGE_END = "TEXT_MESSAGE_END"
        RUN_FINISHED = "RUN_FINISHED"
        ERROR = "ERROR"

# Local imports
from agent import get_or_create_thread

app = FastAPI(title="IT Service Desk AG-UI Server")

# Enable CORS for standard AG-UI frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health():
    return {"status": "ok", "protocol": "ag-ui"}

async def event_generator(thread_id: str, run_id: str, prompt: str) -> AsyncGenerator[dict, None]:
    """Generates AG-UI events for the SSE stream."""
    
    # helper to format events for sse-starlette
    def sse_event(data: dict):
        return {"data": json.dumps(data)}

    # 1. RUN_STARTED
    yield sse_event({
        "type": EventType.RUN_STARTED,
        "threadId": thread_id,
        "runId": run_id
    })

    # 2. Start Message
    message_id = str(uuid.uuid4())
    yield sse_event({
        "type": EventType.TEXT_MESSAGE_START,
        "messageId": message_id,
        "role": "assistant"
    })

    try:
        logger.info(f"Running agent on thread {thread_id} for run {run_id}")
        thread = get_or_create_thread(thread_id)
        
        # 3. Stream Content (AG-UI standard deltas)
        async for chunk in thread.run(prompt):
            yield sse_event({
                "type": EventType.TEXT_MESSAGE_CONTENT,
                "messageId": message_id,
                "delta": chunk
            })

        # 4. End Message
        yield sse_event({
            "type": EventType.TEXT_MESSAGE_END,
            "messageId": message_id
        })

    except Exception as e:
        logger.error(f"Agent error: {str(e)}")
        yield sse_event({
            "type": EventType.ERROR,
            "message": f"Internal Agent Error: {str(e)}"
        })

    # 5. RUN_FINISHED
    yield sse_event({
        "type": EventType.RUN_FINISHED,
        "threadId": thread_id,
        "runId": run_id
    })

@app.post("/agent/run")
async def run_agent(request: Request):
    """
    Main AG-UI entry point.
    Expects JSON body following ag-ui.core.RunAgentInput spec.
    """
    try:
        body = await request.json()
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")
    
    thread_id = body.get("threadId", str(uuid.uuid4()))
    run_id = body.get("runId", str(uuid.uuid4()))
    
    # Protocol: extract the latest user message from the thread history provided
    messages = body.get("messages", [])
    user_prompt = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            user_prompt = msg.get("content")
            break
            
    if not user_prompt:
        # Fallback to 'input' field if messages array is empty (common in some AG-UI implementations)
        user_prompt = body.get("input", "")
        
    if not user_prompt:
        raise HTTPException(status_code=400, detail="No user message or input found in request")

    return EventSourceResponse(
        event_generator(thread_id, run_id, user_prompt),
        media_type="text/event-stream"
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
