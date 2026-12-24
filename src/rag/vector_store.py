
import hashlib
import json
from pathlib import Path

import faiss
import numpy as np

from src.core.log_config import get_logger
from src.rag.chunking import chunk_documents
from src.rag.embedding import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
    embed_chunks,
)
from src.rag.loader import load_documents

logger = get_logger("rag.vector_store")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

VECTOR_DIR = PROJECT_ROOT / "data" / "faiss"

INDEX_PATH = VECTOR_DIR / "knowledge.index"
METADATA_PATH = VECTOR_DIR / "metadata.json"
HASH_PATH = VECTOR_DIR / "document_hashes.json"
EMBEDDINGS_PATH = VECTOR_DIR / "embeddings.npy"

# Change this if the chunking implementation changes.
CHUNKING_VERSION = "heading-split-v1"


def calculate_hash(content: str) -> str:
    """Generate a SHA-256 hash for document content."""

    return hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest()


def calculate_document_hashes(documents) -> dict:
    """Calculate hashes for all loaded documents."""

    return {
        document.source: calculate_hash(document.content)
        for document in documents
    }


def create_metadata(chunks) -> list[dict]:
    """Convert chunks into JSON-serializable metadata."""

    metadata = []

    for chunk in chunks:
        metadata.append({
            "source": chunk.source,
            "heading": chunk.heading,
            "content": chunk.content,
            "status": chunk.status,
            "effective_from": (
                chunk.effective_from.isoformat()
                if chunk.effective_from
                else None
            ),
        })

    return metadata


def load_saved_data():
    """Load existing index, metadata, hashes and embeddings."""

    required_files = [
        INDEX_PATH,
        METADATA_PATH,
        HASH_PATH,
        EMBEDDINGS_PATH,
    ]

    if not all(path.exists() for path in required_files):
        return None

    try:
        index = faiss.read_index(str(INDEX_PATH))

        with METADATA_PATH.open("r", encoding="utf-8") as file:
            metadata = json.load(file)

        with HASH_PATH.open("r", encoding="utf-8") as file:
            saved_hashes = json.load(file)

        embeddings = np.load(EMBEDDINGS_PATH)

        if index.d != EMBEDDING_DIMENSIONS:
            return None

        if index.ntotal != len(metadata):
            return None

        if len(metadata) != len(embeddings):
            return None

        if embeddings.shape[1] != EMBEDDING_DIMENSIONS:
            return None

        if index.ntotal == 0:
            return None

        return index, metadata, saved_hashes, embeddings

    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        logger.exception("Saved vector store is invalid.")
        return None


def save_vector_store(index, metadata, hashes, embeddings):
    """Save all vector-store files."""

    VECTOR_DIR.mkdir(parents=True, exist_ok=True)

    index_temp = VECTOR_DIR / "knowledge.tmp.index"
    metadata_temp = VECTOR_DIR / "metadata.tmp.json"
    hash_temp = VECTOR_DIR / "document_hashes.tmp.json"
    embeddings_temp = VECTOR_DIR / "embeddings.tmp.npy"

    faiss.write_index(index, str(index_temp))

    with metadata_temp.open("w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=4, ensure_ascii=False)

    with hash_temp.open("w", encoding="utf-8") as file:
        json.dump(hashes, file, indent=4, ensure_ascii=False)

    with embeddings_temp.open("wb") as file:
        np.save(file, embeddings)

    index_temp.replace(INDEX_PATH)
    metadata_temp.replace(METADATA_PATH)
    hash_temp.replace(HASH_PATH)
    embeddings_temp.replace(EMBEDDINGS_PATH)


def build_vector_store():
    """
    Build or incrementally update the FAISS vector store.

    Unchanged documents reuse their saved embeddings.
    New and modified documents receive new embeddings.
    Deleted documents are removed.
    """

    VECTOR_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Load current documents
    documents = load_documents()

    if not documents:
        raise ValueError("No valid documents found in knowledge base.")

    current_hashes = calculate_document_hashes(documents)

    # 2. Load previous vector-store data
    saved_data = load_saved_data()

    # 3. Determine which documents need processing
    if saved_data is None:
        logger.info("No valid saved index found. Full indexing required.")

        old_hashes = {}
        old_metadata = []
        old_embeddings = np.empty(
            (0, EMBEDDING_DIMENSIONS),
            dtype=np.float32,
        )

    else:
        _, old_metadata, saved_hashes, old_embeddings = saved_data

        old_hashes = saved_hashes

    # Check indexing configuration
    config_changed = (
        saved_hashes.get("_embedding_model") != EMBEDDING_MODEL
        or saved_hashes.get("_chunking_version") != CHUNKING_VERSION
    ) if saved_data is not None else True

    if config_changed:
        logger.info(
            "Embedding model or chunking configuration changed. "
            "Full reindexing required."
        )

        old_hashes = {}
        old_metadata = []
        old_embeddings = np.empty(
            (0, EMBEDDING_DIMENSIONS),
            dtype=np.float32,
        )

    # Exclude configuration keys from document comparisons
    previous_document_hashes = {
        key: value
        for key, value in old_hashes.items()
        if not key.startswith("_")
    }

    added_documents = [
        document
        for document in documents
        if document.source not in previous_document_hashes
    ]

    modified_documents = [
        document
        for document in documents
        if (
            document.source in previous_document_hashes
            and previous_document_hashes[document.source]
            != current_hashes[document.source]
        )
    ]

    deleted_documents = (
        set(previous_document_hashes) - set(current_hashes)
    )

    unchanged_documents = [
        document
        for document in documents
        if (
            document.source in previous_document_hashes
            and previous_document_hashes[document.source]
            == current_hashes[document.source]
        )
    ]

    logger.info(
        "Document changes | Added: %d | Modified: %d | "
        "Deleted: %d | Unchanged: %d",
        len(added_documents),
        len(modified_documents),
        len(deleted_documents),
        len(unchanged_documents),
    )

    # 4. If nothing changed, use the saved index
    if (
        saved_data is not None
        and not added_documents
        and not modified_documents
        and not deleted_documents
        and not config_changed
    ):
        index = saved_data[0]

        logger.info(
            "No knowledge-base changes detected. "
            "Using existing FAISS index | Chunks: %d",
            index.ntotal,
        )

        return index

    # 5. Keep embeddings belonging to unchanged documents
    unchanged_sources = {
        document.source
        for document in unchanged_documents
    }

    kept_metadata = []
    kept_embeddings = []

    for position, item in enumerate(old_metadata):
        if item["source"] in unchanged_sources:
            kept_metadata.append(item)
            kept_embeddings.append(old_embeddings[position])

    if kept_embeddings:
        kept_embeddings = np.asarray(
            kept_embeddings,
            dtype=np.float32,
        )
    else:
        kept_embeddings = np.empty(
            (0, EMBEDDING_DIMENSIONS),
            dtype=np.float32,
        )

    # 6. Generate embeddings only for added/modified documents
    changed_documents = added_documents + modified_documents

    if changed_documents:
        new_chunks = chunk_documents(changed_documents)

        if new_chunks:
            new_embeddings = embed_chunks(new_chunks)

            new_embeddings = np.asarray(
                new_embeddings,
                dtype=np.float32,
            )

            new_metadata = create_metadata(new_chunks)

            logger.info(
                "New embeddings generated | Documents: %d | Chunks: %d",
                len(changed_documents),
                len(new_chunks),
            )

        else:
            new_embeddings = np.empty(
                (0, EMBEDDING_DIMENSIONS),
                dtype=np.float32,
            )

            new_metadata = []

    else:
        new_embeddings = np.empty(
            (0, EMBEDDING_DIMENSIONS),
            dtype=np.float32,
        )

        new_metadata = []

    # 7. Combine unchanged and new vectors
    all_metadata = kept_metadata + new_metadata

    all_embeddings = np.vstack(
        [kept_embeddings, new_embeddings]
    ).astype(np.float32)

    if len(all_metadata) == 0:
        raise ValueError("No chunks available for indexing.")

    # 8. Rebuild FAISS using saved and new embeddings
    vectors = all_embeddings.copy()

    faiss.normalize_L2(vectors)

    index = faiss.IndexFlatIP(EMBEDDING_DIMENSIONS)
    index.add(vectors)

    # 9. Save updated index and metadata
    updated_hashes = {
        **current_hashes,
        "_embedding_model": EMBEDDING_MODEL,
        "_chunking_version": CHUNKING_VERSION,
    }

    save_vector_store(
        index,
        all_metadata,
        updated_hashes,
        all_embeddings,
    )

    logger.info(
        "Vector store updated | Documents: %d | Chunks: %d | "
        "New embeddings: %d",
        len(documents),
        index.ntotal,
        len(new_embeddings),
    )

    return index


if __name__ == "__main__":
    from src.core.log_config import configure_logging

    configure_logging()

    build_vector_store()
