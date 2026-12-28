
import calendar
from dataclasses import dataclass
from datetime import date
from enum import Enum

APP_TODAY = date(2026, 12, 15)

CHANGE_OF_MIND_WINDOW_DAYS = 14
DEFECT_WINDOW_DAYS = 30
TRANSIT_DAMAGE_WINDOW_DAYS = 7

REFUND_APPROVAL_LIMIT_PKR = 15_000
DELIVERY_FEE_PKR = 300


def days_since_delivery(
    delivered_on: str,
    today: date = APP_TODAY,
) -> int:
    """Return elapsed days, with delivery day counted as day 0."""
    delivery_date = date.fromisoformat(delivered_on)
    return (today - delivery_date).days


def add_months(start_date: date, months: int) -> date:
    """Add calendar months while handling shorter destination months."""
    month_index = start_date.month - 1 + months
    year = start_date.year + month_index // 12
    month = month_index % 12 + 1

    last_day = calendar.monthrange(year, month)[1]
    day = min(start_date.day, last_day)

    return date(year, month, day)


def warranty_expiry_date(
    delivered_on: str,
    warranty_months: int,
) -> date:
    """Calculate the inclusive warranty expiry date."""
    delivery_date = date.fromisoformat(delivered_on)
    return add_months(delivery_date, warranty_months)


class ClaimType(str, Enum):
    CHANGE_OF_MIND = "change_of_mind"
    DEFECT = "defect"
    TRANSIT_DAMAGE = "transit_damage"
    WARRANTY = "warranty"


class Remedy(str, Enum):
    REFUND = "refund"
    REPAIR = "repair"
    HUMAN_REVIEW = "human_review"
    NOT_ELIGIBLE = "not_eligible"


@dataclass
class PolicyDecision:
    eligible: bool
    remedy: Remedy
    reason: str
    days_since_delivery: int | None = None
    refund_amount_pkr: int = 0
    manager_approval_required: bool = False
    requires_photo: bool = False
    requires_customer_choice: bool = False


def evaluate_warranty(
    order: dict,
    product: dict,
    elapsed_days: int,
    today: date,
    defect_cause: str | None,
) -> PolicyDecision:
    """Evaluate whether a manufacturing fault qualifies for warranty repair."""

    delivered_on = order["delivered_on"]
    warranty_months = product.get("warranty_months")

    if not isinstance(warranty_months, int) or warranty_months <= 0:
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.HUMAN_REVIEW,
            reason="Product warranty information is missing or invalid.",
            days_since_delivery=elapsed_days,
        )

    expiry_date = warranty_expiry_date(
        delivered_on,
        warranty_months,
    )

    if today > expiry_date:
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason=f"The product warranty expired on {expiry_date.isoformat()}.",
            days_since_delivery=elapsed_days,
        )

    if defect_cause is None:
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason="Please confirm the cause of the product fault.",
            days_since_delivery=elapsed_days,
            requires_customer_choice=True,
        )

    if not isinstance(defect_cause, str):
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason="Invalid fault cause.",
            days_since_delivery=elapsed_days,
            requires_customer_choice=True,
        )

    cause = defect_cause.strip().lower()

    excluded_causes = {
        "limescale",
        "drop_damage",
        "commercial_use",
    }

    if cause in excluded_causes:
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason=f"{cause.replace('_', ' ').capitalize()} is excluded from warranty coverage.",
            days_since_delivery=elapsed_days,
        )

    if cause != "manufacturing":
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason="Unknown fault cause. Please provide a valid fault classification.",
            days_since_delivery=elapsed_days,
            requires_customer_choice=True,
        )

    return PolicyDecision(
        eligible=True,
        remedy=Remedy.REPAIR,
        reason="Manufacturing fault qualifies for free warranty repair.",
        days_since_delivery=elapsed_days,
        refund_amount_pkr=0,
    )


def evaluate_claim(
    order: dict,
    product: dict,
    claim_type: ClaimType,
    item_condition: str | None = None,
    customer_choice: str | None = None,
    photo_verified: bool = False,
    defect_cause: str | None = None,
    today: date = APP_TODAY,
) -> PolicyDecision:
    """Evaluate a customer claim using deterministic policy rules."""

    # Step 1: Validate delivery information.
    delivered_on = order.get("delivered_on")

    if not delivered_on:
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason="Order has not been delivered yet.",
        )

    elapsed_days = days_since_delivery(delivered_on, today)

    if elapsed_days < 0:
        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason="Delivery date cannot be in the future.",
        )

    # Step 2: Change-of-mind return policy.
    if claim_type == ClaimType.CHANGE_OF_MIND:

        if order.get("final_sale", False):
            return PolicyDecision(
                eligible=False,
                remedy=Remedy.NOT_ELIGIBLE,
                reason="Final-sale items are not eligible for change-of-mind returns.",
                days_since_delivery=elapsed_days,
            )

        if elapsed_days > CHANGE_OF_MIND_WINDOW_DAYS:
            return PolicyDecision(
                eligible=False,
                remedy=Remedy.NOT_ELIGIBLE,
                reason="The 14-day change-of-mind return window has expired.",
                days_since_delivery=elapsed_days,
            )

        if item_condition is None:
            return PolicyDecision(
                eligible=False,
                remedy=Remedy.NOT_ELIGIBLE,
                reason="Please confirm whether the item is unopened.",
                days_since_delivery=elapsed_days,
                requires_customer_choice=True,
            )

        if (
            not isinstance(item_condition, str)
            or item_condition.strip().lower() != "unopened"
        ):
            return PolicyDecision(
                eligible=False,
                remedy=Remedy.NOT_ELIGIBLE,
                reason="Opened items are not eligible for change-of-mind returns.",
                days_since_delivery=elapsed_days,
            )

        return PolicyDecision(
            eligible=True,
            remedy=Remedy.REFUND,
            reason="Unopened item qualifies for a change-of-mind return.",
            days_since_delivery=elapsed_days,
            refund_amount_pkr=product["price_pkr"],
        )

    # Step 3: Manufacturing defect policy.
    if claim_type == ClaimType.DEFECT:

        # After 30 days, check warranty eligibility.
        if elapsed_days > DEFECT_WINDOW_DAYS:
            return evaluate_warranty(
                order,
                product,
                elapsed_days,
                today,
                defect_cause,
            )

        if customer_choice is None:
            return PolicyDecision(
                eligible=True,
                remedy=Remedy.HUMAN_REVIEW,
                reason="Manufacturing defect reported within 30 days. Customer must choose refund or repair.",
                days_since_delivery=elapsed_days,
                requires_customer_choice=True,
            )

        if isinstance(customer_choice, str):
            choice = customer_choice.strip().lower()
        else:
            choice = ""

        if choice == "refund":
            return PolicyDecision(
                eligible=True,
                remedy=Remedy.REFUND,
                reason="Manufacturing defect qualifies for a refund.",
                days_since_delivery=elapsed_days,
                refund_amount_pkr=product["price_pkr"],
            )

        if choice == "repair":
            return PolicyDecision(
                eligible=True,
                remedy=Remedy.REPAIR,
                reason="Manufacturing defect qualifies for repair.",
                days_since_delivery=elapsed_days,
            )

        return PolicyDecision(
            eligible=False,
            remedy=Remedy.NOT_ELIGIBLE,
            reason="Invalid choice. Customer must choose refund or repair.",
            days_since_delivery=elapsed_days,
            requires_customer_choice=True,
        )

    # Step 4: Explicit warranty claim.
    if claim_type == ClaimType.WARRANTY:
        return evaluate_warranty(
            order,
            product,
            elapsed_days,
            today,
            defect_cause,
        )

    # Step 5: Transit damage policy.
    if claim_type == ClaimType.TRANSIT_DAMAGE:

        # Claims reported after 7 days require human review.
        if elapsed_days > TRANSIT_DAMAGE_WINDOW_DAYS:
            return PolicyDecision(
                eligible=True,
                remedy=Remedy.HUMAN_REVIEW,
                reason="Transit damage was reported after 7 days. Human review is required.",
                days_since_delivery=elapsed_days,
            )

        # A verified photo is required within the 7-day window.
        if not photo_verified:
            return PolicyDecision(
                eligible=False,
                remedy=Remedy.NOT_ELIGIBLE,
                reason="A verified photo showing the item and damage is required for a transit damage claim.",
                days_since_delivery=elapsed_days,
                requires_photo=True,
            )

        return PolicyDecision(
            eligible=True,
            remedy=Remedy.REFUND,
            reason="Transit damage reported within 7 days with verified photo evidence.",
            days_since_delivery=elapsed_days,
            refund_amount_pkr=product["price_pkr"],
        )

    return PolicyDecision(
        eligible=False,
        remedy=Remedy.NOT_ELIGIBLE,
        reason="This claim type has not been implemented yet.",
        days_since_delivery=elapsed_days,
    )
