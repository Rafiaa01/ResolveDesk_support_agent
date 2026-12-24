import time
from dataclasses import dataclass
from pathlib import Path

from src.core.log_config import configure_logging, get_logger

logger = get_logger("rag.loader")

@dataclass
class Document:
    source: str
    content: str


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_KB_DIR = PROJECT_ROOT / "kb"

def load_documents(kb_dir: Path = DEFAULT_KB_DIR) -> list[Document]:
    """
    Load all Markdown documents from the knowledge-base directory.
    """
    start_time = time.perf_counter()

    if not kb_dir.exists():
        raise FileNotFoundError(f"Knowledge-base directory not found: {kb_dir}")

    documents = []
    markdown_files = sorted(kb_dir.glob("*.md"))

    if not markdown_files:
        raise ValueError(f"No Markdown files found in: {kb_dir}")

    for file_path in markdown_files:
        content = file_path.read_text(encoding="utf-8").strip()

        if not content:
            print(f"Warning: Skipping empty file: {file_path.name}")
            continue

        documents.append(Document(source=file_path.name, content=content))
    elapsed_time = time.perf_counter() - start_time

    logger.info(
        "Document loading completed | Documents: %d | Time: %.2f milliseconds",
        len(documents),
        elapsed_time * 1000,
    )
    return documents
    


if __name__ == "__main__":
    configure_logging()

    docs = load_documents()

    print(f"Loaded {len(docs)} documents:\n")

    for doc in docs:
        print(f"- {doc.source}")