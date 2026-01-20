"""
Embedding Service - Local Embedding Generation

Uses sentence-transformers to generate embeddings locally (no external API needed).
Runs entirely in Docker using your existing resources.

Model: all-MiniLM-L6-v2
- Size: 80MB
- Speed: ~100 sentences/second on CPU
- Dimensions: 384 (optimized for semantic search)
- Quality: Good balance of speed and accuracy

Cost: $0 (runs locally)
"""

import asyncio
import logging
from functools import lru_cache
from typing import List, Optional, Union
from uuid import UUID

import torch
from sentence_transformers import SentenceTransformer
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message

logger = logging.getLogger(__name__)

# Model configuration
MODEL_NAME = "all-MiniLM-L6-v2"  # 384 dimensions, fast and accurate
EMBEDDING_DIM = 384
BATCH_SIZE = 32  # Process 32 texts at once for efficiency


class EmbeddingService:
    """
    Local embedding service using sentence-transformers.

    Features:
    - No external API calls (runs locally)
    - Batched processing for efficiency
    - Caching for repeated texts
    - Async-friendly with thread pool
    """

    def __init__(self):
        """Initialize the embedding model."""
        self._model: Optional[SentenceTransformer] = None
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info(f"EmbeddingService will use device: {self._device}")

    @property
    def model(self) -> SentenceTransformer:
        """Lazy load the model (only when first needed)."""
        if self._model is None:
            logger.info(f"Loading embedding model: {MODEL_NAME}")
            self._model = SentenceTransformer(MODEL_NAME, device=self._device)
            logger.info(f"Model loaded successfully on {self._device}")
        return self._model

    def embed_text(self, text: str) -> List[float]:
        """
        Generate embedding for a single text.

        Args:
            text: Text to embed

        Returns:
            384-dimensional embedding vector
        """
        if not text or not text.strip():
            # Return zero vector for empty text
            return [0.0] * EMBEDDING_DIM

        # Generate embedding (synchronous, but fast)
        embedding = self.model.encode(
            text,
            convert_to_numpy=True,
            show_progress_bar=False
        )

        return embedding.tolist()

    async def embed_text_async(self, text: str) -> List[float]:
        """
        Async wrapper for embedding generation.

        Runs in thread pool to avoid blocking event loop.
        """
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.embed_text, text)

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts efficiently.

        Args:
            texts: List of texts to embed

        Returns:
            List of embedding vectors
        """
        if not texts:
            return []

        # Filter out empty texts but preserve indices
        valid_texts = []
        valid_indices = []
        for i, text in enumerate(texts):
            if text and text.strip():
                valid_texts.append(text)
                valid_indices.append(i)

        if not valid_texts:
            return [[0.0] * EMBEDDING_DIM] * len(texts)

        # Generate embeddings in batch
        embeddings = self.model.encode(
            valid_texts,
            batch_size=BATCH_SIZE,
            convert_to_numpy=True,
            show_progress_bar=len(valid_texts) > 100
        )

        # Reconstruct full list with zero vectors for empty texts
        result = [[0.0] * EMBEDDING_DIM] * len(texts)
        for i, embedding in zip(valid_indices, embeddings):
            result[i] = embedding.tolist()

        return result

    async def embed_batch_async(self, texts: List[str]) -> List[List[float]]:
        """Async wrapper for batch embedding generation."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.embed_batch, texts)

    async def embed_conversation(
        self,
        conversation: Conversation,
        db: AsyncSession
    ) -> List[float]:
        """
        Generate embedding for a conversation summary.

        Combines:
        - Conversation outcome/tags
        - Summary text
        - Stage
        - Products discussed

        Args:
            conversation: Conversation object with rolling_summary loaded
            db: Database session

        Returns:
            Embedding vector
        """
        # Build embedding text from conversation metadata
        embedding_text_parts = []

        # Add tags/outcome
        if conversation.tags:
            embedding_text_parts.append(f"Outcome: {', '.join(conversation.tags)}")

        # Add rolling summary
        if hasattr(conversation, 'rolling_summary') and conversation.rolling_summary:
            summary = conversation.rolling_summary

            if summary.summary_text:
                embedding_text_parts.append(f"Summary: {summary.summary_text}")

            if summary.stage:
                embedding_text_parts.append(f"Stage: {summary.stage}")

            if summary.interested_products:
                products = ", ".join(summary.interested_products)
                embedding_text_parts.append(f"Products: {products}")

            if summary.mentioned_objections:
                objections = ", ".join(summary.mentioned_objections)
                embedding_text_parts.append(f"Objections: {objections}")

        # Combine all parts
        embedding_text = "\n".join(embedding_text_parts)

        if not embedding_text.strip():
            # Fallback: use first few messages
            if hasattr(conversation, 'messages') and conversation.messages:
                messages_text = " | ".join([
                    m.content[:100] for m in conversation.messages[:3]
                    if m.content
                ])
                embedding_text = f"Messages: {messages_text}"

        # Generate embedding
        embedding = await self.embed_text_async(embedding_text)

        logger.debug(
            f"Generated embedding for conversation {conversation.id}",
            extra={"embedding_length": len(embedding)}
        )

        return embedding

    async def embed_message(self, message: Message) -> List[float]:
        """
        Generate embedding for a single message.

        Args:
            message: Message object

        Returns:
            Embedding vector
        """
        return await self.embed_text_async(message.content or "")

    def get_embedding_dim(self) -> int:
        """Get the dimensionality of embeddings."""
        return EMBEDDING_DIM

    def get_model_info(self) -> dict:
        """Get information about the embedding model."""
        return {
            "model_name": MODEL_NAME,
            "embedding_dim": EMBEDDING_DIM,
            "device": self._device,
            "loaded": self._model is not None,
        }


# Singleton instance
_embedding_service: Optional[EmbeddingService] = None


def get_embedding_service() -> EmbeddingService:
    """Get or create the embedding service singleton."""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
