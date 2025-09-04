from typing import Optional, List, Dict, Any, AsyncGenerator
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, desc
from sqlalchemy.orm import selectinload
import json
import asyncio

from app.core.exceptions import (
    ResourceNotFoundError,
    InsufficientPermissionsError,
    ValidationError
)
from app.models.message import Message
from app.models.conversation import Conversation
from app.models.user import User
from app.schemas.message import MessageCreate, MessageUpdate
from app.schemas.common import PaginationMeta
from app.core.logging import logger, audit_logger


class MessageService:
    """Message management service"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def get_message_by_id(
        self, 
        message_id: str,
        user_id: Optional[str] = None
    ) -> Optional[Message]:
        """Get message by ID with user access check"""
        stmt = select(Message).options(
            selectinload(Message.conversation)
        ).where(
            Message.id == message_id,
            Message.deleted_at.is_(None)
        )
        
        if user_id:
            stmt = stmt.join(Conversation).where(
                Conversation.user_id == user_id
            )
        
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_messages(
        self,
        conversation_id: str,
        user_id: str,
        limit: int = 50,
        before_message_id: Optional[str] = None,
        after_message_id: Optional[str] = None
    ) -> List[Message]:
        """Get messages from conversation with pagination"""
        
        # Verify user access to conversation
        conversation = await self._get_conversation_by_id(conversation_id, user_id)
        if not conversation:
            raise ResourceNotFoundError("Conversation", conversation_id)
        
        stmt = select(Message).where(
            and_(
                Message.conversation_id == conversation_id,
                Message.deleted_at.is_(None)
            )
        ).order_by(desc(Message.created_at)).limit(limit)
        
        # Pagination logic
        if before_message_id:
            before_message = await self.get_message_by_id(before_message_id, user_id)
            if before_message:
                stmt = stmt.where(Message.created_at < before_message.created_at)
        
        if after_message_id:
            after_message = await self.get_message_by_id(after_message_id, user_id)
            if after_message:
                stmt = stmt.where(Message.created_at > after_message.created_at)
        
        result = await self.db.execute(stmt)
        messages = result.scalars().all()
        
        # Return in chronological order (oldest first)
        return list(reversed(messages))
    
    async def create_message(
        self,
        conversation_id: str,
        message_data: MessageCreate,
        user_id: str
    ) -> Message:
        """Create new message in conversation"""
        
        # Verify user access to conversation
        conversation = await self._get_conversation_by_id(conversation_id, user_id)
        if not conversation:
            raise ResourceNotFoundError("Conversation", conversation_id)
        
        # Create message
        message = Message(
            conversation_id=conversation_id,
            role=message_data.role,
            content=message_data.content,
            metadata=message_data.metadata or {},
            parent_message_id=message_data.parent_message_id,
            created_by=user_id
        )
        
        self.db.add(message)
        
        # Update conversation's last message timestamp
        conversation.last_message_at = datetime.now(timezone.utc)
        conversation.message_count = (conversation.message_count or 0) + 1
        
        await self.db.commit()
        await self.db.refresh(message)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="create_message",
            resource="message",
            resource_id=message.id,
            details={
                "conversation_id": conversation_id,
                "role": message_data.role,
                "content_length": len(message_data.content or "")
            }
        )
        
        return message
    
    async def update_message(
        self,
        message_id: str,
        updates: MessageUpdate,
        user_id: str
    ) -> Message:
        """Update message"""
        message = await self.get_message_by_id(message_id, user_id)
        if not message:
            raise ResourceNotFoundError("Message", message_id)
        
        # Only allow updates to user's own messages or assistant messages in user's conversations
        if message.role == "user" and message.created_by != user_id:
            raise InsufficientPermissionsError("Cannot edit other user's messages")
        
        # Update fields
        update_data = updates.model_dump(exclude_unset=True)
        message.update_from_dict(update_data)
        message.updated_by = user_id
        
        await self.db.commit()
        await self.db.refresh(message)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="update_message",
            resource="message",
            resource_id=message_id,
            details=update_data
        )
        
        return message
    
    async def delete_message(
        self,
        message_id: str,
        user_id: str,
        soft_delete: bool = True
    ) -> bool:
        """Delete message"""
        message = await self.get_message_by_id(message_id, user_id)
        if not message:
            raise ResourceNotFoundError("Message", message_id)
        
        # Only allow deletion of user's own messages
        if message.created_by != user_id:
            raise InsufficientPermissionsError("Cannot delete other user's messages")
        
        if soft_delete:
            message.soft_delete()
            message.updated_by = user_id
        else:
            await self.db.delete(message)
        
        # Update conversation message count
        if message.conversation:
            message.conversation.message_count = max(
                (message.conversation.message_count or 1) - 1, 0
            )
        
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="delete_message",
            resource="message",
            resource_id=message_id,
            details={"soft_delete": soft_delete}
        )
        
        return True
    
    async def regenerate_response(
        self,
        message_id: str,
        user_id: str
    ) -> Message:
        """Regenerate AI response for a message"""
        original_message = await self.get_message_by_id(message_id, user_id)
        if not original_message:
            raise ResourceNotFoundError("Message", message_id)
        
        if original_message.role != "assistant":
            raise ValidationError("Can only regenerate assistant messages")
        
        # Create new message with regenerated flag
        new_message = Message(
            conversation_id=original_message.conversation_id,
            role="assistant",
            content="",  # Will be filled by AI service
            metadata={
                "regenerated_from": original_message.id,
                "regenerated_at": datetime.now(timezone.utc).isoformat(),
                "status": "generating"
            },
            parent_message_id=original_message.parent_message_id,
            created_by=user_id
        )
        
        self.db.add(new_message)
        await self.db.commit()
        await self.db.refresh(new_message)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="regenerate_message",
            resource="message",
            resource_id=new_message.id,
            details={"original_message_id": original_message.id}
        )
        
        return new_message
    
    async def stream_message_response(
        self,
        message: Message,
        content_generator: AsyncGenerator[str, None]
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Stream AI response content and update message"""
        full_content = ""
        
        try:
            async for chunk in content_generator:
                if chunk:
                    full_content += chunk
                    
                    # Yield streaming response
                    yield {
                        "type": "content",
                        "message_id": message.id,
                        "content": chunk,
                        "full_content": full_content
                    }
            
            # Update message with final content
            message.content = full_content
            message.metadata = {
                **message.metadata,
                "status": "completed",
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "content_length": len(full_content)
            }
            
            await self.db.commit()
            await self.db.refresh(message)
            
            # Yield completion event
            yield {
                "type": "complete",
                "message_id": message.id,
                "content": full_content,
                "metadata": message.metadata
            }
            
        except Exception as e:
            # Mark message as failed
            message.metadata = {
                **message.metadata,
                "status": "failed",
                "error": str(e),
                "failed_at": datetime.now(timezone.utc).isoformat()
            }
            
            await self.db.commit()
            
            yield {
                "type": "error",
                "message_id": message.id,
                "error": str(e)
            }
            
            raise
    
    async def search_messages(
        self,
        user_id: str,
        query: str,
        conversation_id: Optional[str] = None,
        limit: int = 50
    ) -> List[Message]:
        """Search messages by content"""
        
        stmt = (
            select(Message)
            .join(Conversation)
            .where(
                and_(
                    Conversation.user_id == user_id,
                    Conversation.deleted_at.is_(None),
                    Message.deleted_at.is_(None),
                    func.lower(Message.content).like(f"%{query.lower()}%")
                )
            )
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        
        if conversation_id:
            stmt = stmt.where(Message.conversation_id == conversation_id)
        
        result = await self.db.execute(stmt)
        return result.scalars().all()
    
    async def get_message_statistics(
        self,
        user_id: str,
        conversation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get message statistics"""
        
        base_stmt = (
            select(Message)
            .join(Conversation)
            .where(
                and_(
                    Conversation.user_id == user_id,
                    Conversation.deleted_at.is_(None),
                    Message.deleted_at.is_(None)
                )
            )
        )
        
        if conversation_id:
            base_stmt = base_stmt.where(Message.conversation_id == conversation_id)
        
        # Total messages
        total_stmt = select(func.count()).select_from(base_stmt.subquery())
        total_result = await self.db.execute(total_stmt)
        total_messages = total_result.scalar() or 0
        
        # User messages
        user_stmt = select(func.count()).select_from(
            base_stmt.where(Message.role == "user").subquery()
        )
        user_result = await self.db.execute(user_stmt)
        user_messages = user_result.scalar() or 0
        
        # Assistant messages
        assistant_messages = total_messages - user_messages
        
        # Average message length
        avg_length_stmt = select(func.avg(func.length(Message.content))).select_from(
            base_stmt.subquery()
        )
        avg_length_result = await self.db.execute(avg_length_stmt)
        avg_message_length = avg_length_result.scalar() or 0
        
        return {
            "total_messages": total_messages,
            "user_messages": user_messages,
            "assistant_messages": assistant_messages,
            "average_message_length": round(float(avg_message_length), 1)
        }
    
    # Helper methods
    async def _get_conversation_by_id(
        self, 
        conversation_id: str, 
        user_id: str
    ) -> Optional[Conversation]:
        """Get conversation by ID with user access check"""
        stmt = select(Conversation).where(
            and_(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
                Conversation.deleted_at.is_(None)
            )
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _mock_ai_response_generator(
        self, 
        user_message: str
    ) -> AsyncGenerator[str, None]:
        """Mock AI response generator for development"""
        response_parts = [
            f"안녕하세요! '{user_message[:50]}{'...' if len(user_message) > 50 else ''}'에 대한 ",
            "답변을 드리겠습니다.\n\n",
            "이것은 개발용 모의 응답입니다. ",
            "실제 AI 모델이 연결되면 ",
            "더 정확하고 유용한 답변을 ",
            "제공할 예정입니다.\n\n",
            "추가 질문이 있으시면 ",
            "언제든 말씀해 주세요!"
        ]
        
        for part in response_parts:
            yield part
            await asyncio.sleep(0.1)  # Simulate streaming delay