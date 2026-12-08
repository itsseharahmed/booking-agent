"""Test doubles shared across the suite."""

import hashlib
import math

from optometry.knowledge.embeddings import EMBEDDING_DIMENSIONS
from optometry.notifications.email import (
    EmailDeliveryError,
    EmailMessage,
)


class DeterministicEmbedder:
    """Hashing embedder that behaves like a real one for test purposes.

    Vectors are unit-norm and the same width as the production model, and
    texts that share words land closer together, so ordering assertions
    are meaningful without downloading a model.
    """

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self.dimensions = dimensions
        self.document_calls: list[list[str]] = []
        self.query_calls: list[str] = []

    def _vector(self, text: str) -> list[float]:
        values = [0.0] * self.dimensions

        for word in text.lower().split():
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            values[index] += 1.0

        norm = math.sqrt(sum(value * value for value in values))

        if norm == 0.0:
            # keep every stored vector unit-norm, as the real model does
            values[0] = 1.0
            return values

        return [value / norm for value in values]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_calls.append(list(texts))

        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.query_calls.append(text)

        return self._vector(text)


class RecordingEmailSender:
    """Keeps every message in a list instead of sending it.

    Tests assert on what would have gone out. Keeping the real
    EmailMessage objects rather than formatted strings means an
    assertion fails when a field moves, not only when wording changes.
    """

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    # records the message
    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


class FailingEmailSender:
    """Always refuses, for the paths that have to cope with an outage."""

    # refuses the message the way a provider rejection does
    def send(self, message: EmailMessage) -> None:
        raise EmailDeliveryError("Email provider unavailable in this test")
