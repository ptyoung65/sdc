#!/usr/bin/env python3
"""
Simple FastAPI server for development
"""

import os
from pathlib import Path

# Set environment variables
os.environ.setdefault("GEMINI_API_KEY", "AIzaSyCaLliKz0nuVcinlk2wBNYw4veFnVmMzH4")
os.environ.setdefault("SECRET_KEY", "dev-secret-key-not-for-production")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("DATABASE_URL", "postgresql://sdc_user:sdc_password@localhost:5432/sdc_dev")

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Dict, Any, Optional
import datetime

app = FastAPI(
    title="SDC Multi-LLM AI Service",
    description="Smart Document Chat with Multi-LLM Support",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class HealthResponse(BaseModel):
    status: str
    timestamp: str
    services: Dict[str, Any]

class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None

class ChatResponse(BaseModel):
    id: str
    content: str
    role: str
    timestamp: str

@app.get("/")
async def root():
    return {"message": "SDC Multi-LLM AI Service", "status": "running"}

@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint"""
    gemini_key = os.environ.get("GEMINI_API_KEY")
    
    return HealthResponse(
        status="healthy",
        timestamp=datetime.datetime.now().isoformat(),
        services={
            "api": "running",
            "gemini_configured": bool(gemini_key and len(gemini_key) > 20),
            "database": "mock",
            "cache": "mock"
        }
    )

@app.post("/api/v1/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """Simple chat endpoint for testing"""
    
    # Mock AI response using Gemini configuration
    gemini_key = os.environ.get("GEMINI_API_KEY", "")
    
    if not gemini_key:
        raise HTTPException(status_code=500, detail="Gemini API key not configured")
    
    # Simulate AI response
    mock_response = f"""안녕하세요! SDC Multi-LLM AI 서비스입니다.

사용자 메시지: "{request.message}"

현재 설정:
- Gemini API 키: ✓ 설정됨 ({gemini_key[:20]}...)
- 환경: {os.environ.get('ENVIRONMENT', 'unknown')}
- 타임스탬프: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

이것은 개발용 모의 응답입니다. 실제 AI 모델 연동 시 더 정확한 답변을 제공할 예정입니다."""

    return ChatResponse(
        id=f"msg_{datetime.datetime.now().timestamp()}",
        content=mock_response,
        role="assistant",
        timestamp=datetime.datetime.now().isoformat()
    )

@app.get("/api/v1/status")
async def get_status():
    """Get service status"""
    return {
        "service": "SDC Multi-LLM AI Service",
        "status": "running",
        "environment": os.environ.get("ENVIRONMENT", "unknown"),
        "gemini_configured": bool(os.environ.get("GEMINI_API_KEY")),
        "timestamp": datetime.datetime.now().isoformat()
    }

if __name__ == "__main__":
    import uvicorn
    print("🚀 Starting Simple SDC Development Server...")
    print(f"📍 Server will be available at: http://localhost:8000")
    print(f"🔧 Environment: {os.environ.get('ENVIRONMENT', 'unknown')}")
    print(f"🔑 Gemini API: {'Configured' if os.environ.get('GEMINI_API_KEY') else 'Not configured'}")
    print()
    
    uvicorn.run(
        "simple_server:app",
        host="0.0.0.0", 
        port=8000,
        reload=True,
        reload_dirs=["."]
    )