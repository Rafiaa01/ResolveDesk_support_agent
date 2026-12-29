from getpass import getpass

from src.auth.jwt_auth import hash_password
from src.store.json_store import write_json

accounts = [
    ("ayesha@example.com", "customer", "C-101"),
    ("bilal@example.com", "customer", "C-102"),
    ("sana@example.com", "customer", "C-103"),
    ("daniyal@example.com", "customer", "C-104"),
    ("manager", "manager", "M-101"),
]

users = []

for username, role, customer_id in accounts:
    print(f"\nCreate password for: {username}")
    password = getpass("Password: ")

    if not password:
        raise ValueError(f"Password cannot be empty for {username}")

    users.append(
        {
            "user_id": username,
            "role": role,
            "customer_id": customer_id,
            "password_hash": hash_password(password),
        }
    )

write_json("users.json", users)

print(f"Successfully created {len(users)} accounts.")
