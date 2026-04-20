# Payment Processing Service

Асинхронный микросервис обработки платежей на FastAPI + RabbitMQ + PostgreSQL.

## Запуск

```bash
docker compose up --build
```

API доступен на `http://localhost:8000`  
RabbitMQ Management UI: `http://localhost:15672` (guest / guest)

## Аутентификация

Все запросы требуют заголовок `X-API-Key: secret-api-key`.

## API

### Создать платёж

```bash
curl -X POST http://localhost:8000/api/v1/payments \
  -H "Content-Type: application/json" \
  -H "X-API-Key: secret-api-key" \
  -H "Idempotency-Key: unique-key-123" \
  -d '{
    "amount": "100.50",
    "currency": "RUB",
    "description": "Test payment",
    "metadata": {"order_id": "42"},
    "webhook_url": "https://webhook.site/your-id"
  }'
```

Ответ `202 Accepted`:
```json
{
  "payment_id": "...",
  "status": "pending",
  "created_at": "2026-04-18T12:00:00Z"
}
```

### Получить платёж

```bash
curl http://localhost:8000/api/v1/payments/{payment_id} \
  -H "X-API-Key: secret-api-key"
```

## Тесты

Требуют запущенного PostgreSQL (например, через `docker compose up db`).

```bash
pip install -r requirements-test.txt
pytest -v
```

Тесты используют ту же БД (`localhost:5432`), но без RabbitMQ — брокер замокан. После каждого теста данные очищаются.

Для кастомной БД:
```bash
TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/payments_test pytest -v
```

## Архитектура

```
Client → POST /api/v1/payments
           │
           ├─ Пишет Payment + OutboxEvent в одной транзакции (PostgreSQL)
           │
           └─ Outbox Poller (фон, каждые 2 сек)
                │
                └─ Публикует в RabbitMQ: payments_exchange → payments.new
                                                │
                                          Consumer (отдельный контейнер)
                                                │
                                          ├─ Эмуляция (2–5 сек, 90% успех)
                                          ├─ Обновляет статус в БД
                                          ├─ Отправляет webhook (3 попытки)
                                          └─ При ошибке: retry × 3 → DLQ
```

## Гарантии

| Механизм | Описание |
|----------|-----------|
| **Outbox pattern** | Payment + событие записываются атомарно; публикация в RabbitMQ — отдельно |
| **Idempotency Key** | Повторный POST с тем же ключом возвращает существующий платёж |
| **Retry (consumer)** | До 3 попыток обработки с передачей счётчика в теле сообщения |
| **Dead Letter Queue** | Сообщения после 3 неудач → `payments.dead` |
| **Webhook retry** | 3 попытки с экспоненциальной задержкой (1s, 2s, 4s) |
