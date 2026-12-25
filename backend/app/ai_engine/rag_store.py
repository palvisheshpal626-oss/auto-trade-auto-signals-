"""M11 Local RAG Knowledge Base (FAISS + Sentence-Transformers / Offline Fallback)."""

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np

from app.ai_engine.models import RAGChunkCitation, RAGDocument, RAGStatus


class LocalRAGStore:
    """Local vector knowledge base for trading, MT5, MQL5, SMC, and risk rules."""

    def __init__(self, storage_dir: Path, embedding_dim: int = 384) -> None:
        self.storage_dir = storage_dir
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.embedding_dim = embedding_dim
        self.documents: dict[str, RAGDocument] = {}
        self.chunks: list[dict[str, Any]] = []
        self._vectors: np.ndarray | None = None
        self._faiss_index: Any = None
        self._embedder: Any = None
        self._embed_mode = "HASH_TRIGRAM_OFFLINE"
        self.last_indexed_utc: datetime | None = None

    def _try_load_embedder(self) -> None:
        if self._embedder is not None:
            return
        try:
            from sentence_transformers import SentenceTransformer

            self._embedder = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
            self._embed_mode = "sentence-transformers/all-MiniLM-L6-v2"
            self.embedding_dim = 384
        except Exception:
            self._embedder = None
            self._embed_mode = "HASH_TRIGRAM_OFFLINE"

    def _embed_texts(self, texts: list[str]) -> np.ndarray:
        self._try_load_embedder()
        if self._embedder is not None:
            try:
                vecs = np.asarray(
                    self._embedder.encode(texts, normalize_embeddings=True), dtype=np.float32
                )
                return vecs
            except Exception:
                pass

        # Deterministic offline char-trigram + word-token normalized embedding
        mat = np.zeros((len(texts), self.embedding_dim), dtype=np.float32)
        for row_idx, txt in enumerate(texts):
            low = f" {txt.lower()} "
            tokens = low.split()
            for tok in tokens:
                h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16)
                mat[row_idx, h % self.embedding_dim] += 1.5
            for i in range(max(0, len(low) - 2)):
                tri = low[i : i + 3]
                h = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=4).hexdigest(), 16)
                mat[row_idx, h % self.embedding_dim] += 0.5
            norm = float(np.linalg.norm(mat[row_idx]))
            if norm > 1e-9:
                mat[row_idx] /= norm
        return mat

    def _rebuild_index(self) -> None:
        if not self.chunks:
            self._vectors = None
            self._faiss_index = None
            return
        texts = [c["text"] for c in self.chunks]
        vecs = self._embed_texts(texts)
        self._vectors = vecs
        try:
            import faiss

            idx = faiss.IndexFlatIP(vecs.shape[1])
            idx.add(vecs)
            self._faiss_index = idx
        except Exception:
            self._faiss_index = None

    @staticmethod
    def _chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list[str]:
        cleaned = " ".join(text.split())
        if not cleaned:
            return []
        chunks: list[str] = []
        start = 0
        while start < len(cleaned):
            end = min(len(cleaned), start + chunk_size)
            chunks.append(cleaned[start:end])
            if end == len(cleaned):
                break
            start = max(start + 1, end - overlap)
        return chunks

    def ingest_text(
        self,
        title: str,
        text: str,
        doc_type: str = "TXT",
        source_path: str = "inline",
        section_ref: str = "sec-1",
    ) -> RAGDocument:
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        for existing in self.documents.values():
            if existing.content_hash == content_hash:
                return existing

        doc_id = f"DOC-{uuid4().hex[:10]}"
        now = datetime.now(UTC)
        parts = self._chunk_text(text)
        for i, part in enumerate(parts):
            self.chunks.append(
                {
                    "document_id": doc_id,
                    "document_name": title,
                    "section_ref": f"{section_ref}#chunk-{i + 1}",
                    "text": part,
                }
            )
        doc = RAGDocument(
            document_id=doc_id,
            title=title,
            doc_type=doc_type.upper(),
            source_path=source_path,
            chunk_count=len(parts),
            indexed_at_utc=now,
            content_hash=content_hash,
        )
        self.documents[doc_id] = doc
        self.last_indexed_utc = now
        self._rebuild_index()
        return doc

    def ingest_file(self, file_path: Path) -> RAGDocument:
        if not file_path.exists():
            raise FileNotFoundError(f"RAG file not found: {file_path}")
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(file_path))
            pages = [p.extract_text() or "" for p in reader.pages]
            text = "\n".join(pages)
            doc_type = "PDF"
        elif suffix in {".md", ".txt", ".csv", ".json"}:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
            doc_type = suffix.lstrip(".").upper()
        else:
            raise ValueError(f"Unsupported RAG document format: {suffix}")

        if not text.strip():
            raise ValueError(f"Extracted empty text from {file_path.name}")
        return self.ingest_text(
            title=file_path.name,
            text=text,
            doc_type=doc_type,
            source_path=str(file_path),
            section_ref="file",
        )

    def delete_document(self, document_id: str) -> bool:
        if document_id not in self.documents:
            return False
        del self.documents[document_id]
        self.chunks = [c for c in self.chunks if c["document_id"] != document_id]
        self._rebuild_index()
        return True

    def reindex_all(self) -> RAGStatus:
        self._rebuild_index()
        self.last_indexed_utc = datetime.now(UTC)
        return self.status()

    def search(self, query: str, top_k: int = 4) -> list[RAGChunkCitation]:
        if not self.chunks or not query.strip():
            return []
        q_vec = self._embed_texts([query])
        now = datetime.now(UTC)
        k = min(top_k, len(self.chunks))

        if self._faiss_index is not None:
            scores, indices = self._faiss_index.search(q_vec, k)
            pairs = list(zip(indices[0].tolist(), scores[0].tolist(), strict=True))
        elif self._vectors is not None:
            sims = (self._vectors @ q_vec[0]).tolist()
            ranked = sorted(enumerate(sims), key=lambda x: x[1], reverse=True)[:k]
            pairs = ranked
        else:
            return []

        citations: list[RAGChunkCitation] = []
        for idx, score in pairs:
            if idx < 0 or idx >= len(self.chunks):
                continue
            ch = self.chunks[idx]
            citations.append(
                RAGChunkCitation(
                    document_id=ch["document_id"],
                    document_name=ch["document_name"],
                    section_ref=ch["section_ref"],
                    text=ch["text"],
                    score=round(float(score), 4),
                    retrieved_at_utc=now,
                )
            )
        return citations

    def status(self) -> RAGStatus:
        return RAGStatus(
            backend="FAISS" if self._faiss_index is not None else "NUMPY_COSINE_FALLBACK",
            embedding_model=self._embed_mode,
            total_documents=len(self.documents),
            total_chunks=len(self.chunks),
            last_indexed_utc=self.last_indexed_utc,
        )

    def seed_builtin_trading_rules(self) -> None:
        """Seed verified local project trading, MT5, SMC, and risk reference rules."""
        if self.documents:
            return
        self.ingest_text(
            title="MT5 Execution & Forex Market Provenance Rules",
            text=(
                "Spot Forex is decentralized; MetaTrader 5 tick volume and broker DOM "
                "reflect single-broker liquidity rather than global interbank depth. "
                "Never fabricate order book levels or label estimated tick flow as exchange "
                "trade flow. Preserve broker-specific symbol suffixes such as EURUSD.a or BTCUSDm."
            ),
            doc_type="BUILTIN",
            source_path="master-blueprint",
            section_ref="sec-3.1",
        )
        self.ingest_text(
            title="Risk Firewall & Macro Blackout Governance",
            text=(
                "M18 Independent Risk Engine is an unbypassable pre-trade firewall enforcing "
                "daily/weekly/total drawdown limits, dynamic lot sizing, spread and stale-tick "
                "guards (>5s stale threshold), high-impact macro event lockouts (NFP, CPI, FOMC, "
                "ECB, BoE, BoJ, RBI, GDP), and an emergency Global Kill Switch. M11 agents and "
                "ML models are advisory only and never send orders."
            ),
            doc_type="BUILTIN",
            source_path="master-blueprint",
            section_ref="sec-5-M18",
        )
        self.ingest_text(
            title="SMC & Technical Analysis Non-Repainting Rules",
            text=(
                "Swing highs and lows requiring right-side bar confirmation must only become "
                "confirmed after those bars close, preventing lookahead bias. Do not mark every "
                "opposite-color candle as an Order Block; require structural break "
                "(BOS/CHoCH/MSS) and displacement. Maintain separate internal and external "
                "market structure."
            ),
            doc_type="BUILTIN",
            source_path="master-blueprint",
            section_ref="sec-5-M05",
        )
