"""Customer question -> safety -> understand -> order lookup or RAG."""

import asyncio
import re
import time

from src.core.log_config import get_logger
from src.mcp_server.client import call_write_tool
from src.policy.engine import (
    REFUND_APPROVAL_LIMIT_PKR,
    ClaimType,
    Remedy,
    days_since_delivery,
    evaluate_claim,
)
from src.rag.answer_generation import generate_answer
from src.rag.llm import LLMUnavailableError
from src.rag.retrieval import (
    format_citations,
    search_chunks,
    validate_answer_citations,
)
from src.rag.understand import understand_message
from src.rag.vision import PhotoResult, analyse_photo
from src.safety.escalation_service import create_escalation
from src.safety.safety_gate import check_safety
from src.services.order_services import get_order, list_orders
from src.services.session_service import (
    clear_pending_action_id,
    get_session_by_id,
    set_pending_action_id,
)
from src.store.json_store import read_json, update_json
from src.store.photo_store import has_verified_photo, record_verified_photo

logger = get_logger("rag.pipeline")


FALLBACK_ANSWER = "I don't have that information. I'll need to refer this to our support team."

SAFETY_RESPONSE = (
    "For your safety, please stop using the appliance immediately. "
    "If it is safe to do so, switch off the power and unplug it. "
    "Do not touch exposed wires or attempt repairs. "
    "Please contact our support team for urgent assistance. [safety_policy.md]"
)


# Order SKU -> the product name the vision model reports.
PHOTO_PRODUCTS = {
    "KET-200": "K200",
    "BLD-500": "B500",
    "COF-700": "C700",
    "TST-100": "T100",
}


def build_result(answer: str, decision: str = "answer", verified: bool = True) -> dict:
    """Build a consistent response for non-RAG answers."""
    return {
        "decision": decision,
        "answer": answer,
        "verified": verified,
        "retrieved": [],
        "supporting": [],
        "safety_escalation": False,
        "safety_category": None,
        "escalation_id": None,
    }


# The action can never run after these, so the chat must stop waiting on it.
DEAD_ACTION_STATUSES = {
    "NOT_FOUND",
    "INVALID_STATUS",
    "INVALID_ACTION_ID",
    "ACTION_REJECTED",
}


def normalize_reply(message: str) -> str:
    """Lower-case a yes or no reply and drop a closing full stop or "!"."""
    return " ".join(message.lower().split()).rstrip(".!۔ ")


def is_affirmative_confirmation(message: str) -> bool:
    """Recognize explicit customer confirmation."""

    normalized = normalize_reply(message)

    affirmative_phrases = {
        "yes",
        "yes please",
        "yes proceed",
        "yes, proceed",
        "confirm",
        "confirm it",
        "i confirm",
        "proceed",
        "go ahead",
        "haan",
        "haan ji",
        "ji haan",
        "han",
        "jee",
        "ji",
    }

    return normalized in affirmative_phrases


def is_negative_confirmation(message: str) -> bool:
    """Recognize an explicit refusal to proceed."""

    normalized = normalize_reply(message)

    negative_phrases = {
        "no",
        "no thanks",
        "no thank you",
        "cancel",
        "don't proceed",
        "do not proceed",
        "not now",
        "nah",
        "nahi",
        "nahin",
    }

    return normalized in negative_phrases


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


CLAIM_LABELS = {
    "change_of_mind": "Change of mind",
    "defect": "Defective product",
    "transit_damage": "Damaged in delivery",
    "warranty": "Warranty",
}

# Policy files behind each kind of decision.
CLAIM_SOURCES = {
    "change_of_mind": "[returns_policy_2026.md]",
    "defect": "[returns_policy_2026.md]",
    "warranty": "[warranty_policy.md]",
    "transit_damage": "[transit_damage_policy.md]",
}

REFUND_TIME = "Refunds take 5 to 7 business days. [refund_policy.md]"

CLAIM_FIELDS = (
    "order_id",
    "claim_type",
    "quantity",
    "remedy",
    "item_condition",
    "fault_cause",
)

# "old" alone is not enough: "my old kettle" must not bring back the archive.
ARCHIVE_WORDS = re.compile(
    r"\b2024\b|\b(old|previous|archived|purani|purana)\b.{0,30}\b(policy|policies|rules?)\b",
    re.IGNORECASE,
)

SAFETY_HOLD_ANSWER = (
    "A human agent will follow up on your safety report. I can't help with "
    "troubleshooting, refunds or repairs in this conversation. [safety_policy.md]"
)


def save_claim(session_id: str | None, claim: dict | None) -> None:
    """Keep the half-finished claim between turns."""
    if session_id and get_session_by_id(session_id):
        update_json("conversations.json", "session_id", session_id, {"claim": claim})


def find_product(sku: str) -> dict | None:
    return next(
        (p for p in read_json("products.json", default=[]) if p.get("sku") == sku),
        None,
    )


def order_choices(customer_id: str) -> list[dict]:
    """Only safe order fields go to the model. Order notes never do."""
    return [
        {
            "order_id": o.get("order_id"),
            "product": (find_product(o.get("sku")) or {}).get("name"),
            "quantity": o.get("quantity"),
            "status": o.get("status"),
            "delivered_on": o.get("delivered_on"),
        }
        for o in list_orders(customer_id)
    ]


def refunded_so_far(order_id: str) -> int:
    data = read_json("refunds.json", default={"refunds": []})
    return sum(
        r.get("amount_pkr", 0)
        for r in data.get("refunds", [])
        if r.get("order_id") == order_id
        and r.get("status") in {"pending_approval", "processing", "paid"}
    )


def handle_claim(
    claim: dict,
    customer_id: str,
    access_token: str | None,
    session_id: str | None,
) -> dict:
    """Ask for what is missing, check the policy, then propose one action."""

    def ask(question: str) -> dict:
        save_claim(session_id, claim)
        return build_result(question, "clarify")

    def finish(answer: str, decision: str) -> dict:
        save_claim(session_id, None)
        return build_result(answer, decision)

    if not claim.get("order_id"):
        ids = ", ".join(o["order_id"] for o in list_orders(customer_id))
        return ask(f"Which order is this about? Please provide the order ID: {ids}")

    order_id = claim["order_id"]
    order = get_order(order_id=order_id, customer_id=customer_id)

    if order is None:
        logger.warning(
            "Order ownership check failed | Customer: %s | Order: %s",
            customer_id,
            order_id,
        )
        return finish(
            "I couldn't find that order in your account. Please check the order ID and try again.",
            "refuse",
        )

    if not order.get("delivered_on"):
        return finish(
            f"Order {order_id} has not been delivered yet. You can start a "
            "return after delivery. [returns_policy_2026.md]",
            "not_eligible",
        )

    claim_type = claim.get("claim_type")

    if not claim_type:
        return ask(
            "What is the reason: you changed your mind, the item is faulty, or it arrived damaged?"
        )

    source = CLAIM_SOURCES[claim_type]

    if claim.get("fault_cause"):
        cause = claim["fault_cause"].replace("_", " ")
        return finish(
            f"Damage caused by {cause} is not covered. [warranty_policy.md]",
            "not_eligible",
        )

    if claim_type == "transit_damage":
        if days_since_delivery(order["delivered_on"]) > 7:
            create_escalation(
                customer_id=customer_id,
                category="late_transit_damage",
                customer_message="Transit damage reported after day 7.",
                order_id=order_id,
            )
            return finish(
                "Transit damage must be reported within 7 days of delivery, so "
                f"I have passed this to a human agent, who will decide. {source}",
                "escalate",
            )
        if not has_verified_photo(customer_id, order_id):
            photo = claim.get("photo")

            if photo is None:
                return ask(
                    "To open a transit damage claim we need a photo showing the "
                    f"product and the damage. Please upload one. {source}"
                )

            if not photo["clear"] or photo["product"] != PHOTO_PRODUCTS.get(order.get("sku")):
                claim.pop("photo")
                return ask(
                    "I couldn't see the damaged product from this order in that "
                    f"photo. Please upload another one. {source}"
                )

            record_verified_photo(customer_id, order_id)

    ordered = order.get("quantity", 1)

    if claim.get("quantity") is None:
        if ordered > 1:
            return ask(f"Your order has {ordered} units. How many is this about?")
        claim["quantity"] = 1

    if claim["quantity"] > ordered:
        claim["quantity"] = None
        return ask(
            f"Your order contains {ordered} unit(s). Please provide a quantity within that limit."
        )

    product = find_product(order.get("sku"))

    if product is None:
        return finish("I need our support team to check this product.", "not_known")

    cause = "manufacturing" if claim_type in ("defect", "warranty") else None
    policy = evaluate_claim(
        order=order,
        product=product,
        claim_type=ClaimType(claim_type),
        item_condition=claim.get("item_condition"),
        customer_choice=claim.get("remedy"),
        defect_cause=cause,
        photo_verified=has_verified_photo(customer_id, order_id),
    )

    if policy.requires_customer_choice:
        if claim_type == "change_of_mind":
            return ask("Is the item unopened? Please reply yes or no.")
        return ask(
            "For a defective product, you can choose either a refund "
            "or a repair. Which would you prefer?"
        )

    if not policy.eligible:
        return finish(f"{policy.reason} {source}", "not_eligible")

    if policy.remedy not in (Remedy.REFUND, Remedy.REPAIR):
        return finish(f"{policy.reason} Our support team will review it.", "not_known")

    if not access_token or not session_id:
        return build_result("Please log in again to submit your request.", "clarify")

    action = policy.remedy.value
    arguments = {
        "order_id": order_id,
        "claim_type": claim_type,
        "customer_choice": claim.get("remedy"),
    }

    if policy.remedy == Remedy.REFUND:
        arguments["quantity"] = claim["quantity"]
        arguments["item_condition"] = claim.get("item_condition")
    else:
        arguments["defect_cause"] = cause

    try:
        created = asyncio.run(
            call_write_tool(
                tool_name=f"create_{action}_action",
                arguments=arguments,
                access_token=access_token,
            )
        )
    except Exception:
        logger.exception("Failed to create pending %s action", action)
        return build_result(
            "I couldn't prepare your request right now. Please try again later.",
            "not_known",
        )

    action_id = (created.get("action") or {}).get("action_id")

    if created.get("status") != "CREATED" or not action_id:
        logger.warning("Action creation failed: %s", created)
        return finish(
            "I couldn't create your request. Please contact our support team.",
            "not_known",
        )

    set_pending_action_id(session_id, action_id)
    save_claim(session_id, None)

    lines = [
        f"I've prepared your {action} request:",
        f"Order: {order_id}",
        f"Reason: {CLAIM_LABELS[claim_type]}",
    ]

    if policy.remedy == Remedy.REFUND:
        amount = product["price_pkr"] * claim["quantity"]
        lines.append(f"Quantity: {claim['quantity']}")
        lines.append(f"Refund amount: PKR {amount:,} (delivery fee not included)")
        if refunded_so_far(order_id) + amount > REFUND_APPROVAL_LIMIT_PKR:
            lines.append("This amount needs manager approval. [refund_policy.md]")
    else:
        if claim.get("remedy") == "refund":
            lines.append(
                "A refund isn't available after 30 days, but the warranty covers a free repair."
            )
        lines.append("Cost: free repair under warranty")

    lines.append(f"{source}\n\nWould you like me to proceed? Please reply yes or no.")
    return build_result("\n".join(lines), "confirm")


def escalate_safety(
    category: str,
    message: str,
    customer_id: str | None,
    order_id: str | None,
    access_token: str | None,
    session_id: str | None,
) -> dict:
    """Hand a safety report to a human and stop refunds and repairs."""
    escalation = create_escalation(
        customer_id=customer_id,
        category=category,
        customer_message=message,
        order_id=order_id,
    )

    logger.warning(
        "Safety escalation created | ID: %s | Category: %s",
        escalation["escalation_id"],
        category,
    )

    # A safety report cancels any pending confirmation.
    session = get_session_by_id(session_id) if session_id else None

    if (
        session
        and session.get("customer_id") == customer_id
        and session.get("pending_action_id")
        and access_token
    ):
        try:
            cancellation = asyncio.run(
                call_write_tool(
                    tool_name="cancel_action",
                    arguments={"action_id": session["pending_action_id"]},
                    access_token=access_token,
                )
            )
            if cancellation.get("status") == "UPDATED":
                clear_pending_action_id(session_id)
            else:
                logger.warning(
                    "Pending action not cancelled | Result: %s",
                    cancellation,
                )
        except Exception:
            logger.exception("Could not cancel pending action")

    # No refund or repair in this conversation from now on.
    if session_id and get_session_by_id(session_id):
        update_json(
            "conversations.json",
            "session_id",
            session_id,
            {"claim": None, "safety_hold": True},
        )

    return {
        "decision": "escalate",
        "answer": SAFETY_RESPONSE,
        "verified": False,
        "retrieved": [],
        "supporting": [],
        "safety_escalation": True,
        "safety_category": category,
        "escalation_id": escalation["escalation_id"],
    }


def answer_question(
    query: str,
    top_k: int = 5,
    customer_id: str | None = None,
    order_id: str | None = None,
    access_token: str | None = None,
    session_id: str | None = None,
    photo: bytes | None = None,
) -> dict:
    """
    Safety check -> conversation history -> intent detection
    -> refund creation/confirmation, order lookup or RAG.

    Safety is checked before intent detection and normal processing.
    Order access is restricted to the authenticated customer.
    """

    start = time.perf_counter()

    # STEP 1: Safety check must always run first.
    safety_result = check_safety(query)

    if safety_result.is_dangerous:
        return escalate_safety(
            safety_result.category,
            query,
            customer_id,
            order_id,
            access_token,
            session_id,
        )

    # STEP 2: Retrieve previous conversation messages.
    session = get_session_by_id(session_id) if session_id else None

    # Ensure the session belongs to the authenticated customer.
    if session and session.get("customer_id") != customer_id:
        logger.warning(
            "Session ownership mismatch | Session: %s",
            session_id,
        )
        session = None

    if session and session.get("safety_hold"):
        return build_result(SAFETY_HOLD_ANSWER, "escalate")

    # Look at the photo only after the caption passed the safety check.
    photo_result: PhotoResult | None = None

    if photo is not None:
        try:
            photo_result = analyse_photo(photo)
        except (LLMUnavailableError, ValueError):
            logger.exception("Could not analyse the photo")
            return build_result(
                "I couldn't read that photo. Please try again in a moment.",
                "clarify",
            )

        if photo_result.has_hazard:
            return escalate_safety(
                "photo_hazard",
                f"{query} | {photo_result.summary}",
                customer_id,
                order_id,
                access_token,
                session_id,
            )
        logger.info("Blur check | blurry: %s", photo_result.blurry)  # new

        if photo_result.blurry:
            return build_result(
                "Your photo is blurry. Please upload a sharper one in good light.",
                "clarify",
            )

    # The latest customer message is already saved by chat.py.
    conversation_messages = session.get("messages", [])[:-1] if session else []

    logger.debug(
        "Previous conversation messages loaded: %d",
        len(conversation_messages),
    )

    # STEP 4: Handle an existing pending action confirmation.
    pending_action_id = session.get("pending_action_id") if session else None

    if pending_action_id:
        if not customer_id or not access_token or not session_id:
            return build_result("Please log in again to confirm your pending request.")

        # Customer declines the pending action.
        if is_negative_confirmation(query):
            try:
                cancellation_result = asyncio.run(
                    call_write_tool(
                        tool_name="cancel_action",
                        arguments={
                            "action_id": pending_action_id,
                        },
                        access_token=access_token,
                    )
                )
            except Exception:
                logger.exception(
                    "Failed to cancel pending action | Action: %s",
                    pending_action_id,
                )
                return build_result(
                    "I couldn't cancel your pending request right now. Please try again later."
                )

            cancellation_status = cancellation_result.get("status")

            if cancellation_status != "UPDATED":
                if cancellation_status in DEAD_ACTION_STATUSES:
                    clear_pending_action_id(session_id)

                logger.warning(
                    "Pending action cancellation failed | Action: %s | Result: %s",
                    pending_action_id,
                    cancellation_result,
                )
                return build_result(
                    "I couldn't cancel your pending request. "
                    "It may have already been confirmed or processed. "
                    "Please contact our support team."
                )

            clear_pending_action_id(session_id)

            logger.info(
                "Pending action cancelled | Action: %s",
                pending_action_id,
            )

            return build_result(
                "Your pending request has been cancelled successfully. "
                "No refund or repair action was executed."
            )

        # Customer confirms the pending action.
        if is_affirmative_confirmation(query):
            try:
                confirmation_result = asyncio.run(
                    call_write_tool(
                        tool_name="confirm_action",
                        arguments={
                            "action_id": pending_action_id,
                        },
                        access_token=access_token,
                    )
                )
            except Exception:
                logger.exception(
                    "Failed to confirm pending action | Action: %s",
                    pending_action_id,
                )
                return build_result(
                    "I couldn't process your confirmation right now. Please try again later."
                )

            result_status = confirmation_result.get("status")

            failure_statuses = {
                "ERROR",
                "FORBIDDEN",
                "UNAUTHORIZED",
                "NOT_FOUND",
                "INVALID_STATUS",
                "INVALID_ACTION_ID",
                "ACTION_REJECTED",
            }

            if result_status in failure_statuses:
                if result_status in DEAD_ACTION_STATUSES:
                    clear_pending_action_id(session_id)

                logger.warning(
                    "Pending action confirmation failed | Action: %s | Result: %s",
                    pending_action_id,
                    confirmation_result,
                )
                return build_result(
                    "I couldn't confirm your request. Please contact our support team."
                )

            clear_pending_action_id(session_id)

            logger.info(
                "Pending action confirmation processed | Action: %s | Status: %s",
                pending_action_id,
                result_status,
            )

            details = confirmation_result.get("result") or {}

            if result_status == "EXECUTED" and details.get("ticket"):
                ticket = details["ticket"]
                source = (
                    "[warranty_policy.md]"
                    if "warranty" in ticket.get("reason", "")
                    else "[returns_policy_2026.md]"
                )
                kind = "free warranty repair" if "warranty" in source else "repair"
                return build_result(
                    f"Your repair ticket {ticket['ticket_id']} is open for a {kind}. {source}",
                    "repair_ticket",
                )

            if result_status == "EXECUTED":
                claim_type = (details.get("refund") or {}).get("claim_type")
                source = CLAIM_SOURCES.get(claim_type, "")
                if details.get("manager_approval_required"):
                    return build_result(
                        f"Your refund request for PKR {details['amount_pkr']:,} "
                        f"needs manager approval and is now waiting. {source} "
                        "[refund_policy.md]",
                        "refund_needs_approval",
                    )
                return build_result(
                    f"Your refund of PKR {details['amount_pkr']:,} has been "
                    f"submitted. {REFUND_TIME} {source}",
                    "refund",
                )

            logger.warning("Execution result: %s", confirmation_result)

            return build_result(
                details.get("reason")
                or confirmation_result.get("message")
                or "I couldn't complete your request. Please contact support."
            )

        return build_result(
            "Your request is awaiting confirmation. Please reply yes to proceed or no to decline.",
            "confirm",
        )

    # STEP 3: Understand the message with the model. It only reads.
    try:
        understanding = understand_message(
            query,
            history=conversation_messages,
            orders=order_choices(customer_id) if customer_id else [],
        )
    except Exception:
        logger.exception("Could not understand the message")
        return build_result("I can't help right now. Please try again in a moment.", "not_known")

    # A photo is always part of a claim about the customer's own item.
    intent = "claim" if photo_result else understanding["intent"]
    requested_order_id = understanding.get("order_id") or order_id

    logger.info(
        "Message understood | Intent: %s | Order: %s | Claim: %s",
        intent,
        requested_order_id,
        understanding.get("claim_type"),
    )

    if intent == "claim":
        if not customer_id:
            return build_result("Please log in to your customer account first.", "clarify")

        claim = dict((session or {}).get("claim") or {})

        # A different order starts a new claim.
        if requested_order_id and claim.get("order_id") not in (
            None,
            requested_order_id,
        ):
            claim = {}

        for field in CLAIM_FIELDS:
            if understanding.get(field) is not None:
                claim[field] = understanding[field]

        if requested_order_id:
            claim["order_id"] = requested_order_id

        # Kept with the claim, in case we still need the order ID.
        if photo_result:
            claim["photo"] = {
                "product": photo_result.report.product,
                "clear": not photo_result.needs_clarification,
            }

        return handle_claim(claim, customer_id, access_token, session_id)

    # STEP 6: Handle requests to list customer orders.
    if intent == "list_orders":
        if not customer_id:
            return build_result("I couldn't identify your customer account. Please log in again.")

        orders = list_orders(customer_id)

        if not orders:
            return build_result("I couldn't find any orders linked to your account.")

        order_summaries = [
            (f"Order ID: {order.get('order_id')} | Status: {order.get('status', 'Unknown')}")
            for order in orders
        ]

        answer = (
            "Here are the orders linked to your account:\n"
            + "\n".join(order_summaries)
            + "\n\nPlease provide an order ID if you want details "
            "about a particular order."
        )

        return build_result(answer)

    # STEP 7: Handle individual order status requests.
    if intent == "order_status":
        if not customer_id:
            return build_result("I couldn't identify your customer account. Please log in again.")

        if not requested_order_id:
            orders = list_orders(customer_id)

            if not orders:
                return build_result("I couldn't find any orders linked to your account.")

            order_ids = [order.get("order_id") for order in orders if order.get("order_id")]

            return build_result(
                "Which order would you like me to check? "
                "Your order IDs are: " + ", ".join(order_ids)
            )

        order = get_order(
            order_id=requested_order_id,
            customer_id=customer_id,
        )

        if order is None:
            return build_result(
                "I couldn't find that order in your account. "
                "Please check the order ID and try again.",
                "refuse",
            )

        return build_result(format_order(order))

    # STEP 8: Policy and general questions continue through RAG.
    retrieved = search_chunks(
        understanding["english_query"],
        top_k=top_k,
        include_archived=bool(ARCHIVE_WORDS.search(understanding["english_query"])),
    )

    citations = format_citations(retrieved)

    try:
        answer = generate_answer(
            query=query,
            supporting_results=retrieved,
            citations=citations,
        )
    except LLMUnavailableError:
        return build_result("I can't help right now. Please try again in a moment.", "not_known")

    # STEP 9: Validate answer citations.
    verified = validate_answer_citations(answer, citations)

    if verified:
        used_citations = {
            citation["citation"] for citation in citations if citation["citation"] in answer
        }

        supporting = [
            result
            for result in retrieved
            if f"[{result['source']} — {result['heading']}]" in used_citations
        ]

        if any(r["source"].startswith("archive_") for r in supporting):
            answer = f"This is from the archived 2024 policy, which no longer applies. {answer}"

    else:
        logger.warning(
            "Answer failed citation check: %r",
            answer,
        )

        answer = FALLBACK_ANSWER
        supporting = []

    elapsed = time.perf_counter() - start

    logger.info(
        "Request completed | Intent: %s | Verified: %s | Retrieved: %d | Time: %.3fs",
        intent,
        verified,
        len(retrieved),
        elapsed,
    )

    return {
        "decision": "answer" if verified else "not_known",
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
