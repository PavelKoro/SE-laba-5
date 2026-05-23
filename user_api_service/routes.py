from pymongo.errors import DuplicateKeyError
from fastapi import APIRouter, HTTPException, Request, Response

from auth import create_access_token, hash_password, verify_password
from cache import delete_cache_key, delete_cache_pattern, get_cache_json, normalize_key_part, set_cache_json
from database import create_user, find_user_by_login, find_users_by_name_mask, get_user_with_password_by_login
from models import UserCreate, UserCreateAdmin, UserLogin
from rate_limiter import check_login_rate_limit

router = APIRouter()

USER_LOGIN_CACHE_TTL_SECONDS = 300
USER_NAME_MASK_CACHE_TTL_SECONDS = 120


def _user_login_cache_key(login: str) -> str:
    return f"user:login:{normalize_key_part(login)}"


def _user_name_mask_cache_key(mask: str) -> str:
    return f"user:name_mask:{normalize_key_part(mask)}"


def _invalidate_user_search_cache(login: str) -> None:
    delete_cache_key(_user_login_cache_key(login))
    delete_cache_pattern("user:name_mask:*")


def register_user(user: UserCreate, role: str):
    existing_user = find_user_by_login(user.login)
    if existing_user:
        raise HTTPException(status_code=400, detail="Пользователь уже существует")

    try:
        create_user(
            login=user.login,
            first_name=user.first_name,
            last_name=user.last_name,
            email=user.email,
            password_hash=hash_password(user.password),
            role=role,
        )
    except DuplicateKeyError:
        raise HTTPException(status_code=400, detail="Пользователь с таким логином или email уже существует")

    _invalidate_user_search_cache(user.login)

    return {"message": "Вы зарегистрированы"}


@router.post("/api/v1/user/create", tags=["Регистрация пользователя"])
def register_regular_user(user: UserCreate):
    return register_user(user, role="user")


@router.post("/api/v1/admin/create", tags=["Регистрация пользователя"])
def register_admin_user(user: UserCreateAdmin):
    return register_user(user, role="admin")


@router.post("/api/v1/login", tags=["Авторизация пользователя (получение токена)"])
def login_user(user: UserLogin, request: Request, response: Response):
    rate_limit_headers = check_login_rate_limit(request=request, login=user.login)

    db_user = get_user_with_password_by_login(user.login)
    if not db_user or not verify_password(user.password, db_user["password_hash"]):
        raise HTTPException(status_code=401, detail="Неверные учетные данные", headers=rate_limit_headers)

    token = create_access_token(db_user["email"], db_user["role"], db_user["id"])
    for header_name, header_value in rate_limit_headers.items():
        response.headers[header_name] = header_value
    return {"access_token": token, "token_type": "Bearer"}


@router.get("/api/v1/user/search/login", tags=["Пользователь"])
def search_user_by_login(login: str):
    cache_key = _user_login_cache_key(login)
    cached_user = get_cache_json(cache_key)
    if cached_user is not None:
        return {"user": cached_user}

    db_user = find_user_by_login(login)
    if not db_user:
        raise HTTPException(status_code=404, detail="Пользователь не существует")

    set_cache_json(cache_key, db_user, USER_LOGIN_CACHE_TTL_SECONDS)
    return {"user": db_user}


@router.get("/api/v1/user/search/name", tags=["Пользователь"])
def search_users_by_name(mask: str):
    cache_key = _user_name_mask_cache_key(mask)
    cached_users = get_cache_json(cache_key)
    if cached_users is not None:
        return {"users": cached_users}

    try:
        users = find_users_by_name_mask(mask)
    except ValueError as error:
        if str(error) == "EMPTY_MASK":
            raise HTTPException(status_code=400, detail="Маска поиска не должна быть пустой")
        raise

    set_cache_json(cache_key, users, USER_NAME_MASK_CACHE_TTL_SECONDS)
    return {"users": users}
