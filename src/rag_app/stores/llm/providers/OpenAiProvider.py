from openai import AsyncOpenAI
from typing import List, Union

from ..LLMinterface import LLMinterface
from ..LLMEnums import OpenAIEnums
from ..LLMErrors import LLMProviderError, EmbeddingError

class OpenAiProvider(LLMinterface):
    
    PROVIDER_NAME = "OpenAI"
    ROLES = OpenAIEnums
    
    def __init__(self, api_key: str, api_url: str=None, 
                 default_input_max_characters: int=1000,
                 default_generation_max_tokens: int=1000,
                 default_generation_temperature: float=0.1,
                 default_think: bool | str | None = None):
        
        super().__init__(
            api_key=api_key,
            default_input_max_characters=default_input_max_characters,
            default_generation_max_tokens=default_generation_max_tokens,
            default_generation_temperature=default_generation_temperature,
            default_think=default_think
        )
        
        self.api_url = api_url
        
        # OpenAI accepts at most 2048 texts per embedding request
        self.embedding_batch_size = 2048
        
        # async client, so waiting for the model does not block the FastAPI event loop
        self.client = AsyncOpenAI(
            api_key = self.api_key,
            base_url = self.api_url if self.api_url and len(self.api_url) else None
        )
     
    async def _generate_text(self, messages: list, max_output_tokens: int, temperature: float) -> str:
        
        try:
            request_kwargs = {
                "model": self.generation_model_id,
                "messages": messages,
                "max_completion_tokens": max_output_tokens,
                "temperature": temperature
            }

            if self.default_think is not None:
                request_kwargs["reasoning_effort"] = self.default_think

            response = await self.client.chat.completions.create(**request_kwargs)
        except Exception as e:
            raise LLMProviderError(f"OpenAI generation failed: {e}") from e
        
        if not response or not response.choices or not response.choices[0].message.content:
            finish_reason = response.choices[0].finish_reason if response and response.choices else None
            raise LLMProviderError(f"OpenAI returned no text (finish_reason={finish_reason})")
        
        return response.choices[0].message.content
     
    async def _embed_text(self, texts: Union[str, List[str]], document_type: str=None) -> list[list[float]]:
        if isinstance(texts, str):
            texts = [texts]
            
        # OpenAI embeddings are symmetric, document_type is accepted for interface parity
        try:
            response = await self.client.embeddings.create(
                model = self.embedding_model_id,
                input = [self._process_text(t) for t in texts]
            )
        except Exception as e:
            raise EmbeddingError(f"OpenAI embedding failed: {e}") from e
        
        if not response or not response.data:
            raise EmbeddingError("OpenAI returned no embeddings")
        
        # each item carries its own index, do not rely on the response order
        return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
    
    def construct_prompt(self, prompt: str, role: str):
        return{
            "role": role,
            "content": prompt
        }
