from typing import Optional, List, Dict, Any, AsyncGenerator, Union
from datetime import datetime, timezone
import asyncio
from dataclasses import dataclass
from enum import Enum
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import logger, audit_logger
from app.core.exceptions import ValidationError, ResourceNotFoundError
from app.services.ai.llm_service import LLMService, LLMProvider, LLMMessage
from app.services.ai.embedding_service import EmbeddingService, EmbeddingProvider
from app.services.ai.rag_service import RAGService, RAGStrategy, RAGConfig
from app.services.message import MessageService
from app.services.conversation import ConversationService
from app.models.message import Message
from app.models.conversation import Conversation


class TaskType(str, Enum):
    """AI task types"""
    CHAT = "chat"
    CHAT_WITH_RAG = "chat_with_rag"
    DOCUMENT_QA = "document_qa"
    SUMMARIZATION = "summarization"
    TRANSLATION = "translation"
    CODE_GENERATION = "code_generation"
    ANALYSIS = "analysis"


class TaskPriority(str, Enum):
    """Task priority levels"""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


@dataclass
class AITask:
    """AI processing task"""
    id: str
    type: TaskType
    priority: TaskPriority
    user_id: str
    conversation_id: Optional[str] = None
    message_id: Optional[str] = None
    query: Optional[str] = None
    context: Optional[Dict[str, Any]] = None
    config: Optional[Dict[str, Any]] = None
    created_at: datetime = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    status: str = "pending"
    result: Optional[Any] = None
    error: Optional[str] = None
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now(timezone.utc)


@dataclass
class ModelLoadBalancingConfig:
    """Load balancing configuration for models"""
    enable_load_balancing: bool = True
    max_concurrent_requests: int = 10
    request_timeout: int = 60
    fallback_enabled: bool = True
    health_check_interval: int = 300  # seconds
    cost_optimization: bool = True
    latency_optimization: bool = True


class AIOrchestrator:
    """Central AI orchestration service managing all AI operations"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
        self.llm_service = LLMService()
        self.embedding_service = EmbeddingService()
        self.rag_service = RAGService(db)
        self.message_service = MessageService(db)
        self.conversation_service = ConversationService(db)
        
        # Task management
        self.task_queue: List[AITask] = []
        self.active_tasks: Dict[str, AITask] = {}
        self.completed_tasks: Dict[str, AITask] = {}
        
        # Load balancing and monitoring
        self.load_balancing_config = ModelLoadBalancingConfig()
        self.request_metrics: Dict[str, List[float]] = {}
        self.provider_health: Dict[str, Dict[str, Any]] = {}
        
        # Background tasks
        self._monitoring_task: Optional[asyncio.Task] = None
        self._start_monitoring()
    
    def _start_monitoring(self):
        """Start background monitoring tasks"""
        if self._monitoring_task is None or self._monitoring_task.done():
            self._monitoring_task = asyncio.create_task(self._monitor_providers())
    
    async def _monitor_providers(self):
        """Background task to monitor provider health"""
        while True:
            try:
                # Check LLM providers
                llm_health = await self.llm_service.health_check()
                self.provider_health.update({
                    f"llm_{provider}": status 
                    for provider, status in llm_health.items()
                })
                
                # Check embedding providers
                embedding_health = await self.embedding_service.health_check()
                self.provider_health.update({
                    f"embedding_{provider}": status 
                    for provider, status in embedding_health.items()
                })
                
                logger.debug("Provider health check completed")
                
            except Exception as e:
                logger.error(f"Provider health monitoring failed: {e}")
            
            # Wait for next check
            await asyncio.sleep(self.load_balancing_config.health_check_interval)
    
    async def process_chat_message(
        self,
        message: str,
        user_id: str,
        conversation_id: str,
        use_rag: bool = False,
        document_ids: Optional[List[str]] = None,
        rag_strategy: Optional[RAGStrategy] = None,
        llm_provider: Optional[LLMProvider] = None,
        **kwargs
    ) -> Message:
        """Process a chat message with optional RAG enhancement"""
        
        # Create user message
        from app.schemas.message import MessageCreate
        
        user_message_data = MessageCreate(
            role="user",
            content=message,
            metadata={"use_rag": use_rag, "document_ids": document_ids}
        )
        
        user_message = await self.message_service.create_message(
            conversation_id=conversation_id,
            message_data=user_message_data,
            user_id=user_id
        )
        
        # Create AI task
        task = AITask(
            id=f"chat_{user_message.id}",
            type=TaskType.CHAT_WITH_RAG if use_rag else TaskType.CHAT,
            priority=TaskPriority.NORMAL,
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=user_message.id,
            query=message,
            context={
                "use_rag": use_rag,
                "document_ids": document_ids,
                "rag_strategy": rag_strategy.value if rag_strategy else None,
                "llm_provider": llm_provider.value if llm_provider else None
            },
            config=kwargs
        )
        
        # Process task
        result = await self._process_task(task)
        
        # Create assistant message with result
        assistant_message_data = MessageCreate(
            role="assistant",
            content=result.get("content", ""),
            metadata=result.get("metadata", {}),
            parent_message_id=user_message.id
        )
        
        assistant_message = await self.message_service.create_message(
            conversation_id=conversation_id,
            message_data=assistant_message_data,
            user_id=user_id
        )
        
        return assistant_message
    
    async def stream_chat_message(
        self,
        message: str,
        user_id: str,
        conversation_id: str,
        use_rag: bool = False,
        document_ids: Optional[List[str]] = None,
        rag_strategy: Optional[RAGStrategy] = None,
        llm_provider: Optional[LLMProvider] = None,
        **kwargs
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Stream chat message processing"""
        
        start_time = datetime.now(timezone.utc)
        
        # Create user message
        from app.schemas.message import MessageCreate
        
        user_message_data = MessageCreate(
            role="user",
            content=message,
            metadata={"use_rag": use_rag, "document_ids": document_ids}
        )
        
        user_message = await self.message_service.create_message(
            conversation_id=conversation_id,
            message_data=user_message_data,
            user_id=user_id
        )
        
        # Send user message confirmation
        yield {
            "type": "user_message",
            "message_id": user_message.id,
            "content": message,
            "timestamp": start_time.isoformat()
        }
        
        # Create assistant message for streaming response
        assistant_message_data = MessageCreate(
            role="assistant",
            content="",
            metadata={"status": "generating"},
            parent_message_id=user_message.id
        )
        
        assistant_message = await self.message_service.create_message(
            conversation_id=conversation_id,
            message_data=assistant_message_data,
            user_id=user_id
        )
        
        yield {
            "type": "assistant_message_start",
            "message_id": assistant_message.id,
            "parent_message_id": user_message.id,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # Stream response based on task type
        full_content = ""
        
        if use_rag:
            # Stream RAG response
            async for chunk in self.rag_service.stream_query(
                query=message,
                user_id=user_id,
                conversation_id=conversation_id,
                document_ids=document_ids,
                strategy=rag_strategy,
                **kwargs
            ):
                if chunk.get("content"):
                    full_content += chunk["content"]
                
                chunk.update({
                    "message_id": assistant_message.id,
                    "conversation_id": conversation_id
                })
                
                yield chunk
        else:
            # Stream regular chat response
            messages = await self._build_conversation_context(
                conversation_id, user_id, include_system_prompt=True
            )
            
            async for chunk in self.llm_service.generate_stream(
                messages=messages,
                provider=llm_provider,
                **kwargs
            ):
                if chunk.get("content"):
                    full_content += chunk["content"]
                
                chunk.update({
                    "message_id": assistant_message.id,
                    "conversation_id": conversation_id
                })
                
                yield chunk
        
        # Update assistant message with final content
        assistant_message.content = full_content
        assistant_message.metadata = {
            **assistant_message.metadata,
            "status": "completed",
            "use_rag": use_rag,
            "response_time": (datetime.now(timezone.utc) - start_time).total_seconds()
        }
        
        await self.db.commit()
        await self.db.refresh(assistant_message)
        
        # Final message
        yield {
            "type": "assistant_message_complete",
            "message_id": assistant_message.id,
            "content": full_content,
            "metadata": assistant_message.metadata,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # Log the interaction
        audit_logger.log_user_action(
            user_id=user_id,
            action="ai_chat_interaction",
            resource="conversation",
            resource_id=conversation_id,
            details={
                "user_message_id": user_message.id,
                "assistant_message_id": assistant_message.id,
                "use_rag": use_rag,
                "message_length": len(message),
                "response_length": len(full_content)
            }
        )
    
    async def process_document_qa(
        self,
        question: str,
        document_ids: List[str],
        user_id: str,
        rag_strategy: Optional[RAGStrategy] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """Process document Q&A task"""
        
        task = AITask(
            id=f"docqa_{datetime.now(timezone.utc).timestamp()}",
            type=TaskType.DOCUMENT_QA,
            priority=TaskPriority.NORMAL,
            user_id=user_id,
            query=question,
            context={
                "document_ids": document_ids,
                "rag_strategy": rag_strategy.value if rag_strategy else RAGStrategy.HYBRID.value
            },
            config=kwargs
        )
        
        return await self._process_task(task)
    
    async def process_summarization(
        self,
        text: str,
        user_id: str,
        summary_type: str = "abstract",
        max_length: Optional[int] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """Process text summarization task"""
        
        task = AITask(
            id=f"summary_{datetime.now(timezone.utc).timestamp()}",
            type=TaskType.SUMMARIZATION,
            priority=TaskPriority.NORMAL,
            user_id=user_id,
            query=text,
            context={
                "summary_type": summary_type,
                "max_length": max_length
            },
            config=kwargs
        )
        
        return await self._process_task(task)
    
    async def _process_task(self, task: AITask) -> Dict[str, Any]:
        """Process AI task based on type"""
        
        self.active_tasks[task.id] = task
        task.status = "processing"
        task.started_at = datetime.now(timezone.utc)
        
        try:
            if task.type == TaskType.CHAT:
                result = await self._process_chat_task(task)
            
            elif task.type == TaskType.CHAT_WITH_RAG:
                result = await self._process_rag_chat_task(task)
            
            elif task.type == TaskType.DOCUMENT_QA:
                result = await self._process_document_qa_task(task)
            
            elif task.type == TaskType.SUMMARIZATION:
                result = await self._process_summarization_task(task)
            
            else:
                raise ValidationError(f"Unsupported task type: {task.type}")
            
            task.status = "completed"
            task.completed_at = datetime.now(timezone.utc)
            task.result = result
            
            # Move to completed tasks
            self.completed_tasks[task.id] = task
            del self.active_tasks[task.id]
            
            return result
            
        except Exception as e:
            task.status = "failed"
            task.error = str(e)
            task.completed_at = datetime.now(timezone.utc)
            
            logger.error(f"Task {task.id} failed: {e}")
            
            # Move to completed tasks (with error)
            self.completed_tasks[task.id] = task
            if task.id in self.active_tasks:
                del self.active_tasks[task.id]
            
            raise
    
    async def _process_chat_task(self, task: AITask) -> Dict[str, Any]:
        """Process regular chat task"""
        
        # Build conversation context
        messages = await self._build_conversation_context(
            task.conversation_id,
            task.user_id,
            include_system_prompt=True
        )
        
        # Get LLM provider from context or use auto-selection
        provider_name = task.context.get("llm_provider")
        provider = LLMProvider(provider_name) if provider_name else None
        
        # Generate response
        response = await self.llm_service.generate_response(
            messages=messages,
            provider=provider,
            **(task.config or {})
        )
        
        return {
            "content": response.content,
            "metadata": {
                "provider": response.provider.value,
                "model": response.model,
                "usage": response.usage,
                "response_time": response.response_time,
                "task_type": task.type.value
            }
        }
    
    async def _process_rag_chat_task(self, task: AITask) -> Dict[str, Any]:
        """Process RAG-enhanced chat task"""
        
        strategy_name = task.context.get("rag_strategy", RAGStrategy.HYBRID.value)
        strategy = RAGStrategy(strategy_name)
        document_ids = task.context.get("document_ids")
        
        rag_response = await self.rag_service.query(
            query=task.query,
            user_id=task.user_id,
            conversation_id=task.conversation_id,
            document_ids=document_ids,
            strategy=strategy,
            **(task.config or {})
        )
        
        return {
            "content": rag_response.answer,
            "metadata": {
                "provider": rag_response.llm_response.provider.value,
                "model": rag_response.llm_response.model,
                "usage": rag_response.llm_response.usage,
                "response_time": rag_response.total_time,
                "retrieval_time": rag_response.retrieval_time,
                "generation_time": rag_response.generation_time,
                "num_sources": len(rag_response.sources),
                "strategy": rag_response.strategy.value,
                "task_type": task.type.value,
                "sources": [
                    {
                        "chunk_id": source.chunk.id,
                        "document_id": source.chunk.document_id,
                        "similarity_score": source.similarity_score,
                        "document_title": source.chunk.document.title if source.chunk.document else None
                    }
                    for source in rag_response.sources
                ]
            }
        }
    
    async def _process_document_qa_task(self, task: AITask) -> Dict[str, Any]:
        """Process document Q&A task"""
        
        strategy_name = task.context.get("rag_strategy", RAGStrategy.HYBRID.value)
        strategy = RAGStrategy(strategy_name)
        document_ids = task.context.get("document_ids", [])
        
        rag_response = await self.rag_service.query(
            query=task.query,
            user_id=task.user_id,
            document_ids=document_ids,
            strategy=strategy,
            **(task.config or {})
        )
        
        return {
            "answer": rag_response.answer,
            "sources": [
                {
                    "document_id": source.chunk.document_id,
                    "chunk_id": source.chunk.id,
                    "similarity_score": source.similarity_score,
                    "content_preview": source.chunk.content[:200] + "..." if len(source.chunk.content) > 200 else source.chunk.content,
                    "document_title": source.chunk.document.title if source.chunk.document else None
                }
                for source in rag_response.sources
            ],
            "metadata": {
                "strategy": strategy.value,
                "retrieval_time": rag_response.retrieval_time,
                "generation_time": rag_response.generation_time,
                "total_time": rag_response.total_time,
                "task_type": task.type.value
            }
        }
    
    async def _process_summarization_task(self, task: AITask) -> Dict[str, Any]:
        """Process text summarization task"""
        
        summary_type = task.context.get("summary_type", "abstract")
        max_length = task.context.get("max_length")
        
        # Build summarization prompt
        system_prompt = f"""당신은 텍스트 요약 전문가입니다. 주어진 텍스트를 {summary_type} 형식으로 요약해주세요."""
        
        if max_length:
            system_prompt += f" 요약은 {max_length}자 이내로 작성해주세요."
        
        messages = [
            LLMMessage(role="system", content=system_prompt),
            LLMMessage(role="user", content=f"다음 텍스트를 요약해주세요:\n\n{task.query}")
        ]
        
        response = await self.llm_service.generate_response(
            messages=messages,
            **(task.config or {})
        )
        
        return {
            "summary": response.content,
            "original_length": len(task.query),
            "summary_length": len(response.content),
            "compression_ratio": len(response.content) / len(task.query) if task.query else 0,
            "metadata": {
                "provider": response.provider.value,
                "model": response.model,
                "usage": response.usage,
                "response_time": response.response_time,
                "summary_type": summary_type,
                "task_type": task.type.value
            }
        }
    
    async def _build_conversation_context(
        self,
        conversation_id: str,
        user_id: str,
        include_system_prompt: bool = True,
        max_messages: int = 10
    ) -> List[LLMMessage]:
        """Build conversation context for LLM"""
        
        messages = []
        
        if include_system_prompt:
            system_prompt = """당신은 도움이 되고 정확한 AI 어시스턴트입니다. 사용자의 질문에 한국어로 친절하고 상세하게 답변해주세요. 
문서가 제공되면 해당 문서의 내용을 바탕으로 답변하고, 불확실한 내용은 추측하지 말고 모른다고 답변하세요."""
            
            messages.append(LLMMessage(role="system", content=system_prompt))
        
        # Get recent messages from conversation
        if conversation_id:
            try:
                recent_messages = await self.message_service.get_messages(
                    conversation_id=conversation_id,
                    user_id=user_id,
                    limit=max_messages
                )
                
                # Convert to LLM messages
                for msg in recent_messages:
                    if msg.role in ["user", "assistant"] and msg.content:
                        messages.append(LLMMessage(
                            role=msg.role,
                            content=msg.content,
                            metadata=msg.metadata
                        ))
                        
            except Exception as e:
                logger.warning(f"Failed to load conversation context: {e}")
        
        return messages
    
    async def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Get task status and result"""
        
        if task_id in self.active_tasks:
            task = self.active_tasks[task_id]
            return {
                "id": task.id,
                "type": task.type.value,
                "status": task.status,
                "created_at": task.created_at.isoformat(),
                "started_at": task.started_at.isoformat() if task.started_at else None,
                "progress": "processing"
            }
        
        elif task_id in self.completed_tasks:
            task = self.completed_tasks[task_id]
            return {
                "id": task.id,
                "type": task.type.value,
                "status": task.status,
                "created_at": task.created_at.isoformat(),
                "started_at": task.started_at.isoformat() if task.started_at else None,
                "completed_at": task.completed_at.isoformat() if task.completed_at else None,
                "result": task.result,
                "error": task.error
            }
        
        return None
    
    async def get_system_metrics(self) -> Dict[str, Any]:
        """Get system performance metrics"""
        
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "active_tasks": len(self.active_tasks),
            "completed_tasks": len(self.completed_tasks),
            "provider_health": self.provider_health,
            "task_queue_size": len(self.task_queue),
            "system_status": "healthy" if len(self.active_tasks) < self.load_balancing_config.max_concurrent_requests else "busy",
            "load_balancing": {
                "enabled": self.load_balancing_config.enable_load_balancing,
                "max_concurrent": self.load_balancing_config.max_concurrent_requests,
                "timeout": self.load_balancing_config.request_timeout
            }
        }
    
    async def health_check(self) -> Dict[str, Any]:
        """Comprehensive health check"""
        
        health_status = {
            "orchestrator": "healthy",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        # Check all AI services
        try:
            rag_health = await self.rag_service.health_check()
            health_status["rag_service"] = rag_health
        except Exception as e:
            health_status["rag_service"] = {"status": "unhealthy", "error": str(e)}
        
        # Add system metrics
        health_status["metrics"] = await self.get_system_metrics()
        
        return health_status
    
    def __del__(self):
        """Cleanup background tasks"""
        if self._monitoring_task and not self._monitoring_task.done():
            self._monitoring_task.cancel()