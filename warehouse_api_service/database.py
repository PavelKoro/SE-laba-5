import os
import time
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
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
        [("owner_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_receipts_owner_created_at",
    )
    receipts_collection.create_index(
        [("owner_id", ASCENDING), ("product_id", ASCENDING)],
        name="idx_receipts_owner_product",
    )
    receipts_collection.create_index(
        [("product_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_receipts_product_created_at",
    )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _to_object_id(value: str | ObjectId) -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        raise ValueError("INVALID_OWNER_ID")


def _format_time(value: datetime) -> str:
    return value.strftime("%d.%m.%Y %H:%M:%S")


def _serialize_product(document: dict, receipt_history: Optional[list[dict]] = None) -> dict:
    return {
        "id": document["external_id"],
        "name": document["name"],
        "quantity": document["quantity"],
        "receipt_history": receipt_history if receipt_history is not None else [],
    }


def _serialize_receipt(document: dict) -> dict:
    return {
        "name": document["product_name_snapshot"],
        "quantity": document["quantity"],
        "time": _format_time(document["created_at"]),
    }


def create_product(owner_id: str, product_id: int, name: str) -> dict:
    owner_object_id = _to_object_id(owner_id)
    owner = users_collection.find_one({"_id": owner_object_id})
    if owner is None:
        raise ValueError("OWNER_NOT_FOUND")

    now = _now()
    document = {
        "owner_id": owner_object_id,
        "external_id": product_id,
        "name": name,
        "quantity": 0,
        "tags": [],
        "categories": ["Без категории"],
        "metadata": {
            "unit": "шт.",
            "status": "active",
            "last_receipt_at": None,
        },
        "receipt_history": [],
        "created_at": now,
        "updated_at": now,
    }
    result = products_collection.insert_one(document)
    document["_id"] = result.inserted_id
    return _serialize_product(document)


def get_product_by_name_for_user(owner_id: str, name: str) -> Optional[dict]:
    owner_object_id = _to_object_id(owner_id)
    product_document = products_collection.find_one({"owner_id": owner_object_id, "name": name})
    if product_document is None:
        return None

    receipt_documents = receipts_collection.find(
        {"owner_id": owner_object_id, "product_id": product_document["_id"]}
    ).sort([("created_at", ASCENDING), ("_id", ASCENDING)])

    receipt_history = [_serialize_receipt(document) for document in receipt_documents]
    return _serialize_product(product_document, receipt_history=receipt_history)


def get_balances_for_user(owner_id: str) -> list[dict]:
    owner_object_id = _to_object_id(owner_id)
    documents = products_collection.find({"owner_id": owner_object_id}).sort([("external_id", ASCENDING)])
    return [
        {
            "id": document["external_id"],
            "name": document["name"],
            "quantity": document["quantity"],
        }
        for document in documents
    ]


def create_receipt_for_user(owner_id: str, product_name: str, quantity: int) -> dict:
    owner_object_id = _to_object_id(owner_id)
    now = _now()

    updated_product = products_collection.find_one_and_update(
        {"owner_id": owner_object_id, "name": product_name},
        {
            "$inc": {"quantity": quantity},
            "$set": {"updated_at": now, "metadata.last_receipt_at": now},
            "$push": {
                "receipt_history": {
                    "$each": [{"quantity": quantity, "created_at": now}],
                    "$slice": -20,
                }
            },
        },
        return_document=ReturnDocument.AFTER,
    )

    if updated_product is None:
        raise ValueError("NOT_FOUND")

    receipt_document = {
        "owner_id": owner_object_id,
        "product_id": updated_product["_id"],
        "product_name_snapshot": updated_product["name"],
        "quantity": quantity,
        "created_at": now,
        "source": "api",
        "comment": "Поступление товара через FastAPI",
    }

    try:
        receipts_collection.insert_one(receipt_document)
    except Exception:
        products_collection.update_one(
            {"_id": updated_product["_id"]},
            {"$inc": {"quantity": -quantity}, "$set": {"updated_at": _now()}},
        )
        raise

    return {
        "receipt": _serialize_receipt(receipt_document),
        "current_quantity": updated_product["quantity"],
    }


def get_receipt_history_for_user(owner_id: str) -> list[dict]:
    owner_object_id = _to_object_id(owner_id)
    documents = receipts_collection.find({"owner_id": owner_object_id}).sort(
        [("created_at", ASCENDING), ("_id", ASCENDING)]
    )
    return [_serialize_receipt(document) for document in documents]


def write_off_product_for_user(owner_id: str, product_name: str, quantity: int) -> dict:
    owner_object_id = _to_object_id(owner_id)

    updated_product = products_collection.find_one_and_update(
        {
            "owner_id": owner_object_id,
            "name": product_name,
            "quantity": {"$gte": quantity},
        },
        {
            "$inc": {"quantity": -quantity},
            "$set": {"updated_at": _now()},
        },
        return_document=ReturnDocument.AFTER,
    )

    if updated_product is None:
        existing_product = products_collection.find_one({"owner_id": owner_object_id, "name": product_name})
        if existing_product is None:
            raise ValueError("NOT_FOUND")
        if existing_product["quantity"] == 0:
            raise ValueError("EMPTY_STOCK")
        if existing_product["quantity"] < quantity:
            raise ValueError("INSUFFICIENT_STOCK")
        raise ValueError("WRITE_OFF_FAILED")

    return {
        "written_off_quantity": quantity,
        "current_quantity": updated_product["quantity"],
    }
