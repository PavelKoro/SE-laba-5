import os
import re
import time
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from pymongo import ASCENDING, MongoClient
from pymongo.errors import ConnectionFailure

MONGO_HOST = os.getenv("MONGO_HOST", "mongo")
MONGO_PORT = int(os.getenv("MONGO_PORT", "27017"))
MONGO_DB = os.getenv("MONGO_DB", "warehouse_db")
MONGO_USER = os.getenv("MONGO_USER", "root")
MONGO_PASSWORD = os.getenv("MONGO_PASSWORD", "root")
MONGO_AUTH_SOURCE = os.getenv("MONGO_AUTH_SOURCE", "admin")

MONGO_URI = (
    f"mongodb://{MONGO_USER}:{MONGO_PASSWORD}"
    f"@{MONGO_HOST}:{MONGO_PORT}/{MONGO_DB}?authSource={MONGO_AUTH_SOURCE}"
)

client = MongoClient(MONGO_URI)
db = client[MONGO_DB]
users_collection = db["users"]
products_collection = db["products"]
receipts_collection = db["receipts"]


def init_db() -> None:
    last_error = None
    for _ in range(30):
        try:
            client.admin.command("ping")
            _create_indexes()
            return
        except ConnectionFailure as error:
            last_error = error
            time.sleep(1)
    if last_error is not None:
        raise last_error


def _create_indexes() -> None:
    users_collection.create_index([("login", ASCENDING)], unique=True, name="ux_users_login")
    users_collection.create_index([("email", ASCENDING)], unique=True, name="ux_users_email")
    users_collection.create_index([("first_name", ASCENDING)], name="idx_users_first_name")
    users_collection.create_index([("last_name", ASCENDING)], name="idx_users_last_name")

    products_collection.create_index(
        [("owner_id", ASCENDING), ("external_id", ASCENDING)],
        unique=True,
        name="ux_products_owner_external_id",
    )
    products_collection.create_index(
        [("owner_id", ASCENDING), ("name", ASCENDING)],
        unique=True,
        name="ux_products_owner_name",
    )
    products_collection.create_index(
        [("owner_id", ASCENDING), ("quantity", ASCENDING)],
        name="idx_products_owner_quantity",
    )

    receipts_collection.create_index(
        [("owner_id", ASCENDING), ("created_at", -1)],
        name="idx_receipts_owner_created_at",
    )
    receipts_collection.create_index(
        [("owner_id", ASCENDING), ("product_id", ASCENDING)],
        name="idx_receipts_owner_product",
    )
    receipts_collection.create_index(
        [("product_id", ASCENDING), ("created_at", -1)],
        name="idx_receipts_product_created_at",
    )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_object_id(value: ObjectId | str) -> str:
    return str(value)


def serialize_user(document: dict) -> dict:
    return {
        "id": _serialize_object_id(document["_id"]),
        "login": document["login"],
        "first_name": document["first_name"],
        "last_name": document["last_name"],
        "email": document["email"],
        "role": document["role"],
    }


def get_user_with_password_by_login(login: str) -> Optional[dict]:
    document = users_collection.find_one({"login": {"$eq": login}})
    if document is None:
        return None

    user = serialize_user(document)
    user["password_hash"] = document["password_hash"]
    return user


def find_user_by_login(login: str) -> Optional[dict]:
    document = users_collection.find_one({"login": {"$eq": login}})
    return serialize_user(document) if document is not None else None


def find_users_by_name_mask(mask: str) -> list[dict]:
    normalized_mask = mask.strip()
    if not normalized_mask:
        raise ValueError("EMPTY_MASK")

    escaped_mask = re.escape(normalized_mask)
    query = {
        "$or": [
            {"first_name": {"$regex": escaped_mask, "$options": "i"}},
            {"last_name": {"$regex": escaped_mask, "$options": "i"}},
            {
                "$expr": {
                    "$regexMatch": {
                        "input": {"$concat": ["$last_name", " ", "$first_name"]},
                        "regex": escaped_mask,
                        "options": "i",
                    }
                }
            },
            {
                "$expr": {
                    "$regexMatch": {
                        "input": {"$concat": ["$first_name", " ", "$last_name"]},
                        "regex": escaped_mask,
                        "options": "i",
                    }
                }
            },
        ]
    }

    documents = users_collection.find(query).sort([("last_name", ASCENDING), ("first_name", ASCENDING)])
    return [serialize_user(document) for document in documents]


def create_user(login: str, first_name: str, last_name: str, email: str, password_hash: str, role: str) -> dict:
    now = _now()
    document = {
        "login": login,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "password_hash": password_hash,
        "role": role,
        "created_at": now,
        "updated_at": now,
        "active": True,
        "profile": {
            "display_name": f"{first_name} {last_name}",
            "phone": None,
        },
        "permissions": ["warehouse:read"] if role == "user" else ["warehouse:read", "warehouse:write", "admin"],
    }
    result = users_collection.insert_one(document)
    document["_id"] = result.inserted_id
    return serialize_user(document)
