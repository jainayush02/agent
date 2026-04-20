"""
Incident Search — queries the ChromaDB incident vector store
for past incidents matching the user's symptoms.

Uses db_utils for centralized ChromaDB and embedding management.
"""

import os
from pathlib import Path
from typing import List, Dict, Any

from db_utils import get_collection
from dotenv import load_dotenv

# Load environment
load_dotenv(Path(__file__).parent / ".env")

SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.75"))
SEARCH_TOP_K = int(os.getenv("SEARCH_TOP_K", "3"))

def search_past_incidents(query: str, top_k: int = None) -> List[Dict[str, Any]]:
    """Search for incidents similar to the user's query."""
    collection = get_collection("incidents")
    k = top_k or SEARCH_TOP_K
    
    # ChromaDB handles embedding the query_text via embedding_func automatically
    results = collection.query(
        query_texts=[query],
        n_results=k,
        include=["metadatas", "distances"]
    )
    
    matches = []
    if not results or not results["ids"] or not results["ids"][0]:
        return matches

    for i in range(len(results["ids"][0])):
        distance = results["distances"][0][i]
        similarity = 1 - distance
        
        if similarity >= SIMILARITY_THRESHOLD:
            metadata = results["metadatas"][0][i]
            res = metadata.get("resolution_notes", "")
            if len(res) > 500:
                res = res[:500] + "..."
            matches.append({
                "similarity": round(similarity, 3),
                "ticket_id": metadata.get("ticket_id"),
                "short_description": metadata.get("short_description"),
                "resolution_notes": res
            })
            
    return matches

def add_incident_to_store(
    ticket_id: str,
    short_description: str,
    resolution_notes: str,
    category: str = "",
    state: str = "",
    raised_by: str = "",
    resolved_by: str = "",
    created_date: str = ""
):
    """Add a new incident to the vector store with automatic remote embedding."""
    collection = get_collection("incidents", "CHROMA_INCIDENTS_PATH")
    
    doc_text = f"{short_description}. {resolution_notes}"
    
    # ChromaDB handles embedding the document via embedding_func automatically
    collection.upsert(
        ids=[ticket_id],
        documents=[doc_text],
        metadatas=[{
            "ticket_id": ticket_id,
            "created_date": created_date,
            "category": category,
            "state": state,
            "raised_by": raised_by,
            "resolved_by": resolved_by,
            "short_description": short_description,
            "resolution_notes": resolution_notes
        }]
    )
