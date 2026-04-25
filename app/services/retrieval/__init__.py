"""Hybrid retrieval service package.

Exports the HybridRetriever as the single public entry point for callers.
"""

from app.services.retrieval.hybrid_retriever import HybridRetriever

__all__ = ["HybridRetriever"]
