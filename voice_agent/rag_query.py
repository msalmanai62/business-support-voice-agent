"""
RAG Query Tool for the Agent
Enables the agent to query the knowledge base during calls
"""

import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass

from voice_agent.rag import query_knowledge_base
from voice_agent.db_operations import VoiceAgentDB

logger = logging.getLogger(__name__)


@dataclass
class RAGResult:
    """Result from RAG query"""
    content: str
    source: str
    score: float
    metadata: Dict[str, Any]


async def rag_query_tool(
    query: str,
    tenant_id: str,
    call_session_id: Optional[str] = None,
    k: int = 3,
    source_tag: Optional[str] = None,
    min_score: float = 0.7
) -> str:
    """
    Query the knowledge base for information.
    
    This tool allows the agent to:
    1. Look up answers to customer questions
    2. Find relevant documentation
    3. Get context for specific topics
    
    Args:
        query: The question or topic to search for
        tenant_id: Tenant ID for namespace isolation
        call_session_id: Current call session ID for logging
        k: Number of results to retrieve
        source_tag: Optional filter by source tag
        min_score: Minimum relevance score threshold
        
    Returns:
        Formatted response with relevant information
    """
    try:
        logger.info(f"[RAG Tool] Query: '{query}' for tenant {tenant_id}")
        
        # Query the knowledge base
        results = await query_knowledge_base(
            tenant_id=tenant_id,
            query=query,
            k=k,
            source_tag=source_tag,
            min_score=min_score
        )
        
        if not results:
            return "I couldn't find specific information about that in my knowledge base. Let me connect you with a representative who can help."
        
        # Log the query if session ID provided
        if call_session_id:
            db = VoiceAgentDB()
            from uuid import UUID
            try:
                db.log_rag_query(
                    query=query,
                    results=results,
                    source_tag=source_tag,
                    call_session_id=UUID(call_session_id) if call_session_id else None
                )
                db.close()
            except Exception as e:
                logger.warning(f"Failed to log RAG query: {e}")
        
        # Format results for the agent
        formatted_response = format_rag_results(results, query)
        
        return formatted_response
        
    except Exception as e:
        logger.error(f"[RAG Tool] Error querying knowledge base: {e}")
        return "I encountered an issue searching for that information. Let me get a representative to assist you."


def format_rag_results(results: List[Dict[str, Any]], query: str) -> str:
    """Format RAG results for the LLM"""
    if not results:
        return "No relevant information found in the knowledge base."
    
    formatted = f"Based on my knowledge base, here's what I found about '{query}':\n\n"
    
    for i, result in enumerate(results, 1):
        content = result['content'].strip()
        # Truncate long content
        if len(content) > 500:
            content = content[:500] + "..."
        
        formatted += f"**Source {i}** (from {result['source']}):\n{content}\n\n"
    
    formatted += "\nUse this information to answer the customer's question accurately. If the information isn't sufficient or the question requires human expertise, offer to transfer them to a representative."
    
    return formatted


async def check_knowledge_base_available(tenant_id: str) -> bool:
    """Check if knowledge base has documents for tenant"""
    try:
        # Try a simple query to check if namespace has data
        results = await query_knowledge_base(
            tenant_id=tenant_id,
            query="test",
            k=1
        )
        return True  # If query succeeds, KB is available
    except Exception:
        return False
