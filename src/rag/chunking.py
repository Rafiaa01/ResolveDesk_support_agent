
import re
from dataclasses import dataclass
from datetime import date, datetime

from src.core.log_config import get_logger
from src.rag.loader import Document

logger = get_logger("rag.retrieval")

@dataclass
class Chunk:
    source: str
    heading: str
    content: str
    status: str | None = None
    effective_from: date | None = None


def extract_metadata(
    content: str,
) -> tuple[str | None, date | None]:
    """
    Extract document status and effective start date.
    """

    status_match = re.search(
        r"^Status:\s*(current|archived)\b",
        content,
        re.IGNORECASE | re.MULTILINE,
    )

    date_match = re.search(
        r"\bEffective from\s+(\d{1,2}\s+\w+\s+\d{4})",
        content,
        re.IGNORECASE,
    )

    status = (
        status_match.group(1).lower()
        if status_match
        else None
    )

    effective_from = None

    if date_match:
        effective_from = datetime.strptime(
            date_match.group(1),
            "%d %B %Y",
        ).date()

    return status, effective_from


def split_into_chunks(document: Document) -> list[Chunk]:
    """
    Split a Markdown document by its level-two headings.
    Each section becomes one chunk.
    """

    status, effective_from = extract_metadata(document.content)

    sections = re.split(
        r"(?m)^##\s+(.+?)\s*$",
        document.content,
    )

    chunks = []

    # First section contains the document title and metadata.
    title_content = sections[0].strip()

    if title_content:
        chunks.append(
            Chunk(
                source=document.source,
                heading="Document information",
                content=title_content,
                status=status,
                effective_from=effective_from,
            )
        )

    # Remaining sections alternate between heading and content.
    for index in range(1, len(sections), 2):
        heading = sections[index].strip()
        content = sections[index + 1].strip()

        if not content:
            continue

        chunks.append(
            Chunk(
                source=document.source,
                heading=heading,
                content=content,
                status=status,
                effective_from=effective_from,
            )
        )

    return chunks


def chunk_documents(documents: list[Document]) -> list[Chunk]:
    """
    Chunk all loaded documents.
    """

    all_chunks = []

    for document in documents:
        document_chunks = split_into_chunks(document)
        all_chunks.extend(document_chunks)

    return all_chunks


if __name__ == "__main__":
    from src.rag.loader import load_documents

    documents = load_documents()
    chunks = chunk_documents(documents)

    print(f"Total chunks created: {len(chunks)}\n")

    for index, chunk in enumerate(chunks, start=1):
        print(f"Chunk {index}")
        print(f"Source: {chunk.source}")
        print(f"Heading: {chunk.heading}")
        print(f"Status: {chunk.status}")
        print(f"Effective from: {chunk.effective_from}")
        print(f"Content: {chunk.content}")
        print("-" * 60)
