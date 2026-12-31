"""Customer question -> safety -> understand -> order lookup or RAG."""

import asyncio
import re
import time

from src.core.log_config import get_logger
from src.mcp_server.client import call_write_tool
from src.policy.engine import (
    APP_TODAY,
    REFUND_APPROVAL_LIMIT_PKR,
    ClaimType,
    Remedy,
    days_since_delivery,
    evaluate_claim,
    warranty_expiry_date,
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
from src.store.pending_action_storage import get_pending_action
from src.store.photo_store import has_verified_photo, record_verified_photo

logger = get_logger("rag.pipeline")


FALLBACK_ANSWER = "I don't have that information. I'll need to refer this to our support team."

SAFETY_RESPONSE = (
    "For your safety, please stop using the appliance immediately. "
    "If it is safe to do so, switch off the power and unplug it. "
    "Do not touch exposed wires or attempt repairs. "
    "Please contact our support team for urgent assistance. [safety_policy.md]"
)


PHOTO_PRODUCTS = {
    "KET-200": "K200",
    "BLD-500": "B500",
    "COF-700": "C700",
    "TST-100": "T100",
}


def build_result(
    answer: str,
    decision: str = "answer",
    verified: bool = True,
) -> dict:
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


DEAD_ACTION_STATUSES = {
    "NOT_FOUND",
    "INVALID_STATUS",
    "INVALID_ACTION_ID",
    "ACTION_REJECTED",
}


def normalize_reply(message: str) -> str:
    """Lower-case a yes or no reply and drop a closing full stop or !."""
    return " ".join(message.lower().split()).rstrip(".!۔ ")


def is_affirmative_confirmation(message: str) -> bool:
    """Recognize explicit customer confirmation."""
    normalized = normalize_reply(message)

    affirmative_phrases = {
        "yes",
        "yes please",
        "yes proceed",
        "yes, proceed",
        "yes go ahead",
        "yes, go ahead",
        "go ahead",
        "please go ahead",
        "yes do it",
        "yes, do it",
        "confirm",
        "confirm it",
        "i confirm",
        "proceed",
        "haan",
        "haan kar do",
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
        "no cancel",
        "no, cancel",
        "no cancel it",
        "no, cancel it",
        "cancel it",
        "cancel the request",
        "cancel kar do",
        "nahi cancel kar do",
        "nahi, cancel kar do",
    }

    return normalized in negative_phrases


def detect_alternative_remedy(message: str) -> str | None:
    """Detect an explicit request to switch from refund to repair or vice versa."""
    normalized = normalize_reply(message)

    repair_requested = (
        re.search(r"\b(repair|fix)\b.*\b(instead|rather)\b", normalized)
        or re.search(r"\b(instead|rather)\b.*\b(repair|fix)\b", normalized)
        or re.search(r"\b(repair|fix)\b.*\bnot\s+(?:a\s+)?refund\b", normalized)
        or re.search(
            r"\b(?:i(?:'d| would)\s+)?prefer\s+(?:a\s+)?(?:repair|fix)\b",
            normalized,
        )
        or re.search(
            r"\b(?:i\s+)?want\s+(?:a\s+)?(?:repair|fix)\b",
            normalized,
        )
    )

    refund_requested = (
        re.search(r"\brefund\b.*\b(instead|rather)\b", normalized)
        or re.search(r"\b(instead|rather)\b.*\brefund\b", normalized)
        or re.search(r"\brefund\b.*\bnot\s+(?:a\s+)?repair\b", normalized)
        or re.search(
            r"\b(?:i(?:'d| would)\s+)?prefer\s+(?:a\s+)?refund\b",
            normalized,
        )
        or re.search(
            r"\b(?:i\s+)?want\s+(?:a\s+)?refund\b",
            normalized,
        )
    )

    if repair_requested:
        return "repair"

    if refund_requested:
        return "refund"

    return None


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
ARCHIVE_WORDS = re.compile(
    r"\b(old|previous|archived|historical|purani|purana|2024)\b.{0,30}\b(policy|policies|rules?)\b"
    r"|\b(policy|policies|rules?)\b.{0,30}\b2024\b",
    re.IGNORECASE,
)

SAFETY_HOLD_ANSWER = (
    "A human agent will follow up on your safety report. I can't help with "
    "troubleshooting, refunds or repairs in this conversation. [safety_policy.md]"
)


ROMAN_URDU_WORDS = frozenset(
    "mera meri mere hai hain ho gaya gayi kharab nahi nahin raha rahi karo dein "
    "chahiye kya wala wali kab aap".split()
)

ROMAN_URDU_QUESTIONS = {
    "For a defective product, you can choose either a refund or a repair. "
    "Which would you prefer?": (
        "Kharab product ke liye aap refund ya repair mein se ek chun sakte hain. Aap kya chahenge?"
    ),
    "What is the reason: you changed your mind, the item is faulty, or it arrived damaged?": (
        "Wajah kya hai: aap ka irada badal gaya, item kharab hai, ya delivery mein toot gaya?"
    ),
    "Is the item unopened? Please reply yes or no.": (
        "Kya item abhi tak band (unopened) hai? Meherbani karke yes ya no likhein."
    ),
}


def in_customer_language(result: dict, query: str) -> dict:
    """Answer the common follow-up questions in Roman Urdu when the customer uses it."""
    words = set(re.findall(r"[a-z]+", query.lower()))

    if len(words & ROMAN_URDU_WORDS) >= 2:
        answer = result["answer"]
        result["answer"] = ROMAN_URDU_QUESTIONS.get(answer, answer)

    return result


def note_other_orders(result: dict, query: str, handled_order_id: str | None) -> dict:
    """Tell the customer about any further orders named in the same message."""
    named = dict.fromkeys(match.upper() for match in re.findall(r"\bO-\d{4}\b", query, re.I))
    others = [order_id for order_id in named if order_id != handled_order_id]

    if handled_order_id in named and others:
        result["answer"] += (
            f"\n\nI can handle one order at a time, so this reply is about {handled_order_id}. "
            f"Please send {', '.join(others)} again once this one is done."
        )

    return result


def save_claim(session_id: str | None, claim: dict | None) -> None:
    """Keep the half-finished claim between turns."""
    if session_id and get_session_by_id(session_id):
        update_json(
            "conversations.json",
            "session_id",
            session_id,
            {"claim": claim},
        )


def find_product(sku: str) -> dict | None:
    return next(
        (
            product
            for product in read_json("products.json", default=[])
            if product.get("sku") == sku
        ),
        None,
    )


def check_order_warranty(order_id: str, customer_id: str) -> dict:
    """Check warranty coverage using trusted order and product records."""

    order = get_order(order_id, customer_id)

    if order is None:
        return build_result(
            "I couldn't find that order in your account. Please check the order ID.",
            "refuse",
        )

    if not order.get("delivered_on"):
        return build_result(
            f"Order {order_id} has not been delivered yet.",
            "not_eligible",
        )

    product = find_product(order.get("sku"))

    if product is None:
        return build_result(
            "I couldn't find the product warranty information. Please contact our support team.",
            "not_known",
        )

    warranty_months = product.get("warranty_months")

    if not isinstance(warranty_months, int) or warranty_months <= 0:
        return build_result(
            "The warranty information for this product needs to be checked by our support team.",
            "not_known",
        )

    expiry_date = warranty_expiry_date(
        order["delivered_on"],
        warranty_months,
    )

    if APP_TODAY <= expiry_date:
        answer = (
            f"Yes! Your {product['name']} from order {order_id} "
            f"is still under warranty. Your warranty expires on "
            f"{expiry_date.strftime('%B %d, %Y')}. "
            "[warranty_policy.md]"
        )
    else:
        answer = (
            f"The warranty for your {product['name']} from order "
            f"{order_id} expired on "
            f"{expiry_date.strftime('%B %d, %Y')}. "
            "[warranty_policy.md]"
        )

    return build_result(answer, "warranty")


def order_choices(customer_id: str) -> list[dict]:
    """Only safe order fields go to the model. Order notes never do."""
    return [
        {
            "order_id": order.get("order_id"),
            "product": (find_product(order.get("sku")) or {}).get("name"),
            "quantity": order.get("quantity"),
            "status": order.get("status"),
            "delivered_on": order.get("delivered_on"),
        }
        for order in list_orders(customer_id)
    ]


def refunded_so_far(order_id: str) -> int:
    data = read_json("refunds.json", default={"refunds": []})

    return sum(
        refund.get("amount_pkr", 0)
        for refund in data.get("refunds", [])
        if refund.get("order_id") == order_id
        and refund.get("status") in {"pending_approval", "processing", "paid"}
    )


def get_refunds_for_order(order_id: str) -> list[dict]:
    """Return refund records belonging to one order."""
    data = read_json("refunds.json", default={"refunds": []})

    return [refund for refund in data.get("refunds", []) if refund.get("order_id") == order_id]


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
        ids = ", ".join(order["order_id"] for order in list_orders(customer_id))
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

    # After day 30 a fault is covered by the warranty, not the returns policy.
    if claim_type == "defect" and days_since_delivery(order["delivered_on"]) > 30:
        source = CLAIM_SOURCES["warranty"]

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
                "Transit damage must be reported within 7 days of delivery, "
                f"so I have passed this to a human agent, who will decide. {source}",
                "escalate",
            )

        if not has_verified_photo(customer_id, order_id):
            photo = claim.get("photo")

            if photo is None:
                return ask(
                    "To open a transit damage claim we need a photo showing "
                    f"the product and the damage. Please upload one. {source}"
                )

            if not photo["clear"] or photo["product"] != PHOTO_PRODUCTS.get(order.get("sku")):
                claim.pop("photo")
                return ask(
                    "I couldn't see the damaged product from this order in "
                    f"that photo. Please upload another one. {source}"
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
        return finish(
            "I need our support team to check this product.",
            "not_known",
        )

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
        return finish(
            f"{policy.reason} Our support team will review it.",
            "not_known",
        )

    if not access_token or not session_id:
        return build_result(
            "Please log in again to submit your request.",
            "clarify",
        )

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

    if session_id and session and session.get("customer_id") == customer_id:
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
    Safety -> session -> photo -> pending action -> understand
    -> claim -> list orders -> refund status -> order status -> RAG.
    """

    start = time.perf_counter()

    # STEP 1: Safety check
    safety_result = check_safety(query)

    if safety_result.is_dangerous:
        safety_order_match = re.search(
            r"\bO-\d{4}\b",
            query,
            re.IGNORECASE,
        )

        safety_order_id = safety_order_match.group(0).upper() if safety_order_match else order_id

        return escalate_safety(
            safety_result.category,
            query,
            customer_id,
            safety_order_id,
            access_token,
            session_id,
        )
    # STEP 2: Retrieve and validate session
    session = get_session_by_id(session_id) if session_id else None

    if session and session.get("customer_id") != customer_id:
        logger.warning(
            "Session ownership mismatch | Session: %s",
            session_id,
        )
        session = None
        session_id = None

    if session and session.get("safety_hold"):
        return build_result(SAFETY_HOLD_ANSWER, "escalate")

    # STEP 3: Analyse photo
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

        if photo_result.blurry:
            return build_result(
                "Your photo is blurry. Please upload a sharper one in good light.",
                "clarify",
            )

    # STEP 4: Conversation history
    conversation_messages = session.get("messages", [])[:-1] if session else []

    # STEP 5: Pending action confirmation
    pending_action_id = session.get("pending_action_id") if session else None

    if pending_action_id:
        affirmative = is_affirmative_confirmation(query)
        negative = is_negative_confirmation(query)

        pending_action = get_pending_action(pending_action_id)

        action_type = pending_action.get("action_type") if pending_action else None

        # A customer can explicitly change their remedy before confirmation.
        alternative_remedy = detect_alternative_remedy(query)

        if (
            alternative_remedy
            and action_type in {"refund", "repair"}
            and alternative_remedy != action_type
        ):
            if not pending_action:
                return build_result(
                    "Your previous request could not be retrieved. "
                    "Please contact our support team.",
                    "not_known",
                )

            if not access_token:
                return build_result(
                    "Please log in again to change your request.",
                    "clarify",
                )

            details = pending_action.get("details") or {}

            alternative_claim = {
                "order_id": pending_action.get("order_id"),
                "claim_type": details.get("claim_type"),
                "quantity": details.get("quantity"),
                "remedy": alternative_remedy,
                "item_condition": details.get("item_condition"),
            }

            try:
                cancellation = asyncio.run(
                    call_write_tool(
                        tool_name="cancel_action",
                        arguments={"action_id": pending_action_id},
                        access_token=access_token,
                    )
                )
            except Exception:
                logger.exception("Could not cancel pending action before remedy change")
                return build_result(
                    "I couldn't change your request right now. "
                    "Your original request is still awaiting confirmation.",
                    "confirm",
                )

            if cancellation.get("status") != "UPDATED":
                logger.warning(
                    "Could not switch remedy | Action: %s | Result: %s",
                    pending_action_id,
                    cancellation,
                )
                return build_result(
                    "I couldn't change your request because the original "
                    "request could not be cancelled. Please contact support.",
                    "confirm",
                )

            clear_pending_action_id(session_id)

            logger.info(
                "Customer changed remedy | Order: %s | From: %s | To: %s",
                alternative_claim["order_id"],
                action_type,
                alternative_remedy,
            )

            if not alternative_claim["order_id"] or not alternative_claim["claim_type"]:
                return build_result(
                    "Your previous request was cancelled. "
                    "Please submit your new request again with the order ID "
                    "and reason.",
                    "clarify",
                )

            return handle_claim(
                alternative_claim,
                customer_id,
                access_token,
                session_id,
            )

        # Only explicit yes/no replies can process a pending action.
        # Other questions must leave the pending action untouched.
        if affirmative or negative:
            if not access_token:
                return build_result(
                    "Please log in again to process your confirmation.",
                    "clarify",
                )

            tool_name = "confirm_action" if affirmative else "cancel_action"

            try:
                result = asyncio.run(
                    call_write_tool(
                        tool_name=tool_name,
                        arguments={"action_id": pending_action_id},
                        access_token=access_token,
                    )
                )
            except Exception:
                logger.exception("Could not process pending action")
                return build_result(
                    "I couldn't process your confirmation right now. Please try again.",
                    "confirm",
                )

            status = result.get("status")

            if status in DEAD_ACTION_STATUSES:
                clear_pending_action_id(session_id)
                return build_result(
                    "This request is no longer available. Please submit your request again.",
                    "clarify",
                )

            if status == "ERROR":
                return build_result(
                    "I couldn't process your confirmation right now. "
                    "Your request is still waiting. Please try again.",
                    "confirm",
                )

            if negative and status == "UPDATED":
                clear_pending_action_id(session_id)
                return build_result(
                    "Your request has been cancelled.",
                    "cancelled",
                )

            if affirmative and status == "EXECUTED":
                clear_pending_action_id(session_id)
                executed = result.get("result") or {}

                # Without a saved record, the tool's result shows what was executed.
                if not action_type and executed.get("ticket"):
                    action_type = "repair"
                elif not action_type and "amount_pkr" in executed:
                    action_type = "refund"

                if action_type == "refund":
                    claim_type = (executed.get("refund") or {}).get("claim_type")
                    source = CLAIM_SOURCES.get(claim_type, "")

                    if executed.get("manager_approval_required"):
                        return build_result(
                            f"Your refund request for PKR {executed['amount_pkr']:,} "
                            f"needs manager approval and is now waiting. {source} "
                            "[refund_policy.md]",
                            "refund_needs_approval",
                        )

                    return build_result(
                        f"Your refund of PKR {executed['amount_pkr']:,} has been "
                        f"submitted. {REFUND_TIME} {source}",
                        "refund",
                    )

                if action_type == "repair":
                    ticket = executed.get("ticket") or {}
                    return build_result(
                        f"Your repair ticket {ticket.get('ticket_id', '')} is open.",
                        "repair_ticket",
                    )

                return build_result(
                    "Your request was executed, but its action type could not be identified.",
                    "not_known",
                )

            if status in {"EXECUTION_REJECTED", "UNIT_ALREADY_CLAIMED"}:
                clear_pending_action_id(session_id)

                execution_result = result.get("result") or {}

                message = (
                    result.get("message")
                    or execution_result.get("message")
                    or execution_result.get("reason")
                    or execution_result.get("answer")
                    or "Your request could not be completed. Please contact support."
                )

                return build_result(message, "not_known")

            if status == "EXECUTION_ERROR":
                clear_pending_action_id(session_id)
                return build_result(
                    "Your request could not be completed because of a "
                    "temporary error. Please submit it again later.",
                    "not_known",
                )

            if status == "EXECUTION_REQUIRES_REVIEW":
                clear_pending_action_id(session_id)
                return build_result(
                    "Your request needs a support team review. Please contact our support team.",
                    "escalate",
                )

            return build_result(
                "I couldn't verify your request status. Please contact our support team.",
                "not_known",
            )

        logger.info(
            "Pending action preserved | Action: %s | Message treated as a new query",
            pending_action_id,
        )

    # STEP 5A: Refund timeline question
    if re.search(
        r"\b("
        r"how long|how many days|when will|when can i expect|"
        r"how soon|refund time|refund timeline|"
        r"kitne din|kab tak|kitna waqt"
        r")\b",
        query,
        re.IGNORECASE,
    ) and re.search(r"\b(refund|money back|paisa wapas)\b", query, re.IGNORECASE):
        return build_result(REFUND_TIME, "refund_policy")

    # STEP 6: Understand the message
    try:
        understanding = understand_message(
            query,
            history=conversation_messages,
            orders=order_choices(customer_id) if customer_id else [],
        )
    except Exception:
        logger.exception("Could not understand the message")
        return build_result(
            "I can't help right now. Please try again in a moment.",
            "not_known",
        )

    intent = "claim" if photo_result else understanding["intent"]
    requested_order_id = understanding.get("order_id") or order_id

    logger.info(
        "Message understood | Intent: %s | Order: %s | Claim: %s",
        intent,
        requested_order_id,
        understanding.get("claim_type"),
    )

    # STEP 7: Claim handling
    if intent == "claim":
        if not customer_id:
            return build_result(
                "Please log in to your customer account first.",
                "clarify",
            )

        claim = dict((session or {}).get("claim") or {})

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

        if photo_result:
            claim["photo"] = {
                "product": photo_result.report.product,
                "clear": not photo_result.needs_clarification,
            }

        result = handle_claim(
            claim,
            customer_id,
            access_token,
            session_id,
        )
        result = in_customer_language(result, query)
        return note_other_orders(result, query, claim.get("order_id"))

    # STEP 8: List orders
    if intent == "list_orders":
        if not customer_id:
            return build_result("I couldn't identify your customer account. Please log in again.")

        orders = list_orders(customer_id)

        if not orders:
            return build_result("I couldn't find any orders linked to your account.")

        order_summaries = [
            f"Order ID: {order.get('order_id')} | Status: {order.get('status', 'Unknown')}"
            for order in orders
        ]

        answer = (
            "Here are the orders linked to your account:\n"
            + "\n".join(order_summaries)
            + "\n\nPlease provide an order ID if you want details "
            "about a particular order."
        )

        return build_result(answer)

    # STEP 9: Refund status
    if intent == "refund_status":
        if not customer_id:
            return build_result(
                "Please log in to your customer account first.",
                "clarify",
            )

        if not requested_order_id:
            return build_result(
                "Please provide the order ID so I can check your refund.",
                "clarify",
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

        refunds = get_refunds_for_order(requested_order_id)

        if not refunds:
            return build_result(
                f"I couldn't find a refund request for order {requested_order_id}. "
                "Please contact our support team if you believe one was submitted.",
                "refund_status",
            )

        status_messages = []

        for refund in refunds:
            amount = refund.get("amount_pkr", 0)
            refund_status = refund.get("status")

            if refund_status == "paid":
                message = (
                    f"PKR {amount:,} has been paid. "
                    "Refunds take 5 to 7 business days to appear in your account. "
                    "[refund_policy.md]"
                )

            elif refund_status == "processing":
                message = f"PKR {amount:,} is being processed."
            elif refund_status == "pending_approval":
                message = f"PKR {amount:,} is awaiting manager approval."
            else:
                message = (
                    f"PKR {amount:,} has status '{refund_status}'. "
                    "Our support team can provide more details."
                )

            status_messages.append(message)

        return build_result(
            f"Refund status for order {requested_order_id}: " + " ".join(status_messages),
            "refund_status",
        )

    # STEP 10: Individual order status
    # Check warranty for a specific order.
    if intent == "warranty":
        if not customer_id:
            return build_result(
                "Please log in to your customer account first.",
                "clarify",
            )

        if not requested_order_id:
            return build_result(
                "Please provide your order ID so I can check its warranty.",
                "clarify",
            )

        return check_order_warranty(
            requested_order_id,
            customer_id,
        )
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

    # STEP 11: Policy and general questions -> RAG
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

        # One retry: the model sometimes drops the citation, often in Roman Urdu.
        if "NO_ANSWER" not in answer and not validate_answer_citations(answer, citations):
            answer = generate_answer(
                query=f"{query}\n(Include the exact source citation in square brackets.)",
                supporting_results=retrieved,
                citations=citations,
            )
    except LLMUnavailableError:
        return build_result(
            "I can't help right now. Please try again in a moment.",
            "not_known",
        )

    # STEP 12: Validate citations
    verified = "NO_ANSWER" not in answer and validate_answer_citations(answer, citations)

    if verified:
        used_citations = {
            citation["citation"] for citation in citations if citation["citation"] in answer
        }

        supporting = [
            result
            for result in retrieved
            if f"[{result['source']} — {result['heading']}]" in used_citations
        ]

        if any(result["source"].startswith("archive_") for result in supporting):
            answer = "This is from the archived 2024 policy, which no longer applies. " + answer

    else:
        logger.warning("Answer failed citation check: %r", answer)
        answer = FALLBACK_ANSWER
        supporting = []

    # STEP 13: Log and return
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
