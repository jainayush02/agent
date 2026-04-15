# IT Service Desk AI Agent (AG-UI + MCP + TOON)

A modern, high-performance IT Service Desk agent built with the **Microsoft Agent Framework**, **Model Context Protocol (MCP)**, and the **AG-UI Protocol**. This agent automates incident resolution using RAG over past tickets and company procedures, while integrating directly with ServiceNow.

## 🚀 Key Features

*   **Intelligence**: Orchestrated by **Microsoft Agent Framework 1.0** with demand-loaded skills.
*   **Token Efficiency**: Uses **TOON (Token-Oriented Object Notation)** to reduce LLM token consumption by 30-60%.
*   **Direct Integration**: Built-in **MCP tools** for lived-connected ServiceNow Table API operations.
*   **Optimized RAG**: Dual-path vector search (Incidents + PDF Procedures) using **ChromaDB** and remote embedding APIs.
*   **Streaming UI Backend**: Implements the **AG-UI Protocol** for real-time character-by-character responses via FastAPI SSE.

---

## 🏗️ Project Structure

```text
PSL/
├── agent.py          # Microsoft Agent Framework orchestration & Skill logic
├── server.py         # AG-UI FastAPI Server (The entry point)
├── mcp_server.py     # ServiceNow MCP Tool definitions
├── incident_search.py# Vector Search logic for past incidents
├── pdf_search.py     # Vector Search logic for procedure documents
├── ingest.py         # Data ingestion (ServiceNow fetch, PDF sync, Sample push)
├── db_utils.py       # Centralized Database & Embedding management
├── toon_utils.py     # TOON encoder for high-efficiency LLM context
├── skills/           # Skill definitions (SKILL.md files)
├── data/             # Source procedure PDFs for ingestion
└── .env              # Environment-based configuration
```

---

## 🛠️ Setup & Installation

### 1. Prerequisites
- Python 3.10+
- A ServiceNow Developer Instance (or production access)
- Access to an OpenAI-compatible LLM endpoint (e.g., Azure OpenAI, vLLM, Oobabooga)
- Access to an OpenAI-compatible Embedding API (e.g., Ada, local embedding service)

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure Environment
Copy `.env.example` to `.env` and fill in your credentials:
```bash
# LLM & Embeddings
CUSTOM_LLM_BASE_URL=...
CUSTOM_LLM_API_KEY=...
EMBEDDING_BASE_URL=...
EMBEDDING_API_KEY=...

# ServiceNow
SERVICENOW_INSTANCE_URL=...
SERVICENOW_USERNAME=...
SERVICENOW_PASSWORD=...
SERVICENOW_TABLE_NAME=incident
```

---

## 🏃 Running the Project

### Step 1: Ingest Data
Before running the agent, you need to populate the vector store.
- **Fetch from ServiceNow**: `python ingest.py --pull`
- **Ingest PDF Procedures**: Place PDFs in `data/pdfs/`, then run `python ingest.py --pdfs`
- **Push Sample Data**: To test dual ingestion (ServiceNow + VectorDB), run `python ingest.py --sample`

### Step 2: Start the AG-UI Server
The server acts as the bridge between your agent and any AG-UI compatible frontend.
```bash
python server.py
```
*The server will start on `http://localhost:8000`.*

### Step 3: Connect a Frontend
You can now connect any **AG-UI Protocol** client to `http://localhost:8000/agent/run`.

---

## 📡 AG-UI Protocol Overview
The server communicates via **Server-Sent Events (SSE)**. It yields character-by-character deltas and lifecycle events:
1. `RUN_STARTED`: Signals the start of an agent run.
2. `TEXT_MESSAGE_START`: Signals the start of an assistant message.
3. `TEXT_MESSAGE_CONTENT`: Streams word/character deltas.
4. `TEXT_MESSAGE_END`: Signals the message is complete.
5. `RUN_FINISHED`: Signals the agent has finished reasoning.

---

## 🥋 Data Representation (TOON)
This project uses **TOON** instead of JSON for data passed back to the LLM. 
Example TOON record:
```text
[matching_incidents]
  ticket_id,state,short_description
  INC001,Resolved,VPN connection failing
  INC002,New,Outlook not sync
```
*This format is roughly 50% more compact than JSON while remaining highly readable for models.*

---

## 🛡️ Column Schema
Supported ServiceNow and Vector store columns:
- `ticket_id`: Unique identifier (e.g., INC00123)
- `created_date`: Date the record was created
- `category`: Service category (Software/Hardware/Access)
- `state`: Current status
- `raised_by`: Who reported it
- `resolved_by`: Who fixed it
- `short_description`: Brief summary
- `resolution_notes`: Detailed fix description
