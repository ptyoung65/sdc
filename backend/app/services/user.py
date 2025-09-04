from typing import Optional, List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    ResourceNotFoundError,
    ResourceAlreadyExistsError,
    ValidationError,
    InsufficientPermissionsError
)
from app.models.user import User
from app.models.conversation import Conversation
from app.models.document import Document
from app.schemas.user import UserUpdate, UserSearchRequest, AdminUserUpdate
from app.schemas.common import PaginationMeta
from app.core.logging import logger, audit_logger


class UserService:
    """User management service"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def get_user_by_id(self, user_id: str) -> Optional[User]:
        """Get user by ID"""
        stmt = select(User).where(
            User.id == user_id,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_user_by_email(self, email: str) -> Optional[User]:
        """Get user by email"""
        stmt = select(User).where(
            User.email == email,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_user_by_username(self, username: str) -> Optional[User]:
        """Get user by username"""
        stmt = select(User).where(
            User.username == username,
            User.deleted_at.is_(None)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_users(
        self,
        page: int = 1,
        limit: int = 20,
        search_params: Optional[UserSearchRequest] = None
    ) -> tuple[List[User], PaginationMeta]:
        """Get paginated list of users"""
        
        # Build base query
        stmt = select(User).where(User.deleted_at.is_(None))
        
        # Apply search filters
        if search_params:
            if search_params.query:
                search_term = f"%{search_params.query.lower()}%"
                stmt = stmt.where(
                    or_(
                        func.lower(User.username).like(search_term),
                        func.lower(User.email).like(search_term),
                        func.lower(User.display_name).like(search_term)
                    )
                )
            
            if search_params.is_active is not None:
                stmt = stmt.where(User.is_active == search_params.is_active)
            
            if search_params.is_verified is not None:
                stmt = stmt.where(User.is_verified == search_params.is_verified)
            
            if search_params.is_superuser is not None:
                stmt = stmt.where(User.is_superuser == search_params.is_superuser)
            
            if search_params.created_after:
                stmt = stmt.where(User.created_at >= search_params.created_after)
            
            if search_params.created_before:
                stmt = stmt.where(User.created_at <= search_params.created_before)
        
        # Get total count
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar() or 0
        
        # Apply pagination and ordering
        offset = (page - 1) * limit
        stmt = stmt.order_by(desc(User.created_at)).offset(offset).limit(limit)
        
        # Execute query
        result = await self.db.execute(stmt)
        users = result.scalars().all()
        
        # Create pagination metadata
        pagination = PaginationMeta.create(
            total=total,
            page=page,
            limit=limit
        )
        
        return list(users), pagination
    
    async def update_user(
        self,
        user_id: str,
        updates: UserUpdate,
        current_user_id: Optional[str] = None
    ) -> User:
        """Update user information"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        # Update fields
        update_data = updates.model_dump(exclude_unset=True)
        user.update_from_dict(update_data)
        user.updated_by = current_user_id
        
        await self.db.commit()
        await self.db.refresh(user)
        
        # Log the update
        if current_user_id:
            audit_logger.log_user_action(
                user_id=current_user_id,
                action="update_user_profile",
                resource="user",
                resource_id=user_id,
                details=update_data
            )
        
        return user
    
    async def admin_update_user(
        self,
        user_id: str,
        updates: AdminUserUpdate,
        admin_user_id: str
    ) -> User:
        """Update user information (admin only)"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        # Update fields
        update_data = updates.model_dump(exclude_unset=True)
        user.update_from_dict(update_data)
        user.updated_by = admin_user_id
        
        await self.db.commit()
        await self.db.refresh(user)
        
        # Log the admin update
        audit_logger.log_user_action(
            user_id=admin_user_id,
            action="admin_update_user",
            resource="user",
            resource_id=user_id,
            details=update_data
        )
        
        return user
    
    async def delete_user(
        self,
        user_id: str,
        admin_user_id: Optional[str] = None,
        soft_delete: bool = True
    ) -> bool:
        """Delete user account"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        if soft_delete:
            user.soft_delete()
            user.updated_by = admin_user_id
        else:
            await self.db.delete(user)
        
        await self.db.commit()
        
        # Log the deletion
        if admin_user_id:
            audit_logger.log_user_action(
                user_id=admin_user_id,
                action="delete_user_account",
                resource="user",
                resource_id=user_id,
                details={"soft_delete": soft_delete}
            )
        
        return True
    
    async def get_user_statistics(self) -> Dict[str, Any]:
        """Get user statistics"""
        
        # Total users
        total_stmt = select(func.count(User.id)).where(User.deleted_at.is_(None))
        total_result = await self.db.execute(total_stmt)
        total_users = total_result.scalar() or 0
        
        # Active users
        active_stmt = select(func.count(User.id)).where(
            and_(User.deleted_at.is_(None), User.is_active == True)
        )
        active_result = await self.db.execute(active_stmt)
        active_users = active_result.scalar() or 0
        
        # Verified users
        verified_stmt = select(func.count(User.id)).where(
            and_(User.deleted_at.is_(None), User.is_verified == True)
        )
        verified_result = await self.db.execute(verified_stmt)
        verified_users = verified_result.scalar() or 0
        
        # New users (today, this week, this month)
        from datetime import datetime, timedelta, timezone
        
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = today_start - timedelta(days=now.weekday())
        month_start = today_start.replace(day=1)
        
        # Today
        today_stmt = select(func.count(User.id)).where(
            and_(
                User.deleted_at.is_(None),
                User.created_at >= today_start
            )
        )
        today_result = await self.db.execute(today_stmt)
        new_users_today = today_result.scalar() or 0
        
        # This week
        week_stmt = select(func.count(User.id)).where(
            and_(
                User.deleted_at.is_(None),
                User.created_at >= week_start
            )
        )
        week_result = await self.db.execute(week_stmt)
        new_users_this_week = week_result.scalar() or 0
        
        # This month
        month_stmt = select(func.count(User.id)).where(
            and_(
                User.deleted_at.is_(None),
                User.created_at >= month_start
            )
        )
        month_result = await self.db.execute(month_stmt)
        new_users_this_month = month_result.scalar() or 0
        
        return {
            "total_users": total_users,
            "active_users": active_users,
            "verified_users": verified_users,
            "new_users_today": new_users_today,
            "new_users_this_week": new_users_this_week,
            "new_users_this_month": new_users_this_month
        }
    
    async def get_user_profile(self, user_id: str) -> Optional[User]:
        """Get user profile with additional information"""
        stmt = select(User).options(
            selectinload(User.conversations),
            selectinload(User.documents)
        ).where(
            User.id == user_id,
            User.deleted_at.is_(None)
        )
        
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def check_username_available(self, username: str, exclude_user_id: Optional[str] = None) -> bool:
        """Check if username is available"""
        stmt = select(User.id).where(
            User.username == username,
            User.deleted_at.is_(None)
        )
        
        if exclude_user_id:
            stmt = stmt.where(User.id != exclude_user_id)
        
        result = await self.db.execute(stmt)
        existing_user = result.scalar_one_or_none()
        
        return existing_user is None
    
    async def check_email_available(self, email: str, exclude_user_id: Optional[str] = None) -> bool:
        """Check if email is available"""
        stmt = select(User.id).where(
            User.email == email,
            User.deleted_at.is_(None)
        )
        
        if exclude_user_id:
            stmt = stmt.where(User.id != exclude_user_id)
        
        result = await self.db.execute(stmt)
        existing_user = result.scalar_one_or_none()
        
        return existing_user is None
    
    async def get_user_activity_summary(self, user_id: str) -> Dict[str, Any]:
        """Get user activity summary"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        # Get conversation count
        conv_stmt = select(func.count(Conversation.id)).where(
            and_(
                Conversation.user_id == user_id,
                Conversation.deleted_at.is_(None)
            )
        )
        conv_result = await self.db.execute(conv_stmt)
        conversation_count = conv_result.scalar() or 0
        
        # Get document count
        doc_stmt = select(func.count(Document.id)).where(
            and_(
                Document.user_id == user_id,
                Document.deleted_at.is_(None)
            )
        )
        doc_result = await self.db.execute(doc_stmt)
        document_count = doc_result.scalar() or 0
        
        # Get total storage used
        storage_stmt = select(func.sum(Document.file_size)).where(
            and_(
                Document.user_id == user_id,
                Document.deleted_at.is_(None)
            )
        )
        storage_result = await self.db.execute(storage_stmt)
        total_storage_bytes = storage_result.scalar() or 0
        total_storage_mb = total_storage_bytes / (1024 * 1024)
        
        return {
            "conversation_count": conversation_count,
            "document_count": document_count,
            "total_storage_used_mb": round(total_storage_mb, 2),
            "last_login_at": user.last_login_at,
            "account_age_days": (datetime.now(timezone.utc) - user.created_at).days
        }
    
    async def update_user_preferences(
        self,
        user_id: str,
        preferences: Dict[str, Any]
    ) -> User:
        """Update user preferences"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        # Update metadata with preferences
        current_metadata = user.metadata or {}
        current_metadata.update(preferences)
        user.metadata = current_metadata
        
        await self.db.commit()
        await self.db.refresh(user)
        
        audit_logger.log_user_action(
            user_id=user_id,
            action="update_preferences",
            details=preferences
        )
        
        return user
    
    async def get_user_quota_info(self, user_id: str) -> Dict[str, Any]:
        """Get user quota information"""
        user = await self.get_user_by_id(user_id)
        if not user:
            raise ResourceNotFoundError("User", user_id)
        
        # Get current usage
        activity = await self.get_user_activity_summary(user_id)
        
        return {
            "conversations": {
                "used": activity["conversation_count"],
                "limit": user.max_conversations,
                "percentage": (activity["conversation_count"] / user.max_conversations) * 100 if user.max_conversations > 0 else 0
            },
            "documents": {
                "used": activity["document_count"],
                "limit": user.max_documents,
                "percentage": (activity["document_count"] / user.max_documents) * 100 if user.max_documents > 0 else 0
            },
            "storage": {
                "used_mb": activity["total_storage_used_mb"],
                "limit_mb": user.max_file_size_mb * user.max_documents,  # Approximate limit
                "percentage": (activity["total_storage_used_mb"] / (user.max_file_size_mb * user.max_documents)) * 100 if user.max_documents > 0 else 0
            }
        }
    
    async def bulk_update_users(
        self,
        user_ids: List[str],
        updates: Dict[str, Any],
        admin_user_id: str
    ) -> tuple[int, List[str]]:
        """Bulk update multiple users"""
        successful_count = 0
        failed_ids = []
        
        for user_id in user_ids:
            try:
                user = await self.get_user_by_id(user_id)
                if not user:
                    failed_ids.append(user_id)
                    continue
                
                user.update_from_dict(updates)
                user.updated_by = admin_user_id
                successful_count += 1
                
            except Exception as e:
                logger.error(f"Failed to update user {user_id}: {e}")
                failed_ids.append(user_id)
        
        if successful_count > 0:
            await self.db.commit()
        
        # Log bulk update
        audit_logger.log_user_action(
            user_id=admin_user_id,
            action="bulk_update_users",
            details={
                "successful_count": successful_count,
                "failed_count": len(failed_ids),
                "updates": updates
            }
        )
        
        return successful_count, failed_ids