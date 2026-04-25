"""BGE-Large embedding service using BAAI/bge-large-en-v1.5.

Loads the SentenceTransformer model lazily on first embed() call.
CPU-bound encode() runs in a thread pool via run_in_executor to avoid
blocking the asyncio event loop.

Model details:
  - Name:      BAAI/bge-large-en-v1.5
  - Dimension: 1024
  - Normalize: L2-normalize by default (improves cosine similarity accuracy)
  - Batch:     32 texts per inference call (configurable)
"""

import asyncio
import time
from typing import Any

import structlog

from app.services.embeddings.base import EmbeddingRequest, EmbeddingResponse, EmbeddingService

log = structlog.stdlib.get_logger()

_MODEL_NAME = "BAAI/bge-large-en-v1.5"
_EMBEDDING_DIM = 1024
_DEFAULT_BATCH_SIZE = 32


class BgeEmbeddingService(EmbeddingService):
    """Embedding service backed by BAAI/bge-large-en-v1.5 via SentenceTransformers.

    The model is loaded once on the first embed() call (lazy initialization).
    Subsequent calls reuse the in-memory model without reloading.

    Concurrency note:
      SentenceTransformer.encode() is synchronous and CPU-bound. It is dispatched
      to a ThreadPoolExecutor via run_in_executor so the event loop remains free
      during inference.
    """

    def __init__(self, batch_size: int = _DEFAULT_BATCH_SIZE) -> None:
        self._batch_size = batch_size
        self._model: Any = None  # loaded lazily on first embed()

    def get_dimension(self) -> int:
        """Return the embedding dimension for bge-large-en-v1.5 (1024)."""
        return _EMBEDDING_DIM

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        """Embed a batch of texts using BAAI/bge-large-en-v1.5.

        Loads the model on first call. Encodes in the thread pool to avoid
        blocking the event loop. Normalizes embeddings when request.normalize
        is True.

        Args:
            request: List of texts to embed and optional normalize flag.

        Returns:
            EmbeddingResponse with embeddings matrix, model name, and dimension.
        """
        start = time.monotonic()

        model = self._get_model()

        loop = asyncio.get_event_loop()
        embeddings_array = await loop.run_in_executor(
            None,
            self._encode_sync,
            model,
            request.texts,
            request.normalize,
        )

        duration_ms = int((time.monotonic() - start) * 1000)
        log.debug(
            "embedding_complete",
            model=_MODEL_NAME,
            texts_count=len(request.texts),
            duration_ms=duration_ms,
        )

        return EmbeddingResponse(
            embeddings=embeddings_array,
            model=_MODEL_NAME,
            embedding_dim=_EMBEDDING_DIM,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _get_model(self) -> Any:
        """Return the cached SentenceTransformer model, loading it on first call."""
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # type: ignore[import]

            log.info("bge_model_loading", model=_MODEL_NAME)
            self._model = SentenceTransformer(_MODEL_NAME)
            log.info("bge_model_loaded", model=_MODEL_NAME, dimension=_EMBEDDING_DIM)

        return self._model

    def _encode_sync(
        self,
        model: Any,
        texts: list[str],
        normalize: bool,
    ) -> list[list[float]]:
        """Synchronous encode call — runs in a thread pool executor.

        Processes texts in batches of self._batch_size to bound peak memory.

        Returns:
            2-D Python list of shape [len(texts), embedding_dim].
        """
        import numpy as np  # type: ignore[import]

        all_embeddings: list[list[float]] = []

        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            batch_embeddings = model.encode(
                batch,
                normalize_embeddings=normalize,
                show_progress_bar=False,
            )
            if isinstance(batch_embeddings, np.ndarray):
                all_embeddings.extend(batch_embeddings.tolist())
            else:
                all_embeddings.extend(batch_embeddings)

        return all_embeddings
