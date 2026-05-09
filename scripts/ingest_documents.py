#!/usr/bin/env python3
"""
Document Ingestion Script
Add documents (PDF, TXT) to the RAG knowledge base
"""

import asyncio
import argparse
import logging
import os
import sys
from pathlib import Path
from typing import List

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice_agent.rag import ingest_documents
from voice_agent.db_operations import VoiceAgentDB

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def ingest_single_file(
    file_path: str,
    source_tag: str,
    tenant_id: str = "default",
    metadata: dict = None
) -> dict:
    """Ingest a single file"""
    if not os.path.exists(file_path):
        return {
            "success": False,
            "error": f"File not found: {file_path}"
        }
    
    result = await ingest_documents(
        tenant_id=tenant_id,
        sources=[file_path],
        source_tag=source_tag,
        metadata=metadata
    )
    
    return {
        "success": result["chunks_added"] > 0,
        "chunks_added": result["chunks_added"],
        "sources_processed": result["sources_processed"],
        "sources_failed": result["sources_failed"],
        "namespace": result["namespace"]
    }


async def ingest_directory(
    directory: str,
    source_tag: str,
    tenant_id: str = "default",
    extensions: List[str] = None,
    recursive: bool = True
) -> dict:
    """Ingest all documents from a directory"""
    if extensions is None:
        extensions = ['.pdf', '.txt', '.md']
    
    dir_path = Path(directory)
    if not dir_path.exists():
        return {
            "success": False,
            "error": f"Directory not found: {directory}"
        }
    
    # Find all matching files
    files = []
    if recursive:
        for ext in extensions:
            files.extend(dir_path.rglob(f"*{ext}"))
    else:
        for ext in extensions:
            files.extend(dir_path.glob(f"*{ext}"))
    
    if not files:
        return {
            "success": False,
            "error": f"No matching files found in {directory}"
        }
    
    logger.info(f"Found {len(files)} files to ingest from {directory}")
    
    # Ingest all files
    result = await ingest_documents(
        tenant_id=tenant_id,
        sources=[str(f) for f in files],
        source_tag=source_tag
    )
    
    return {
        "success": True,
        "chunks_added": result["chunks_added"],
        "files_processed": len(result["sources_processed"]),
        "files_failed": len(result["sources_failed"]),
        "namespace": result["namespace"]
    }


def list_documents(tenant_id: str = "default", source_tag: str = None) -> list:
    """List documents in the knowledge base"""
    db = VoiceAgentDB()
    
    query = db.session.query(db.session.query().select_from(db.session.query().column('knowledge_documents').c))
    
    if source_tag:
        query = query.filter(db.session.query().column('source_tag') == source_tag)
    
    docs = query.all()
    
    result = []
    for doc in docs:
        result.append({
            "id": str(doc.id),
            "source": doc.source,
            "source_tag": doc.source_tag,
            "document_type": doc.document_type.value,
            "title": doc.title,
            "created_at": doc.created_at.isoformat(),
            "chunks": len(doc.chunks) if hasattr(doc, 'chunks') else 0
        })
    
    db.close()
    return result


def main():
    parser = argparse.ArgumentParser(description="Ingest documents into RAG knowledge base")
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Ingest file command
    ingest_file = subparsers.add_parser('file', help='Ingest a single file')
    ingest_file.add_argument('path', help='Path to the file')
    ingest_file.add_argument('--tag', required=True, help='Source tag (e.g., support_docs, faq)')
    ingest_file.add_argument('--tenant', default='default', help='Tenant ID')
    ingest_file.add_argument('--title', help='Document title')
    
    # Ingest directory command
    ingest_dir = subparsers.add_parser('directory', help='Ingest all files from a directory')
    ingest_dir.add_argument('path', help='Path to the directory')
    ingest_dir.add_argument('--tag', required=True, help='Source tag (e.g., support_docs, faq)')
    ingest_dir.add_argument('--tenant', default='default', help='Tenant ID')
    ingest_dir.add_argument('--ext', nargs='+', default=['.pdf', '.txt', '.md'],
                           help='File extensions to ingest (default: .pdf .txt .md)')
    ingest_dir.add_argument('--no-recursive', action='store_true',
                           help='Do not recurse into subdirectories')
    
    # List command
    list_cmd = subparsers.add_parser('list', help='List ingested documents')
    list_cmd.add_argument('--tenant', default='default', help='Tenant ID')
    list_cmd.add_argument('--tag', help='Filter by source tag')
    
    # Delete command
    delete_cmd = subparsers.add_parser('delete', help='Delete documents from knowledge base')
    delete_cmd.add_argument('source', help='Source path or document ID to delete')
    delete_cmd.add_argument('--tenant', default='default', help='Tenant ID')
    delete_cmd.add_argument('--tag', help='Source tag')
    
    args = parser.parse_args()
    
    if args.command == 'file':
        metadata = {}
        if args.title:
            metadata['title'] = args.title
        
        result = asyncio.run(ingest_single_file(
            args.path, args.tag, args.tenant, metadata
        ))
        
        if result["success"]:
            print(f"✓ Successfully ingested {result['chunks_added']} chunks from {args.path}")
            print(f"  Namespace: {result['namespace']}")
        else:
            print(f"✗ Failed: {result.get('error', 'Unknown error')}")
            return 1
            
    elif args.command == 'directory':
        result = asyncio.run(ingest_directory(
            args.path, args.tag, args.tenant, args.ext, not args.no_recursive
        ))
        
        if result["success"]:
            print(f"✓ Successfully ingested {result['chunks_added']} chunks from {result['files_processed']} files")
            print(f"  Namespace: {result['namespace']}")
            if result['files_failed'] > 0:
                print(f"  Warning: {result['files_failed']} files failed")
        else:
            print(f"✗ Failed: {result.get('error', 'Unknown error')}")
            return 1
            
    elif args.command == 'list':
        docs = list_documents(args.tenant, args.tag)
        
        if not docs:
            print("No documents found in knowledge base")
        else:
            print(f"Found {len(docs)} documents:")
            for doc in docs:
                print(f"  [{doc['source_tag']}] {doc['title'] or doc['source']}")
                print(f"    Type: {doc['document_type']}, Chunks: {doc['chunks']}, Created: {doc['created_at']}")
    
    elif args.command == 'delete':
        from voice_agent.rag import delete_document_from_kb
        
        success = delete_document_from_kb(args.tenant, args.source, args.tag)
        
        if success:
            print(f"✓ Deleted document: {args.source}")
        else:
            print(f"✗ Failed to delete document: {args.source}")
            return 1
    
    else:
        parser.print_help()
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
