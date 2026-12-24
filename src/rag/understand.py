
import re


ORDER_ID_PATTERN = re.compile(r"\bO-\d+\b", re.IGNORECASE)

LIST_ORDER_PHRASES = (
    "my orders",
    "all orders",
    "list orders",
    "show orders",
    "order history",
    "orders do i have",
    "mere orders",
    "mere order",
    "orders dikhao",
    "orders batao",
)

ORDER_STATUS_PHRASES = (
    "order status",
    "track my order",
    "track order",
    "tracking",
    "where is my order",
    "where's my order",
    "delivery status",
    "when will my order arrive",
    "when will it arrive",
    "has my order arrived",
    "mera order",
    "order kahan",
    "order kab",
)

POLICY_PHRASES = (
    "return",
    "refund",
    "exchange",
    "warranty",
    "final sale",
    "delivery fee",
    "return policy",
    "refund policy",
)


def understand_message(message: str) -> dict:
    """
    Identify the customer's intent and extract an order ID.

    This is deterministic rule-based classification.
    It does not call an LLM.
    """
    text = re.sub(r"\s+", " ", message.lower()).strip()

    order_match = ORDER_ID_PATTERN.search(text)
    order_id = order_match.group(0).upper() if order_match else None

    # Explicit request to view all customer orders.
    if any(phrase in text for phrase in LIST_ORDER_PHRASES):
        return {
            "intent": "list_orders",
            "order_id": order_id,
        }

    # Policy questions should continue through the RAG pipeline.
    if any(phrase in text for phrase in POLICY_PHRASES):
        return {
            "intent": "policy_question",
            "order_id": order_id,
        }

    # Order-specific questions.
    if (
        order_id
        or any(phrase in text for phrase in ORDER_STATUS_PHRASES)
    ):
        return {
            "intent": "order_status",
            "order_id": order_id,
        }

    return {
        "intent": "other",
        "order_id": None,
    }
