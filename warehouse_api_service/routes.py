from pymongo.errors import DuplicateKeyError
from fastapi import APIRouter, Depends, HTTPException

from auth import get_current_user, is_admin
from cache import delete_cache_key, get_cache_json, normalize_key_part, set_cache_json
from database import (
    create_product,
    create_receipt_for_user,
    get_balances_for_user,
    get_product_by_name_for_user,
    get_receipt_history_for_user,
    write_off_product_for_user,
)
from models import ProductCreate, ReceiptCreate, WriteOffCreate

router = APIRouter()

PRODUCT_SEARCH_CACHE_TTL_SECONDS = 60
PRODUCT_BALANCES_CACHE_TTL_SECONDS = 30
RECEIPT_HISTORY_CACHE_TTL_SECONDS = 60


def _product_cache_key(owner_id: str, product_name: str) -> str:
    return f"warehouse:product:{owner_id}:{normalize_key_part(product_name)}"


def _balances_cache_key(owner_id: str) -> str:
    return f"warehouse:balances:{owner_id}"


def _receipt_history_cache_key(owner_id: str) -> str:
    return f"warehouse:receipt_history:{owner_id}"


def _invalidate_product_cache(owner_id: str, product_name: str) -> None:
    delete_cache_key(_balances_cache_key(owner_id))
    delete_cache_key(_product_cache_key(owner_id, product_name))


def _invalidate_receipt_cache(owner_id: str, product_name: str) -> None:
    _invalidate_product_cache(owner_id, product_name)
    delete_cache_key(_receipt_history_cache_key(owner_id))


@router.get("/api/v1/user/hello", tags=["Проверка обычного пользователя"])
def user_hello(user: dict = Depends(get_current_user)):
    return {"message": f"Привет, {user['email']}! Это страница для пользователей."}


@router.get("/api/v1/admin/hello", tags=["Проверка администратора"])
def admin_hello(admin: dict = Depends(is_admin)):
    return {"message": f"Привет, {admin['email']}! Это страница для администраторов."}


@router.post("/api/v1/product/add", tags=["Товары"])
def add_product(product: ProductCreate, user: dict = Depends(get_current_user)):
    try:
        new_product = create_product(owner_id=user["id"], product_id=product.id, name=product.name)
    except DuplicateKeyError:
        raise HTTPException(status_code=400, detail="Товар с таким id или названием уже существует в вашем складе")
    except ValueError as error:
        if str(error) in {"OWNER_NOT_FOUND", "INVALID_OWNER_ID"}:
            raise HTTPException(status_code=400, detail="Пользователь из токена отсутствует в базе")
        raise

    _invalidate_product_cache(owner_id=user["id"], product_name=product.name)

    return {
        "message": f"Товар {product.name} успешно добавлен на склад",
        "product": new_product,
    }


@router.get("/api/v1/product/search", tags=["Товары"])
def search_product_by_name(name: str, user: dict = Depends(get_current_user)):
    cache_key = _product_cache_key(user["id"], name)
    cached_product = get_cache_json(cache_key)
    if cached_product is not None:
        return cached_product

    product = get_product_by_name_for_user(owner_id=user["id"], name=name)
    if not product:
        raise HTTPException(status_code=404, detail="Такого товара на вашем складе нет")

    set_cache_json(cache_key, product, PRODUCT_SEARCH_CACHE_TTL_SECONDS)
    return product


@router.get("/api/v1/product/balances", tags=["Товары"])
def get_product_balances(user: dict = Depends(get_current_user)):
    cache_key = _balances_cache_key(user["id"])
    cached_balances = get_cache_json(cache_key)
    if cached_balances is not None:
        return cached_balances

    balances = get_balances_for_user(owner_id=user["id"])
    set_cache_json(cache_key, balances, PRODUCT_BALANCES_CACHE_TTL_SECONDS)
    return balances


@router.post("/api/v1/receipt/create", tags=["Поступления"])
def create_receipt(receipt: ReceiptCreate, user: dict = Depends(get_current_user)):
    if receipt.quantity < 1:
        raise HTTPException(status_code=400, detail="Значение количества товара должно быть строго больше 0")

    try:
        result = create_receipt_for_user(
            owner_id=user["id"],
            product_name=receipt.name,
            quantity=receipt.quantity,
        )
    except ValueError as error:
        if str(error) == "NOT_FOUND":
            raise HTTPException(status_code=404, detail="На вашем складе товара с таким названием нет")
        raise

    _invalidate_receipt_cache(owner_id=user["id"], product_name=receipt.name)

    return {
        "message": f"Поступление товара {receipt.name} успешно создано",
        "receipt": result["receipt"],
        "current_quantity": result["current_quantity"],
    }


@router.get("/api/v1/receipt/history", tags=["Поступления"])
def get_receipt_history(user: dict = Depends(get_current_user)):
    cache_key = _receipt_history_cache_key(user["id"])
    cached_history = get_cache_json(cache_key)
    if cached_history is not None:
        return cached_history

    history = get_receipt_history_for_user(owner_id=user["id"])
    set_cache_json(cache_key, history, RECEIPT_HISTORY_CACHE_TTL_SECONDS)
    return history


@router.post("/api/v1/product/write_off", tags=["Товары"])
def write_off_product(write_off: WriteOffCreate, user: dict = Depends(get_current_user)):
    if write_off.quantity < 1:
        raise HTTPException(status_code=400, detail="Значение количества товара должно быть строго больше 0")

    try:
        result = write_off_product_for_user(
            owner_id=user["id"],
            product_name=write_off.name,
            quantity=write_off.quantity,
        )
    except ValueError as error:
        error_code = str(error)
        if error_code == "NOT_FOUND":
            raise HTTPException(status_code=404, detail="Такого товара нет на вашем складе")
        if error_code == "EMPTY_STOCK":
            raise HTTPException(status_code=400, detail="Товар закончился на складе")
        if error_code == "INSUFFICIENT_STOCK":
            raise HTTPException(status_code=400, detail="Недостаточно товара на складе для списания")
        raise

    _invalidate_product_cache(owner_id=user["id"], product_name=write_off.name)

    return {
        "message": f"Товар {write_off.name} успешно списан со склада",
        "written_off_quantity": result["written_off_quantity"],
        "current_quantity": result["current_quantity"],
    }
