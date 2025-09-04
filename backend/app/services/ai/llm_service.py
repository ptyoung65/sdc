from typing import Optional, List, Dict, Any, AsyncGenerator, Literal
from datetime import datetime, timezone
import asyncio
import json
from dataclasses import dataclass
from enum import Enum

from app.core.config import settings
from app.core.logging import logger
from app.core.exceptions import ValidationError


class LLMProvider(str, Enum):
    """Supported LLM providers"""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"
    COHERE = "cohere"
    HUGGINGFACE = "huggingface"
    OLLAMA = "ollama"


@dataclass
class LLMConfig:
    """LLM configuration"""
    provider: LLMProvider
    model_name: str
    api_key: Optional[str] = None
    api_base: Optional[str] = None
    max_tokens: int = 4000
    temperature: float = 0.7
    top_p: float = 1.0
    frequency_penalty: float = 0.0
    presence_penalty: float = 0.0
    timeout: int = 30
    retry_count: int = 3
    supports_streaming: bool = True
    supports_function_calling: bool = False
    cost_per_1k_tokens: float = 0.001


@dataclass
class LLMMessage:
    """LLM message format"""
    role: Literal["system", "user", "assistant", "function"]
    content: str
    name: Optional[str] = None
    function_call: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None


@dataclass
class LLMResponse:
    """LLM response format"""
    content: str
    provider: LLMProvider
    model: str
    usage: Dict[str, int]
    finish_reason: str
    metadata: Dict[str, Any]
    response_time: float
    created_at: datetime


class LLMService:
    """Multi-LLM service with provider abstraction"""
    
    def __init__(self):
        self.providers = {}
        self.default_configs = self._load_default_configs()
        self._initialize_providers()
    
    def _load_default_configs(self) -> Dict[LLMProvider, LLMConfig]:
        """Load default configurations for each provider"""
        return {
            LLMProvider.OPENAI: LLMConfig(
                provider=LLMProvider.OPENAI,
                model_name=getattr(settings, 'OPENAI_MODEL', 'gpt-4-turbo-preview'),
                api_key=getattr(settings, 'OPENAI_API_KEY', None),
                max_tokens=getattr(settings, 'OPENAI_MAX_TOKENS', 4000),
                temperature=getattr(settings, 'OPENAI_TEMPERATURE', 0.7),
                timeout=getattr(settings, 'OPENAI_TIMEOUT', 60),
                supports_streaming=True,
                supports_function_calling=True,
                cost_per_1k_tokens=0.00015
            ),
            LLMProvider.ANTHROPIC: LLMConfig(
                provider=LLMProvider.ANTHROPIC,
                model_name=getattr(settings, 'ANTHROPIC_MODEL', 'claude-3-sonnet-20240229'),
                api_key=getattr(settings, 'ANTHROPIC_API_KEY', None),
                max_tokens=getattr(settings, 'ANTHROPIC_MAX_TOKENS', 4000),
                temperature=getattr(settings, 'ANTHROPIC_TEMPERATURE', 0.7),
                timeout=getattr(settings, 'ANTHROPIC_TIMEOUT', 60),
                supports_streaming=True,
                supports_function_calling=True,
                cost_per_1k_tokens=0.003
            ),
            LLMProvider.GOOGLE: LLMConfig(
                provider=LLMProvider.GOOGLE,
                model_name=getattr(settings, 'GEMINI_MODEL', 'gemini-pro'),
                api_key=getattr(settings, 'GEMINI_API_KEY', None),
                max_tokens=getattr(settings, 'GEMINI_MAX_TOKENS', 4000),
                temperature=getattr(settings, 'GEMINI_TEMPERATURE', 0.7),
                timeout=getattr(settings, 'GEMINI_TIMEOUT', 60),
                supports_streaming=True,
                supports_function_calling=True,
                cost_per_1k_tokens=0.00125
            ),
            LLMProvider.OLLAMA: LLMConfig(
                provider=LLMProvider.OLLAMA,
                model_name="llama3.1:8b",
                api_base="http://localhost:11434",
                max_tokens=4000,
                temperature=0.7,
                supports_streaming=True,
                supports_function_calling=False,
                cost_per_1k_tokens=0.0  # Local model
            )
        }
    
    def _initialize_providers(self):
        """Initialize available providers based on configuration"""
        for provider, config in self.default_configs.items():
            try:
                if provider == LLMProvider.OPENAI and config.api_key:
                    self.providers[provider] = self._create_openai_client(config)
                elif provider == LLMProvider.ANTHROPIC and config.api_key:
                    self.providers[provider] = self._create_anthropic_client(config)
                elif provider == LLMProvider.GOOGLE and config.api_key:
                    self.providers[provider] = self._create_google_client(config)
                elif provider == LLMProvider.OLLAMA:
                    self.providers[provider] = self._create_ollama_client(config)
                    
                logger.info(f"Initialized {provider.value} provider")
                
            except Exception as e:
                logger.warning(f"Failed to initialize {provider.value} provider: {e}")
    
    def _create_openai_client(self, config: LLMConfig):
        """Create OpenAI client (mock implementation)"""
        return MockLLMClient(config)
    
    def _create_anthropic_client(self, config: LLMConfig):
        """Create Anthropic client (mock implementation)"""
        return MockLLMClient(config)
    
    def _create_google_client(self, config: LLMConfig):
        """Create Google client (mock implementation)"""
        return MockLLMClient(config)
    
    def _create_ollama_client(self, config: LLMConfig):
        """Create Ollama client (mock implementation)"""
        return MockLLMClient(config)
    
    async def generate_response(
        self,
        messages: List[LLMMessage],
        provider: Optional[LLMProvider] = None,
        model_override: Optional[str] = None,
        **kwargs
    ) -> LLMResponse:
        """Generate single response from LLM"""
        
        # Select provider
        selected_provider = provider or self._select_best_provider(messages)
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        config = self.default_configs[selected_provider]
        
        # Override model if specified
        if model_override:
            config.model_name = model_override
        
        # Merge kwargs with config
        generation_params = {
            "max_tokens": kwargs.get("max_tokens", config.max_tokens),
            "temperature": kwargs.get("temperature", config.temperature),
            "top_p": kwargs.get("top_p", config.top_p),
            "frequency_penalty": kwargs.get("frequency_penalty", config.frequency_penalty),
            "presence_penalty": kwargs.get("presence_penalty", config.presence_penalty),
        }
        
        start_time = datetime.now(timezone.utc)
        
        try:
            response = await client.generate(messages, generation_params)
            response_time = (datetime.now(timezone.utc) - start_time).total_seconds()
            
            return LLMResponse(
                content=response["content"],
                provider=selected_provider,
                model=config.model_name,
                usage=response["usage"],
                finish_reason=response["finish_reason"],
                metadata=response.get("metadata", {}),
                response_time=response_time,
                created_at=start_time
            )
            
        except Exception as e:
            logger.error(f"LLM generation failed for {selected_provider.value}: {e}")
            # Try fallback provider if available
            return await self._handle_fallback(messages, selected_provider, **kwargs)
    
    async def generate_stream(
        self,
        messages: List[LLMMessage],
        provider: Optional[LLMProvider] = None,
        model_override: Optional[str] = None,
        **kwargs
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Generate streaming response from LLM"""
        
        # Select provider
        selected_provider = provider or self._select_best_provider(messages)
        
        if selected_provider not in self.providers:
            raise ValidationError(f"Provider {selected_provider.value} is not available")
        
        client = self.providers[selected_provider]
        config = self.default_configs[selected_provider]
        
        if not config.supports_streaming:
            raise ValidationError(f"Provider {selected_provider.value} does not support streaming")
        
        # Override model if specified
        if model_override:
            config.model_name = model_override
        
        # Merge kwargs with config
        generation_params = {
            "max_tokens": kwargs.get("max_tokens", config.max_tokens),
            "temperature": kwargs.get("temperature", config.temperature),
            "top_p": kwargs.get("top_p", config.top_p),
        }
        
        start_time = datetime.now(timezone.utc)
        full_content = ""
        
        try:
            async for chunk in client.generate_stream(messages, generation_params):
                if chunk.get("content"):
                    full_content += chunk["content"]
                
                # Add metadata to chunks
                chunk.update({
                    "provider": selected_provider.value,
                    "model": config.model_name,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
                
                yield chunk
            
            # Final summary chunk
            response_time = (datetime.now(timezone.utc) - start_time).total_seconds()
            yield {
                "type": "summary",
                "provider": selected_provider.value,
                "model": config.model_name,
                "full_content": full_content,
                "response_time": response_time,
                "usage": {
                    "prompt_tokens": len(str(messages)) // 4,  # Rough estimate
                    "completion_tokens": len(full_content) // 4,
                    "total_tokens": (len(str(messages)) + len(full_content)) // 4
                }
            }
            
        except Exception as e:
            logger.error(f"LLM streaming failed for {selected_provider.value}: {e}")
            yield {
                "type": "error",
                "error": str(e),
                "provider": selected_provider.value
            }
    
    def _select_best_provider(self, messages: List[LLMMessage]) -> LLMProvider:
        """Select the best provider based on available providers and message context"""
        
        # Simple selection logic (can be enhanced with load balancing, cost optimization, etc.)
        available_providers = list(self.providers.keys())
        
        if not available_providers:
            raise ValidationError("No LLM providers are available")
        
        # Prefer providers in this order
        preference_order = [
            LLMProvider.ANTHROPIC,
            LLMProvider.OPENAI, 
            LLMProvider.GOOGLE,
            LLMProvider.OLLAMA
        ]
        
        for preferred in preference_order:
            if preferred in available_providers:
                return preferred
        
        # Fallback to first available
        return available_providers[0]
    
    async def _handle_fallback(
        self,
        messages: List[LLMMessage],
        failed_provider: LLMProvider,
        **kwargs
    ) -> LLMResponse:
        """Handle fallback to alternative provider"""
        
        # Get list of other available providers
        fallback_providers = [p for p in self.providers.keys() if p != failed_provider]
        
        if not fallback_providers:
            raise ValidationError("All LLM providers are unavailable")
        
        logger.info(f"Attempting fallback from {failed_provider.value} to {fallback_providers[0].value}")
        
        try:
            return await self.generate_response(
                messages=messages,
                provider=fallback_providers[0],
                **kwargs
            )
        except Exception as e:
            logger.error(f"Fallback provider {fallback_providers[0].value} also failed: {e}")
            raise ValidationError("All LLM providers failed to generate response")
    
    def get_available_providers(self) -> List[LLMProvider]:
        """Get list of available providers"""
        return list(self.providers.keys())
    
    def get_provider_info(self, provider: LLMProvider) -> Optional[LLMConfig]:
        """Get configuration info for a provider"""
        return self.default_configs.get(provider)
    
    async def health_check(self) -> Dict[str, Any]:
        """Check health of all providers"""
        health_status = {}
        
        for provider, client in self.providers.items():
            try:
                # Simple health check with a minimal request
                test_messages = [
                    LLMMessage(role="user", content="Hello")
                ]
                
                start_time = datetime.now(timezone.utc)
                response = await client.generate(test_messages, {"max_tokens": 10})
                response_time = (datetime.now(timezone.utc) - start_time).total_seconds()
                
                health_status[provider.value] = {
                    "status": "healthy",
                    "response_time": response_time,
                    "model": self.default_configs[provider].model_name
                }
                
            except Exception as e:
                health_status[provider.value] = {
                    "status": "unhealthy",
                    "error": str(e),
                    "model": self.default_configs[provider].model_name
                }
        
        return health_status


class MockLLMClient:
    """Mock LLM client for development/testing"""
    
    def __init__(self, config: LLMConfig):
        self.config = config
    
    async def generate(self, messages: List[LLMMessage], params: Dict[str, Any]) -> Dict[str, Any]:
        """Generate mock response"""
        await asyncio.sleep(0.5)  # Simulate API delay
        
        # Generate mock response based on last user message
        user_messages = [msg for msg in messages if msg.role == "user"]
        last_message = user_messages[-1].content if user_messages else "Hello"
        
        mock_responses = [
            f"이것은 {self.config.provider.value} ({self.config.model_name})의 모의 응답입니다.",
            f"'{last_message[:50]}{'...' if len(last_message) > 50 else ''}' 질문에 대한 답변입니다.",
            f"실제 AI 모델이 연결되면 더 정확한 답변을 제공할 것입니다.",
            f"현재 {params.get('temperature', 0.7)} 온도와 {params.get('max_tokens', 1000)} 최대 토큰으로 설정되어 있습니다."
        ]
        
        content = " ".join(mock_responses)
        
        return {
            "content": content,
            "usage": {
                "prompt_tokens": len(str(messages)) // 4,
                "completion_tokens": len(content) // 4,
                "total_tokens": (len(str(messages)) + len(content)) // 4
            },
            "finish_reason": "stop",
            "metadata": {
                "provider": self.config.provider.value,
                "model": self.config.model_name,
                "mock": True
            }
        }
    
    async def generate_stream(self, messages: List[LLMMessage], params: Dict[str, Any]) -> AsyncGenerator[Dict[str, Any], None]:
        """Generate mock streaming response"""
        
        # Generate mock response
        response = await self.generate(messages, params)
        content = response["content"]
        
        # Split content into chunks for streaming
        words = content.split()
        chunk_size = 3  # Words per chunk
        
        for i in range(0, len(words), chunk_size):
            chunk_words = words[i:i + chunk_size]
            chunk_content = " " + " ".join(chunk_words)
            
            yield {
                "type": "content",
                "content": chunk_content,
                "delta": chunk_content
            }
            
            await asyncio.sleep(0.1)  # Simulate streaming delay
        
        # Final chunk
        yield {
            "type": "complete",
            "usage": response["usage"],
            "finish_reason": response["finish_reason"]
        }