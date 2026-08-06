#!/usr/bin/env python3
"""
Database Initialization Script
Creates all database tables
"""

import sys
import os

from voice_agent.database import init_database, drop_all_tables, sync_engine
from voice_agent.models import Base

def main():
    print("Initializing database...")
    print(f"Database URL: {sync_engine.url}")
    
    try:
        ## drop all tables ## use it carefully
        drop_all_tables() ## use it carefully

        print("All existing tables have been deleted.")
        init_database()
        print("✓ Database tables created successfully")
        
        # List created tables
        from sqlalchemy import inspect
        inspector = inspect(sync_engine)
        tables = inspector.get_table_names()
        print(f"\nCreated tables ({len(tables)}):")
        for table in tables:
            print(f"  - {table}")
            
    except Exception as e:
        print(f"✗ Error creating database tables: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
