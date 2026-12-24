
"""Customer question -> safety -> understand -> order lookup or RAG."""

import time

from src.core.log_config import get_logger
from src.rag.answer_generation import generate_answer
from src.rag.retrieval import (
    format_citations,
    search_chunks,
    validate_answer_citations,
)
from src.rag.understand import understand_message
from src.safety.escalation_service import create_escalation
from src.safety.safety_gate import check_safety
from src.services.order_services import get_order, list_orders

logger = get_logger("rag.pipeline")


FALLBACK_ANSWER = (
    "I couldn't verify an answer to your question. "
    "I'll need to refer this to our support team."
)

SAFETY_RESPONSE = (
    "For your safety, please stop using the appliance immediately. "
    "If it is safe to do so, switch off the power and unplug it. "
    "Do not touch exposed wires or attempt repairs. "
    "Please contact our support team for urgent assistance."
)


def build_result(answer: str, verified: bool = True) -> dict:
    """Build a consistent response for non-RAG answers."""
    return {
        "answer": answer,
        "verified": verified,
        "retrieved": [],
        "supporting": [],
        "safety_escalation": False,
        "safety_category": None,
        "escalation_id": None,
    }


def format_order(order: dict) -> str:
    """Format only the order fields needed for a customer response."""
    details = [
        f"Order ID: {order.get('order_id')}",
        f"Status: {order.get('status', 'Unknown')}",
    ]

    if order.get("delivered_on"):
        details.append(f"Delivered on: {order['delivered_on']}")

    if order.get("expected_on"):
        details.append(f"Expected delivery: {order['expected_on']}")

    return "\n".join(details)


def answer_question(
    query: str,
    top_k: int = 3,
    customer_id: str | None = None,
    order_id: str | None = None,
) -> dict:
    """
    Safety check -> intent detection -> order lookup or RAG.

    Safety is checked before intent detection and normal processing.
    Order access is restricted to the authenticated customer.
    """

    start = time.perf_counter()

    # STEP 1: Safety check must always run first.
    safety_result = check_safety(query)

    if safety_result.is_dangerous:
        escalation = create_escalation(
            customer_id=customer_id,
            category=safety_result.category,
            customer_message=query,
            order_id=order_id,
        )

        logger.warning(
            "Safety escalation created | ID: %s | Category: %s",
            escalation["escalation_id"],
            safety_result.category,
        )

        return {
            "answer": SAFETY_RESPONSE,
            "verified": False,
            "retrieved": [],
            "supporting": [],
            "safety_escalation": True,
            "safety_category": safety_result.category,
            "escalation_id": escalation["escalation_id"],
        }

    # STEP 2: Identify the customer's intent.
    understanding = understand_message(query)

    intent = understanding["intent"]
    extracted_order_id = understanding.get("order_id")
    requested_order_id = extracted_order_id or order_id

    logger.info(
        "Message understood | Intent: %s | Order: %s",
        intent,
        requested_order_id,
    )

    # STEP 3: Handle requests to list customer orders.
    if intent == "list_orders":
        if not customer_id:
            return build_result(
                "I couldn't identify your customer account. "
                "Please log in again."
            )

        orders = list_orders(customer_id)

        if not orders:
            return build_result(
                "I couldn't find any orders linked to your account."
            )

        order_summaries = [
            (
                f"Order ID: {order.get('order_id')} | "
                f"Status: {order.get('status', 'Unknown')}"
            )
            for order in orders
        ]

        answer = (
            "Here are the orders linked to your account:\n"
            + "\n".join(order_summaries)
            + "\n\nPlease provide an order ID if you want details "
            "about a particular order."
        )

        return build_result(answer)

    # STEP 4: Handle individual order status requests.
    if intent == "order_status":
        if not customer_id:
            return build_result(
                "I couldn't identify your customer account. "
                "Please log in again."
            )

        if not requested_order_id:
            orders = list_orders(customer_id)

            if not orders:
                return build_result(
                    "I couldn't find any orders linked to your account."
                )

            order_ids = [
                order.get("order_id")
                for order in orders
                if order.get("order_id")
            ]

            return build_result(
                "Which order would you like me to check? "
                "Your order IDs are: "
                + ", ".join(order_ids)
            )

        order = get_order(
            order_id=requested_order_id,
            customer_id=customer_id,
        )

        if order is None:
            return build_result(
                "I couldn't find that order in your account. "
                "Please check the order ID and try again."
            )

        return build_result(format_order(order))

    # STEP 5: Policy and general questions continue through RAG.
    retrieved = search_chunks(query, top_k=top_k)

    citations = format_citations(retrieved)

    answer = generate_answer(
        query=query,
        supporting_results=retrieved,
        citations=citations,
    )

    # STEP 6: Validate answer citations.
    verified = validate_answer_citations(answer, citations)

    if verified:
        used_citations = {
            citation["citation"]
            for citation in citations
            if citation["citation"] in answer
        }

        supporting = [
            result
            for result in retrieved
            if f"[{result['source']} — {result['heading']}]"
            in used_citations
        ]

    else:
        logger.warning(
            "Answer failed citation check: %r",
            answer,
        )

        answer = FALLBACK_ANSWER
        supporting = []

    elapsed = time.perf_counter() - start

    logger.info(
        "Request completed | Intent: %s | Verified: %s | "
        "Retrieved: %d | Time: %.3fs",
        intent,
        verified,
        len(retrieved),
        elapsed,
    )

    return {
        "answer": answer,
        "verified": verified,
        "retrieved": retrieved,
        "supporting": supporting,
        "safety_escalation": False,
        "safety_category": None,
        "escalation_id": None,
    }


def warm_up():
    """Pay the one-time retrieval setup cost before the first customer."""
    search_chunks("warmup", top_k=1)
