# SE-5: система управления складом

Проект реализует REST API для системы управления складом. В приложении есть пользователи, товары и поступления товаров. Проект состоит из двух FastAPI-сервисов, MongoDB и Redis.

## Сервисы

| Сервис | Назначение | Порт |
|---|---|---:|
| `user-api` | регистрация, авторизация, поиск пользователей | `8001` |
| `warehouse-api` | товары, остатки, поступления, списания | `8002` |
| `mongo` | основная база данных MongoDB | `27017` |
| `redis` | кеширование и rate limiting | `6379` |

## Реализованные API

### User API

```text
POST /api/v1/user/create
POST /api/v1/admin/create
POST /api/v1/login
GET  /api/v1/user/search/login
GET  /api/v1/user/search/name
```

### Warehouse API

```text
GET  /api/v1/user/hello
GET  /api/v1/admin/hello
POST /api/v1/product/add
GET  /api/v1/product/search
GET  /api/v1/product/balances
POST /api/v1/receipt/create
GET  /api/v1/receipt/history
POST /api/v1/product/write_off
```

## Реализованные оптимизации

1. Кеширование GET-запросов через Redis по стратегии Cache-Aside / Lazy Loading.
2. Инвалидация кеша после успешных операций изменения данных.
3. Rate limiting для `POST /api/v1/login`.
4. Возврат `429 Too Many Requests` при превышении лимита.
5. Заголовки rate limiting:
   - `X-RateLimit-Limit`;
   - `X-RateLimit-Remaining`;
   - `X-RateLimit-Reset`;
   - `Retry-After` при превышении лимита.

## Кешируемые endpoint

```text
GET /api/v1/product/search      TTL 60 секунд
GET /api/v1/product/balances    TTL 30 секунд
GET /api/v1/receipt/history     TTL 60 секунд
GET /api/v1/user/search/login   TTL 300 секунд
GET /api/v1/user/search/name    TTL 120 секунд
```

## Инвалидация кеша

В `warehouse-api` кеш инвалидируется после:

```text
POST /api/v1/product/add
POST /api/v1/receipt/create
POST /api/v1/product/write_off
```

В `user-api` кеш поиска пользователей инвалидируется после:

```text
POST /api/v1/user/create
POST /api/v1/admin/create
```

## Rate limiting

Для `POST /api/v1/login` реализован Fixed Window Counter на Redis.

Лимит:

```text
5 запросов в минуту на комбинацию IP-адреса клиента и login
```

При превышении лимита API возвращает:

```text
HTTP/1.1 429 Too Many Requests
```

И заголовки:

```text
X-RateLimit-Limit: 5
X-RateLimit-Remaining: 0
X-RateLimit-Reset: <unix timestamp>
Retry-After: <seconds>
```

## Запуск

Из корня проекта выполните:

```bash
docker compose up --build
```

После запуска сервисы будут доступны по адресам:

```text
http://localhost:8001
http://localhost:8002
```

Swagger UI:

```text
http://localhost:8001/docs
http://localhost:8002/docs
```

## Переменные окружения

Основные переменные окружения уже заданы в `docker-compose.yaml`:

```env
MONGO_HOST=mongo
MONGO_PORT=27017
MONGO_DB=warehouse_db
MONGO_USER=root
MONGO_PASSWORD=root
MONGO_AUTH_SOURCE=admin
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_DB=0
CACHE_ENABLED=true
RATE_LIMIT_ENABLED=true
```

## Примеры запросов

### 1. Создание пользователя

```bash
curl -X POST "http://localhost:8001/api/v1/user/create" \
  -H "Content-Type: application/json" \
  -d '{
    "login": "ivan.ivanov",
    "first_name": "Иван",
    "last_name": "Иванов",
    "email": "ivan@example.com",
    "password": "secret"
  }'
```

### 2. Логин

```bash
curl -i -X POST "http://localhost:8001/api/v1/login" \
  -H "Content-Type: application/json" \
  -d '{
    "login": "ivan.ivanov",
    "password": "secret"
  }'
```

Ответ содержит JWT-токен. Для запросов к складу можно сразу сохранить токен в переменную:

```bash
TOKEN=$(curl -s -X POST "http://localhost:8001/api/v1/login" \
  -H "Content-Type: application/json" \
  -d '{"login":"ivan.ivanov","password":"secret"}' \
  | python -c "import json, sys; print(json.load(sys.stdin)['access_token'])")
```

### 3. Добавление товара

```bash
curl -X POST "http://localhost:8002/api/v1/product/add" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "id": 1,
    "name": "Ноутбук Lenovo ThinkPad"
  }'
```

### 4. Получение остатков

```bash
curl -X GET "http://localhost:8002/api/v1/product/balances" \
  -H "Authorization: Bearer $TOKEN"
```

### 5. Создание поступления

```bash
curl -X POST "http://localhost:8002/api/v1/receipt/create" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "name": "Ноутбук Lenovo ThinkPad",
    "quantity": 10
  }'
```

### 6. Получение истории поступлений

```bash
curl -X GET "http://localhost:8002/api/v1/receipt/history" \
  -H "Authorization: Bearer $TOKEN"
```

### 7. Поиск товара по названию

```bash
curl -X GET "http://localhost:8002/api/v1/product/search?name=Ноутбук%20Lenovo%20ThinkPad" \
  -H "Authorization: Bearer $TOKEN"
```

### 8. Списание товара

```bash
curl -X POST "http://localhost:8002/api/v1/product/write_off" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{
    "name": "Ноутбук Lenovo ThinkPad",
    "quantity": 2
  }'
```

## Проверка rate limiting

Выполните больше 5 login-запросов за одну минуту с одним и тем же `login`:

```bash
for i in 1 2 3 4 5 6; do
  curl -i -X POST "http://localhost:8001/api/v1/login" \
    -H "Content-Type: application/json" \
    -d '{
      "login": "ivan.ivanov",
      "password": "wrong-password"
    }'
  echo
  echo "---"
done
```

На шестом запросе должен вернуться ответ:

```text
HTTP/1.1 429 Too Many Requests
```

## Проверка кеширования

1. Выполните `GET /api/v1/product/balances` два раза подряд.
2. Первый запрос прочитает MongoDB и сохранит результат в Redis.
3. Второй запрос в пределах TTL вернет данные из Redis.
4. Выполните `POST /api/v1/receipt/create` или `POST /api/v1/product/write_off`.
5. Связанный кеш будет инвалидирован, и следующий GET-запрос снова обновит кеш из MongoDB.

## Статическая проверка Python-кода

```bash
python -m compileall user_api_service warehouse_api_service
```
