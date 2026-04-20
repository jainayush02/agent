"""
Ingest — fetches incidents from ServiceNow table and stores them in ChromaDB.

This script pulls data directly from your ServiceNow table (configured via env)
and stores each record in the ChromaDB vector store for RAG search.

Compatible with remote embedding API via db_utils.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

# Local imports
from db_utils import get_collection

# ── Load environment ─────────────────────────────────────────────────────────
load_dotenv(Path(__file__).parent / ".env")

SERVICENOW_INSTANCE_URL = os.getenv("SERVICENOW_INSTANCE_URL", "")
SERVICENOW_USERNAME = os.getenv("SERVICENOW_USERNAME", "")
SERVICENOW_PASSWORD = os.getenv("SERVICENOW_PASSWORD", "")
SERVICENOW_TABLE_NAME = os.getenv("SERVICENOW_TABLE_NAME", "incident")

_root = Path(__file__).parent

_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
}

FIELDS = "ticket_id,created_date,category,state,raised_by,resolved_by,short_description,resolution_notes"

# ══════════════════════════════════════════════════════════════════════════════
#  INCIDENT INGESTION (ServiceNow → ChromaDB)
# ══════════════════════════════════════════════════════════════════════════════

def fetch_incidents_from_servicenow(limit: int = 500) -> list[dict]:
    """Fetch incidents from the ServiceNow table."""
    url = (
        f"{SERVICENOW_INSTANCE_URL}/api/now/table/{SERVICENOW_TABLE_NAME}"
        f"?sysparm_limit={limit}"
        f"&sysparm_fields={FIELDS}"
        f"&sysparm_orderby=created_date"
    )

    print(f"  Fetching from: {SERVICENOW_INSTANCE_URL}")
    print(f"  Table: {SERVICENOW_TABLE_NAME}")

    response = requests.get(
        url,
        auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
        headers=_HEADERS,
        timeout=60,
    )
    response.raise_for_status()

    records = response.json().get("result", [])
    print(f"  Fetched {len(records)} records")

    incidents = []
    for r in records:
        incidents.append({
            "ticket_id": r.get("ticket_id", r.get("number", "")),
            "created_date": r.get("created_date", r.get("sys_created_on", "")),
            "category": r.get("category", ""),
            "state": r.get("state", ""),
            "raised_by": r.get("raised_by", r.get("caller_id", "")),
            "resolved_by": r.get("resolved_by", r.get("assigned_to", "")),
            "short_description": r.get("short_description", ""),
            "resolution_notes": r.get("resolution_notes", r.get("close_notes", "")),
        })

    return incidents

def ingest_incidents() -> dict:
    """Fetch incidents from ServiceNow and store in ChromaDB."""
    print("=" * 60)
    print("  Incident Ingestion -- ServiceNow -> ChromaDB")
    print("=" * 60)

    try:
        incidents = fetch_incidents_from_servicenow()
    except Exception as e:
        return {"status": "error", "message": f"Failed to fetch from ServiceNow: {str(e)}"}

    if not incidents:
        print("\n  No incidents found in ServiceNow table.")
        return {"status": "success", "count": 0, "message": "No incidents found in ServiceNow."}

    # Use centralized collection getter
    collection = get_collection("incidents")

    ids = []
    documents = []
    metadatas = []

    seen_ids = set()
    for inc in incidents:
        ticket_id = inc["ticket_id"]
        if not ticket_id or not inc.get("short_description") or ticket_id in seen_ids:
            continue

        seen_ids.add(ticket_id)
        doc_text = f"{inc['short_description']}. {inc.get('resolution_notes', '')}"
        ids.append(ticket_id)
        documents.append(doc_text)
        metadatas.append({
            "ticket_id": ticket_id,
            "created_date": inc["created_date"],
            "category": inc["category"],
            "state": inc["state"],
            "raised_by": inc["raised_by"],
            "resolved_by": inc["resolved_by"],
            "short_description": inc["short_description"],
            "resolution_notes": inc.get("resolution_notes", ""),
        })

    if ids:
        batch_size = 100
        for i in range(0, len(ids), batch_size):
            batch_ids = ids[i : i + batch_size]
            batch_docs = documents[i : i + batch_size]
            batch_metadatas = metadatas[i : i + batch_size]
            collection.upsert(
                ids=batch_ids,
                documents=batch_docs,
                metadatas=batch_metadatas,
            )

    print(f"\n  Stored {len(ids)} incidents in ChromaDB")
    print(f"  Collection size: {collection.count()}")
    print("=" * 60)
    
    return {
        "status": "success",
        "count_synced": len(ids),
        "total_collection_size": collection.count(),
        "message": f"Successfully pulled {len(ids)} incidents from ServiceNow to vector DB."
    }

# ══════════════════════════════════════════════════════════════════════════════
#  PDF INGESTION (PDFs → ChromaDB)
# ══════════════════════════════════════════════════════════════════════════════

def ingest_pdfs(collection_name: str):
    """Read PDFs, chunk them, and store in a specific ChromaDB collection."""
    print("=" * 60)
    print(f"  PDF Ingestion -- {collection_name.title()} Documents -> ChromaDB")
    print("=" * 60)

    from pypdf import PdfReader
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    # Map collection to directory name
    dir_name = collection_name # "procedures" or "policies"
    pdf_dir = Path(__file__).parent / "data" / dir_name
    
    if not pdf_dir.exists():
        pdf_dir.mkdir(parents=True, exist_ok=True)
        print(f"\n  Created empty directory: {pdf_dir}")
        return

    pdf_files = list(pdf_dir.glob("*.pdf"))
    if not pdf_files:
        print(f"\n  No PDF files found in: {pdf_dir}")
        return

    print(f"\n  Found {len(pdf_files)} PDF(s) in {dir_name}")
    
    collection = get_collection(collection_name)

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=150,
        separators=["\n\n", "\n", ". ", " "],
    )

    total_chunks = 0
    for pdf_path in pdf_files:
        print(f"\n  Processing: {pdf_path.name}")
        reader = PdfReader(str(pdf_path))
        ids = []
        documents = []
        metadatas = []

        for page_num, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ""
            if not text.strip():
                continue

            chunks = splitter.split_text(text)
            for chunk_idx, chunk in enumerate(chunks):
                doc_id = f"{collection_name}_{pdf_path.stem}_p{page_num}_c{chunk_idx}"
                ids.append(doc_id)
                documents.append(chunk)
                metadatas.append({
                    "source_pdf": pdf_path.name,
                    "page_number": page_num,
                    "chunk_index": chunk_idx,
                })

        if ids:
            batch_size = 100
            for i in range(0, len(ids), batch_size):
                batch_ids = ids[i : i + batch_size]
                batch_docs = documents[i : i + batch_size]
                batch_metas = metadatas[i : i + batch_size]
                collection.upsert(
                    ids=batch_ids,
                    documents=batch_docs,
                    metadatas=batch_metas,
                )
            total_chunks += len(ids)
            print(f"     Stored {len(ids)} chunks")

    print(f"\n  Total chunks stored: {total_chunks}")
    print(f"  Collection size: {collection.count()}")
    print("=" * 60)

# ══════════════════════════════════════════════════════════════════════════════
#  DUAL INGESTION (Push to ServiceNow AND ChromaDB)
# ══════════════════════════════════════════════════════════════════════════════

def push_to_both(records: list[dict]):
    """Push a list of incident records to both ServiceNow and ChromaDB."""
    print("=" * 60)
    print("  Dual Ingestion -- Pushing to ServiceNow & ChromaDB")
    print("=" * 60)

    # Use centralized collection getter
    collection = get_collection("incidents")

    for record in records:
        print(f"  Processing: {record.get('short_description', 'No Title')}")
        
        payload = {
            "short_description": record.get("short_description", ""),
            "category": record.get("category", "Software"),
            "state": "New",
            "raised_by": record.get("raised_by", "System"),
            "resolution_notes": record.get("resolution_notes", "")
        }
        
        try:
            url = f"{SERVICENOW_INSTANCE_URL}/api/now/table/{SERVICENOW_TABLE_NAME}"
            response = requests.post(
                url,
                auth=(SERVICENOW_USERNAME, SERVICENOW_PASSWORD),
                headers=_HEADERS,
                data=json.dumps(payload),
                timeout=30
            )
            response.raise_for_status()
            sn_data = response.json()["result"]
            ticket_id = sn_data.get("ticket_id", sn_data.get("number", "UNKNOWN"))
            created_date = sn_data.get("sys_created_on", "")
            print(f"     ServiceNow: Created {ticket_id}")
        except Exception as e:
            print(f"     ServiceNow Error: {str(e)}")
            ticket_id = f"TEMP-{os.urandom(4).hex()}"
            created_date = ""

        doc_text = f"{record['short_description']}. {record.get('resolution_notes', '')}"
        collection.upsert(
            ids=[ticket_id],
            documents=[doc_text],
            metadatas=[{
                "ticket_id": ticket_id,
                "created_date": created_date,
                "category": record.get("category", "Software"),
                "state": "New",
                "raised_by": record.get("raised_by", "System"),
                "resolved_by": "",
                "short_description": record["short_description"],
                "resolution_notes": record.get("resolution_notes", "")
            }]
        )
        print(f"     ChromaDB:  Indexed {ticket_id}")

    print("\n  🎉 Done!")
    print("=" * 60)

def run_sample_ingest():
    """Ingest some sample data to show it works."""
    samples = [
        {
            "short_description": "VPN connection failing with Error 807",
            "category": "Network",
            "raised_by": "John Doe",
            "resolution_notes": "Restart the WAN Miniport (IKEv2) in Device Manager."
        },
        {
            "short_description": "Teams audio cutting out during calls",
            "category": "Software",
            "raised_by": "Jane Smith",
            "resolution_notes": "Update the Realtek audio driver and disable 'Noise Suppression' in Teams settings."
        }
    ]
    push_to_both(samples)

# ══════════════════════════════════════════════════════════════════════════════
#  CLI
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest data into ServiceNow and ChromaDB")
    parser.add_argument("--pull", action="store_true", help="Fetch incidents FROM ServiceNow to ChromaDB")
    parser.add_argument("--pdfs", action="store_true", help="Ingest procedure PDFs")
    parser.add_argument("--policies", action="store_true", help="Ingest policy PDFs")
    parser.add_argument("--sample", action="store_true", help="Push sample data to BOTH ServiceNow and ChromaDB")
    parser.add_argument("--all", action="store_true", help="Run pull and pdf ingestion")

    args = parser.parse_args()

    if args.sample:
        run_sample_ingest()
    elif args.all:
        ingest_incidents()
        ingest_pdfs("procedures")
        ingest_pdfs("policies")
    elif args.pull:
        ingest_incidents()
    elif args.pdfs:
        ingest_pdfs("procedures")
    elif args.policies:
        ingest_pdfs("policies")
    else:
        # Default behavior: run all if no args
        ingest_incidents()
        ingest_pdfs("procedures")
        ingest_pdfs("policies")
