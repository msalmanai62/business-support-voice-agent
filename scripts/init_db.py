#!/usr/bin/env python3
"""
Database Initialization Script
Creates all database tables
"""

import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from voice_agent.database import init_database, engine
from voice_agent.models import Base

def main():
    print("Initializing database...")
    print(f"Database URL: {engine.url}")
    
    try:
        init_database()
        print("✓ Database tables created successfully")
        
        # List created tables
        from sqlalchemy import inspect
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        print(f"\nCreated tables ({len(tables)}):")
        for table in tables:
            print(f"  - {table}")
            
    except Exception as e:
        print(f"✗ Error creating database tables: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
