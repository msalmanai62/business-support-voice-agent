"""
Test script for RAG query functionality.
This script tests the knowledge base query system with various queries.
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from voice_agent.rag_query import rag_query_tool, check_knowledge_base_available


async def test_knowledge_base_available():
    """Test if knowledge base is available."""
    print("\n=== Test: Knowledge Base Availability ===")
    
    is_available = await check_knowledge_base_available()
    
    if is_available:
        print("✓ Knowledge base is available and has documents")
    else:
        print("✗ Knowledge base is not available or has no documents")
    
    return is_available


async def test_rag_query(query: str, k: int = 3, min_score: float = 0.4):
    """Test a single RAG query."""
    print(f"\n--- Query: '{query}' ---")
    print(f"Parameters: k={k}, min_score={min_score}")
    
    result = await rag_query_tool(
        query=query,
        call_session_id=None,
        k=k,
        source_tag=None,
        min_score=min_score
    )
    
    print(f"Result:\n{result}")
    print("-" * 80)
    
    return result


async def main():
    """Run all RAG query tests."""
    print("=" * 80)
    print("RAG Query Test Suite")
    print("=" * 80)
    
    # Check if knowledge base is available
    kb_available = await test_knowledge_base_available()
    
    if not kb_available:
        print("\n⚠️  Knowledge base is not available. Please ingest documents first.")
        print("   You can use the knowledge base API or scripts/ingest_documents.py")
        return
    
    # Test queries
    test_queries = [
        "Tell me about your services",
        "What are your business hours?",
        "How can I contact customer support?",
        "What is your pricing?",
        "Do you offer refunds?",
        "How do I schedule a consultation?",
        "What payment methods do you accept?",
        "Tell me about your company",
        "What are your product features?",
        "How do I reset my password?",
    ]
    
    print("\n" + "=" * 80)
    print("Testing RAG Queries")
    print("=" * 80)
    
    for query in test_queries:
        await test_rag_query(query, k=3, min_score=0.4)
    
    # Test with different parameters
    print("\n" + "=" * 80)
    print("Testing with Different Parameters")
    print("=" * 80)
    
    # Test with more results
    await test_rag_query("What are your services?", k=5, min_score=0.4)
    
    # Test with higher threshold
    await test_rag_query("Tell me about your company", k=3, min_score=0.7)
    
    print("\n" + "=" * 80)
    print("All RAG query tests completed!")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
