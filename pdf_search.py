"""
PDF Search — queries the ChromaDB procedures vector store
for document chunks matching the user's how-to / policy question.

Uses db_utils for centralized ChromaDB and embedding management.
"""

import os
from pathlib import Path
from typing import List, Dict, Any

from db_utils import get_collection
from dotenv import load_dotenv

# Load environment
load_dotenv(Path(__file__).parent / ".env")

SEARCH_TOP_K = int(os.getenv("SEARCH_TOP_K", "5"))

def search_procedures(query: str, top_k: int = None) -> List[Dict[str, Any]]:
    """Search for relevant procedure chunks matching the query."""
    collection = get_collection("procedures")
    return _search_collection(collection, query, top_k)

def search_policies(query: str, top_k: int = None) -> List[Dict[str, Any]]:
    """Search for relevant policy chunks matching the query."""
    collection = get_collection("policies")
    return _search_collection(collection, query, top_k)

def _search_collection(collection, query: str, top_k: int = None) -> List[Dict[str, Any]]:
    """Internal helper to search a ChromaDB collection."""
    k = top_k or SEARCH_TOP_K
    
    # ChromaDB handles embedding the query_text via embedding_func automatically
    results = collection.query(
        query_texts=[query],
        n_results=k,
        include=["documents", "metadatas", "distances"]
    )
    
    matches = []
    if not results or not results["ids"] or not results["ids"][0]:
        return matches

    for i in range(len(results["ids"][0])):
        matches.append({
            "content": results["documents"][0][i],
            "similarity": round(1 - results["distances"][0][i], 3),
            "source": results["metadatas"][0][i].get("source_pdf", "Unknown"),
            "page": results["metadatas"][0][i].get("page_number", "Unknown")
        })
            
    return matches
