"""
Database Utilities — Centralized ChromaDB client and embedding function management.
Ensures consistency and prevents redundant API configurations.
"""

import os
from pathlib import Path
from typing import Optional

import chromadb
from chromadb.utils import embedding_functions
from dotenv import load_dotenv

# Load environment
load_dotenv(Path(__file__).parent / ".env")

EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "")
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "")
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "text-embedding-3-small")

# Cached embedding function
_embedding_func: Optional[embedding_functions.GoogleGenerativeAiEmbeddingFunction] = None

def get_embedding_function() -> embedding_functions.GoogleGenerativeAiEmbeddingFunction:
    """Returns a singleton instance of the native Google embedding function."""
    global _embedding_func
    if _embedding_func is None:
        _embedding_func = embedding_functions.GoogleGenerativeAiEmbeddingFunction(
            api_key=EMBEDDING_API_KEY,
            model_name=f"models/{EMBEDDING_MODEL_NAME}" if "models/" not in EMBEDDING_MODEL_NAME else EMBEDDING_MODEL_NAME
        )
    return _embedding_func

# Global client instance
_chroma_client: Optional[chromadb.PersistentClient] = None

def get_chroma_client() -> chromadb.PersistentClient:
    """Returns a singleton ChromaDB persistent client."""
    global _chroma_client
    if _chroma_client is None:
        path = os.getenv("CHROMA_PATH", "./vector_store")
        _chroma_client = chromadb.PersistentClient(path=path)
    return _chroma_client

def get_collection(name: str):
    """
    Connects to a ChromaDB collection using a shared client and embedding function.
    
    Args:
        name: Name of the collection (e.g., 'incidents', 'procedures', 'policies').
    """
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=name,
        embedding_function=get_embedding_function(),
        metadata={"hnsw:space": "cosine"}
    )
