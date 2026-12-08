"""Text embeddings for the purchase memory (Phase 20). Amazon Bedrock (Cohere Embed
Multilingual v3 by default: Spanish and English in the same space), paid with AWS credits.
Tests use FakeEmbedder (PROCURE_EMBEDDINGS=fake): deterministic, no network."""

import hashlib
import json
import math
import os
import re
import time
import unicodedata
from functools import cache
from typing import Literal, Protocol

DIMENSIONS = 1024
Kind = Literal["document", "query"]


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str], kind: Kind = "document") -> list[list[float]]: ...


class BedrockEmbedder:
    def __init__(self, model: str | None = None, region: str | None = None):
        import boto3

        self.model = model or os.environ.get(
            "PROCURE_EMBEDDING_MODEL", "cohere.embed-multilingual-v3"
        )
        self.client = boto3.client(
            "bedrock-runtime", region_name=region or os.environ.get("AWS_REGION", "us-east-1")
        )

    def embed(self, texts: list[str], kind: Kind = "document") -> list[list[float]]:
        from procurement_agent.llm.usage import current_scope, default_usage_log

        vectors: list[list[float]] = []
        for start in range(0, len(texts), 90):  # Cohere accepts up to 96 texts per call
            batch = [t[:2000] for t in texts[start : start + 90]]
            body = {
                "texts": batch,
                "input_type": "search_query" if kind == "query" else "search_document",
            }
            began = time.perf_counter()
            response = self.client.invoke_model(modelId=self.model, body=json.dumps(body))
            vectors += json.loads(response["body"].read())["embeddings"]
            _record(default_usage_log(), self.model, batch, began, current_scope())
        return vectors


def _record(log, model: str, texts: list[str], began: float, scope) -> None:
    """AI cost of embeddings (approximate tokens: characters / 4)."""
    from types import SimpleNamespace

    from procurement_agent.llm.usage import record_call, usage_scope

    tokens = sum(len(t) for t in texts) // 4
    usage = SimpleNamespace(input_tokens=tokens, output_tokens=0)
    with usage_scope(purpose=(scope.purpose if scope else None) or "embeddings"):
        record_call(log, model, usage, (time.perf_counter() - began) * 1000, None)


class FakeEmbedder:
    """Bag of word stems hashed into the vector: similar wording → similar vectors."""

    model = "fake-embeddings"

    def embed(self, texts: list[str], kind: Kind = "document") -> list[list[float]]:
        return [self._one(t) for t in texts]

    @staticmethod
    def _one(text: str) -> list[float]:
        plain = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
        vector = [0.0] * DIMENSIONS
        for word in re.findall(r"[a-z0-9]+", plain):
            stem = word[:5]
            vector[int(hashlib.md5(stem.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]


@cache
def default_embedder() -> Embedder:
    if os.environ.get("PROCURE_EMBEDDINGS") == "fake":
        return FakeEmbedder()
    return BedrockEmbedder()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
