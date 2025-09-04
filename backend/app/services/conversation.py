from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ResourceNotFoundError,
    InsufficientPermissionsError,
    ValidationError
)
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import User
from app.schemas.conversation import ConversationUpdate, ConversationSearchRequest
from app.schemas.common import PaginationMeta
from app.core.logging import logger, audit_logger


class ConversationService:
    """Conversation management service"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def get_conversation_by_id(
        self, 
        conversation_id: str,
        user_id: Optional[str] = None
    ) -> Optional[Conversation]:
        """Get conversation by ID with user access check"""
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.deleted_at.is_(None)
        )
        
        if user_id:
            stmt = stmt.where(Conversation.user_id == user_id)
        
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_conversations(
        self,
        user_id: str,
        page: int = 1,
        limit: int = 20,
        search_params: Optional[ConversationSearchRequest] = None
    ) -> tuple[List[Conversation], PaginationMeta]:
        """Get paginated list of user conversations"""
        
        stmt = select(Conversation).where(
            and_(
                Conversation.user_id == user_id,
                Conversation.deleted_at.is_(None)
            )
        )
        
        # Apply search filters
        if search_params:
            if search_params.query:
                search_term = f"%{search_params.query.lower()}%"
                stmt = stmt.where(
                    or_(
                        func.lower(Conversation.title).like(search_term),
                        func.lower(Conversation.summary).like(search_term)
                    )
                )
            
            if search_params.is_archived is not None:
                stmt = stmt.where(Conversation.is_archived == search_params.is_archived)
            
            if search_params.is_pinned is not None:
                stmt = stmt.where(Conversation.is_pinned == search_params.is_pinned)
            
            if search_params.created_after:
                stmt = stmt.where(Conversation.created_at >= search_params.created_after)
            
            if search_params.created_before:
                stmt = stmt.where(Conversation.created_at <= search_params.created_before)
            
            if search_params.tags:
                # Filter by tags (JSON array contains any of the specified tags)
                for tag in search_params.tags:
                    stmt = stmt.where(Conversation.tags.op('?')(tag))
        
        # Get total count
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar() or 0
        
        # Apply pagination and ordering
        offset = (page - 1) * limit
        stmt = (
            stmt
            .order_by(
                desc(Conversation.is_pinned),
                desc(Conversation.last_message_at)
            )
            .offset(offset)
            .limit(limit)
        )
        
        result = await self.db.execute(stmt)
        conversations = result.scalars().all()
        
        pagination = PaginationMeta.create(
            total=total,
            page=page,
            limit=limit
        )
        
        return list(conversations), pagination
    
    async def create_conversation(
        self,
        user_id: str,
        title: Optional[str] = None,
        system_prompt: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Conversation:
        """Create new conversation"""
        
        # Check user conversation limit
        user_conversation_count = await self._get_user_conversation_count(user_id)
        user = await self._get_user_by_id(user_id)
        
        if user and user_conversation_count >= user.max_conversations:
            raise ValidationError(f"사용자 대화 한도에 도달했습니다 ({user.max_conversations}개)")
        
        conversation = Conversation(
            user_id=user_id,
            title=title or "새 대화",
            system_prompt=system_prompt,
            metadata=metadata or {},
            created_by=user_id
        )
        
        self.db.add(conversation)
        await self.db.commit()
        await self.db.refresh(conversation)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="create_conversation",
            resource="conversation",
            resource_id=conversation.id,
            details={"title": conversation.title}
        )
        
        return conversation
    
    async def update_conversation(
        self,
        conversation_id: str,
        updates: ConversationUpdate,
        user_id: str
    ) -> Conversation:
        """Update conversation"""
        conversation = await self.get_conversation_by_id(conversation_id, user_id)
        if not conversation:
            raise ResourceNotFoundError("Conversation", conversation_id)
        
        # Update fields
        update_data = updates.model_dump(exclude_unset=True)
        conversation.update_from_dict(update_data)
        conversation.updated_by = user_id
        
        await self.db.commit()
        await self.db.refresh(conversation)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="update_conversation",
            resource="conversation",
            resource_id=conversation_id,
            details=update_data
        )
        
        return conversation
    
    async def delete_conversation(
        self,
        conversation_id: str,
        user_id: str,
        soft_delete: bool = True
    ) -> bool:
        """Delete conversation"""
        conversation = await self.get_conversation_by_id(conversation_id, user_id)
        if not conversation:
            raise ResourceNotFoundError("Conversation", conversation_id)
        
        if soft_delete:
            conversation.soft_delete()
            conversation.updated_by = user_id
        else:
            await self.db.delete(conversation)
        
        await self.db.commit()
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="delete_conversation",
            resource="conversation",
            resource_id=conversation_id,
            details={"soft_delete": soft_delete}
        )
        
        return True
    
    async def get_conversation_with_messages(
        self,
        conversation_id: str,
        user_id: str,
        limit: int = 50,
        before_message_id: Optional[str] = None
    ) -> Optional[Conversation]:
        """Get conversation with recent messages"""
        conversation = await self.get_conversation_by_id(conversation_id, user_id)
        if not conversation:
            return None
        
        # Build message query
        message_stmt = (
            select(Message)
            .where(
                and_(
                    Message.conversation_id == conversation_id,
                    Message.deleted_at.is_(None)
                )
            )
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        
        if before_message_id:
            # Get messages before a specific message (for pagination)
            before_message = await self._get_message_by_id(before_message_id)
            if before_message:
                message_stmt = message_stmt.where(
                    Message.created_at < before_message.created_at
                )
        
        message_result = await self.db.execute(message_stmt)
        messages = list(reversed(message_result.scalars().all()))
        
        # Attach messages to conversation
        conversation.messages = messages
        
        return conversation
    
    async def archive_conversation(
        self,
        conversation_id: str,
        user_id: str,
        archive: bool = True
    ) -> Conversation:
        """Archive or unarchive conversation"""
        conversation = await self.get_conversation_by_id(conversation_id, user_id)
        if not conversation:
            raise ResourceNotFoundError("Conversation", conversation_id)
        
        conversation.is_archived = archive
        conversation.updated_by = user_id
        
        await self.db.commit()
        await self.db.refresh(conversation)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="archive_conversation" if archive else "unarchive_conversation",
            resource="conversation",
            resource_id=conversation_id
        )
        
        return conversation
    
    async def pin_conversation(
        self,
        conversation_id: str,
        user_id: str,
        pin: bool = True
    ) -> Conversation:
        """Pin or unpin conversation"""
        conversation = await self.get_conversation_by_id(conversation_id, user_id)
        if not conversation:
            raise ResourceNotFoundError("Conversation", conversation_id)
        
        conversation.is_pinned = pin
        conversation.updated_by = user_id
        
        await self.db.commit()
        await self.db.refresh(conversation)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="pin_conversation" if pin else "unpin_conversation",
            resource="conversation",
            resource_id=conversation_id
        )
        
        return conversation
    
    async def update_conversation_title(
        self,
        conversation_id: str,
        user_id: str,
        auto_generate: bool = False
    ) -> Conversation:
        """Update conversation title based on messages"""
        conversation = await self.get_conversation_with_messages(
            conversation_id, user_id, limit=5
        )
        
        if not conversation or not conversation.messages:
            raise ResourceNotFoundError("Conversation", conversation_id)
        
        if auto_generate:
            # Generate title from first few messages
            first_messages = conversation.messages[:3]
            content_parts = []
            
            for msg in first_messages:
                if msg.content and len(msg.content) > 0:
                    content_parts.append(msg.content[:100])
            
            if content_parts:
                combined_content = " ".join(content_parts)
                # Simple title generation (could be enhanced with AI)
                if len(combined_content) > 50:
                    title = combined_content[:47] + "..."
                else:
                    title = combined_content
                    
                conversation.title = title or "새 대화"
        
        conversation.updated_by = user_id
        await self.db.commit()
        await self.db.refresh(conversation)
        
        return conversation
    
    async def get_conversation_statistics(self, user_id: str) -> Dict[str, Any]:
        """Get conversation statistics for user"""
        
        # Total conversations
        total_stmt = select(func.count(Conversation.id)).where(
            and_(
                Conversation.user_id == user_id,
                Conversation.deleted_at.is_(None)
            )
        )
        total_result = await self.db.execute(total_stmt)
        total_conversations = total_result.scalar() or 0
        
        # Active conversations
        active_stmt = select(func.count(Conversation.id)).where(
            and_(
                Conversation.user_id == user_id,
                Conversation.deleted_at.is_(None),
                Conversation.is_archived == False
            )
        )
        active_result = await self.db.execute(active_stmt)
        active_conversations = active_result.scalar() or 0
        
        # Pinned conversations
        pinned_stmt = select(func.count(Conversation.id)).where(
            and_(
                Conversation.user_id == user_id,
                Conversation.deleted_at.is_(None),
                Conversation.is_pinned == True
            )
        )
        pinned_result = await self.db.execute(pinned_stmt)
        pinned_conversations = pinned_result.scalar() or 0
        
        # Total messages
        message_stmt = (
            select(func.count(Message.id))
            .select_from(Message)
            .join(Conversation)
            .where(
                and_(
                    Conversation.user_id == user_id,
                    Conversation.deleted_at.is_(None),
                    Message.deleted_at.is_(None)
                )
            )
        )
        message_result = await self.db.execute(message_stmt)
        total_messages = message_result.scalar() or 0
        
        return {
            "total_conversations": total_conversations,
            "active_conversations": active_conversations,
            "archived_conversations": total_conversations - active_conversations,
            "pinned_conversations": pinned_conversations,
            "total_messages": total_messages,
            "average_messages_per_conversation": (
                round(total_messages / total_conversations, 1) 
                if total_conversations > 0 else 0
            )
        }
    
    # Helper methods
    async def _get_user_conversation_count(self, user_id: str) -> int:
        """Get user's conversation count"""
        stmt = select(func.count(Conversation.id)).where(
            and_(
                Conversation.user_id == user_id,
                Conversation.deleted_at.is_(None)
            )
        )
        result = await self.db.execute(stmt)
        return result.scalar() or 0
    
    async def _get_user_by_id(self, user_id: str) -> Optional[User]:
        """Get user by ID"""
        stmt = select(User).where(
            User.id == user_id,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_message_by_id(self, message_id: str) -> Optional[Message]:
        """Get message by ID"""
        stmt = select(Message).where(
            Message.id == message_id,
            Message.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()