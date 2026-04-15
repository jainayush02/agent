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
_embedding_func: Optional[embedding_functions.OpenAIEmbeddingFunction] = None

def get_embedding_function() -> embedding_functions.OpenAIEmbeddingFunction:
    """Returns a singleton instance of the remote embedding function."""
    global _embedding_func
    if _embedding_func is None:
        _embedding_func = embedding_functions.OpenAIEmbeddingFunction(
            api_key=EMBEDDING_API_KEY,
            api_base=EMBEDDING_BASE_URL,
            model_name=EMBEDDING_MODEL_NAME
        )
    return _embedding_func

def get_collection(name: str, path_env_var: str):
    """
    Connects to a ChromaDB collection using the appropriate path and embedding function.
    
    Args:
        name: Name of the collection (e.g., 'incidents', 'procedures').
        path_env_var: Env var name for the storage path.
    """
    path = os.getenv(path_env_var, f"./vector_store/{name}")
    client = chromadb.PersistentClient(path=path)
    
    return client.get_or_create_collection(
        name=name,
        embedding_function=get_embedding_function(),
        metadata={"hnsw:space": "cosine"}
    )
