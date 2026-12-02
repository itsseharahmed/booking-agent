"""Text embedding for clinic knowledge retrieval."""

from functools import lru_cache
from typing import Protocol, runtime_checkable

# BAAI/bge-small-en-v1.5 returns unit-norm 384-dimension vectors, so the
# stored column width and the cosine operator both depend on this value.
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIMENSIONS = 384


@runtime_checkable
class Embedder(Protocol):
    """Produces vectors for stored documents and for search queries."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    """Local ONNX embedder; needs no API key and no network after setup."""

    def __init__(self, model_name: str = EMBEDDING_MODEL_NAME) -> None:
        self.model_name = model_name

    def _model(self) -> object:
        return _load_model(self.model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        model = self._model()

        # fastembed returns numpy arrays; the database layer wants lists
        return [
            [float(value) for value in vector]
            for vector in model.embed(texts)  # type: ignore[attr-defined]
        ]

    def embed_query(self, text: str) -> list[float]:
        model = self._model()

        vectors = list(model.query_embed([text]))  # type: ignore[attr-defined]

        return [float(value) for value in vectors[0]]


# the model is several hundred megabytes, so one process loads it once
@lru_cache(maxsize=2)
def _load_model(model_name: str) -> object:
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=model_name)


# provides the embedder used by the application
@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    return FastEmbedEmbedder()
