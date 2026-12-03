"""Gemini embeddings (free tier model gemini-embedding-001). Only used when GEMINI_API_KEY is set."""
import numpy as np


class GeminiEmbedder:
    def __init__(self, api_key: str, model: str, dim: int = 768) -> None:
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model, self.dim = model, dim

    def embed(self, texts: list[str]) -> np.ndarray:
        from google.genai import types

        res = self.client.models.embed_content(
            model=self.model, contents=texts,
            config=types.EmbedContentConfig(output_dimensionality=self.dim),
        )
        vecs = np.array([e.values for e in (res.embeddings or [])], dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return vecs / np.where(norms == 0, 1, norms)
