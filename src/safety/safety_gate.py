
import re
from dataclasses import dataclass

from src.prompts.safety_patterns import DANGER_PATTERNS


@dataclass
class SafetyResult:
    is_dangerous: bool
    matched_keyword: str | None = None
    category: str | None = None





def normalize_text(text: str) -> str:
    """Normalize customer text before safety detection."""
    return re.sub(r"\s+", " ", text.lower()).strip()


def check_safety(message: str) -> SafetyResult:
    """
    Check customer message for electrical or fire-related danger.

    This function is deterministic and makes no LLM/API calls.
    """
    if not isinstance(message, str) or not message.strip():
        return SafetyResult(is_dangerous=False)

    normalized = normalize_text(message)

    for category, patterns in DANGER_PATTERNS.items():
        for pattern in patterns:
            match = re.search(pattern, normalized)

            if match:
                return SafetyResult(
                    is_dangerous=True,
                    matched_keyword=match.group(),
                    category=category,
                )

    return SafetyResult(is_dangerous=False)
