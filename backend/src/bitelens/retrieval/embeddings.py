"""Local deterministic fixture for the vector retrieval path."""

import re
import unicodedata
from hashlib import blake2b
from typing import Protocol

DIMENSIONS = 128
MIN_SIMILARITY = 0.25

# A few common Argentine forms for the synthetic retrieval cases.
ALIASES = {
    "aguacate": "palta",
    "arvejas": "arveja",
    "batata": "boniato",
    "calabaza": "zapallo",
    "choclos": "choclo",
    "patata": "papa",
}


class Embedder(Protocol):
    model_id: str

    def embed(self, text: str) -> list[float]: ...


class FakeEmbedder:
    model_id = "hash-words-v1"

    def embed(self, text: str) -> list[float]:
        normalized = unicodedata.normalize("NFKD", text.casefold())
        plain = "".join(char for char in normalized if not unicodedata.combining(char))
        vector = [0.0] * DIMENSIONS
        for word in set(re.findall(r"[a-z0-9]+", plain)):
            token = ALIASES.get(word, word)
            index = int.from_bytes(blake2b(token.encode(), digest_size=8).digest()) % DIMENSIONS
            vector[index] = 1.0
        return vector
