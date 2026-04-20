from faststream.rabbit import RabbitExchange, RabbitQueue, ExchangeType

# Exchanges
payments_exchange = RabbitExchange("payments_exchange", type=ExchangeType.DIRECT, durable=True)
dlq_exchange = RabbitExchange("payments_dlq_exchange", type=ExchangeType.DIRECT, durable=True)

# Queues
payments_queue = RabbitQueue(
    "payments.new",
    durable=True,
    routing_key="payments.new",
    arguments={
        "x-dead-letter-exchange": "payments_dlq_exchange",
        "x-dead-letter-routing-key": "payments.dead",
    },
)

dlq_queue = RabbitQueue("payments.dead", durable=True, routing_key="payments.dead")
