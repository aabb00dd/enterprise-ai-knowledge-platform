from functools import lru_cache
from threading import RLock

import numpy as np

from .config import settings

cfg = settings()
model_lock = RLock()
REVISIONS = {
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
    "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1": "1427fd652930e4ba29e8149678df786c240d8825",
}


@lru_cache
def embedding_model():
    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(cfg.inference_threads)
    return SentenceTransformer(
        cfg.embedding_model,
        device="cpu",
        trust_remote_code=False,
        revision=cfg.embedding_revision or REVISIONS.get(cfg.embedding_model),
        model_kwargs={"use_safetensors": True},
    )


def embed(texts: list[str]) -> list[list[float]]:
    with model_lock:
        values: np.ndarray = embedding_model().encode(
            texts, batch_size=24, normalize_embeddings=True, show_progress_bar=False
        )
    return values.tolist()


@lru_cache
def reranker():
    import torch
    from sentence_transformers import CrossEncoder

    torch.set_num_threads(cfg.inference_threads)
    return CrossEncoder(
        cfg.rerank_model,
        device="cpu",
        trust_remote_code=False,
        revision=cfg.rerank_revision or REVISIONS.get(cfg.rerank_model),
        model_kwargs={"use_safetensors": True},
    )


def rerank(query: str, texts: list[str]) -> list[float]:
    with model_lock:
        scores = reranker().predict([(query, text) for text in texts], batch_size=12, show_progress_bar=False)
    return [float(score) for score in scores]
