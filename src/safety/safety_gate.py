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


HOT_WATER_QUESTION_PATTERNS = [
    # English: Is water at 80C too hot for the blender?
    r"\bis\s+(?:the\s+)?water\b.{0,40}\btoo hot\b",
    # English: Can I put hot water in my blender?
    r"\bcan i\b.{0,60}\b(?:hot|boiling|very hot)\s+water\b",
    # Roman Urdu: Kya main bohat garam pani blender mein daal sakta hoon?
    r"\bkya\s+main\b.{0,60}\b(?:bohat|buhat|zyada)\s+garam\s+pani\b",
]


def check_safety(message: str) -> SafetyResult:
    """
    Detect genuine appliance safety incidents.

    Questions about using hot water are not automatically
    classified as appliance overheating.
    """

    if not isinstance(message, str) or not message.strip():
        return SafetyResult(is_dangerous=False)

    normalized = normalize_text(message)

    # Identify questions specifically about hot-water usage.
    hot_water_question = any(
        re.search(pattern, normalized) for pattern in HOT_WATER_QUESTION_PATTERNS
    )

    for category, patterns in DANGER_PATTERNS.items():
        # Do not mistake hot-water usage questions for overheating.
        # Other danger categories are still checked normally.
        if category == "overheating" and hot_water_question:
            continue

        for pattern in patterns:
            match = re.search(pattern, normalized)

            if match:
                return SafetyResult(
                    is_dangerous=True,
                    matched_keyword=match.group(),
                    category=category,
                )

    return SafetyResult(is_dangerous=False)
