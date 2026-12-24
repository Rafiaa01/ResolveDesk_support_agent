
from src.store.json_store import read_json


def get_order(order_id: str, customer_id: str) -> dict | None:
    """
    Retrieve an order belonging to the authenticated customer.

    Returns None if the order does not exist or does not belong
    to the customer.
    """
    orders = read_json("orders.json", default=[])

    for order in orders:
        if (
            order.get("order_id") == order_id
            and order.get("customer_id") == customer_id
        ):
            return order

    return None


def list_orders(customer_id: str) -> list[dict]:
    """Return all orders belonging to the authenticated customer."""
    orders = read_json("orders.json", default=[])

    return [
        order
        for order in orders
        if order.get("customer_id") == customer_id
    ]
