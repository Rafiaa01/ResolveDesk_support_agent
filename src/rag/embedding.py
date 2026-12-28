
import time

from dotenv import load_dotenv

from src.auth.openai_client import get_openai_client
from src.core.log_config import get_logger
from src.rag.chunking import chunk_documents
from src.rag.loader import load_documents

logger = get_logger("rag.embedding")
load_dotenv()

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536
BATCH_SIZE = 100


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Convert a list of texts into embedding vectors."""

    if not texts:
        return []

    embeddings = []
    client = get_openai_client()

    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]

        response = client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=batch,
        )

        batch_embeddings = sorted(
            response.data,
            key=lambda item: item.index,
        )

        embeddings.extend(
            item.embedding for item in batch_embeddings
        )

    return embeddings


def embed_chunks(chunks) -> list[list[float]]:
    """Generate one embedding vector for each chunk."""

    start_time = time.perf_counter()

    texts = [
        f"{chunk.heading}\n{chunk.content}"
        for chunk in chunks
    ]

    embeddings = embed_texts(texts)

    elapsed_time = time.perf_counter() - start_time

    logger.info(
        "Embedding generation completed | Chunks: %d | Time: %.4f seconds",
        len(texts),
        elapsed_time,
    )

    return embeddings
if __name__ == "__main__":
    
    from src.core.log_config import configure_logging

    configure_logging()

    documents = load_documents()
    chunks = chunk_documents(documents)
    embeddings = embed_chunks(chunks)

    print(f"Total documents: {len(documents)}")
    print(f"Total chunks: {len(chunks)}")
    print(f"Total embeddings: {len(embeddings)}")

    if embeddings:
        print(f"Embedding dimensions: {len(embeddings[0])}")