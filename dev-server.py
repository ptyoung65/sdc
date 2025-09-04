#!/usr/bin/env python3
"""
Simple development server for SDC backend
"""

import sys
import os
import subprocess
from pathlib import Path

# Add backend to Python path
backend_path = Path(__file__).parent / "backend"
sys.path.insert(0, str(backend_path))

# Set environment variables for development
os.environ.setdefault("DATABASE_URL", "postgresql://sdc_user:sdc_password@localhost:5432/sdc_dev")
os.environ.setdefault("SECRET_KEY", "dev-secret-key-not-for-production-use")
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("ELASTICSEARCH_URL", "http://localhost:9200")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("ANTHROPIC_API_KEY", "")
os.environ.setdefault("GEMINI_API_KEY", "AIzaSyCaLliKz0nuVcinlk2wBNYw4veFnVmMzH4")

if __name__ == "__main__":
    print("🚀 Starting SDC Development Server...")
    print(f"📁 Backend path: {backend_path}")
    print(f"🗃️  Database: {os.environ.get('DATABASE_URL')}")
    print(f"🔒 Debug mode: {os.environ.get('DEBUG')}")
    print()
    
    try:
        # Start the FastAPI server
        cmd = [
            sys.executable, "-m", "uvicorn", 
            "app.main:app",
            "--host", "0.0.0.0",
            "--port", "8000",
            "--reload",
            "--reload-dir", str(backend_path)
        ]
        
        subprocess.run(cmd, cwd=backend_path)
        
    except KeyboardInterrupt:
        print("\n👋 Development server stopped")
    except Exception as e:
        print(f"❌ Error starting server: {e}")
        sys.exit(1)