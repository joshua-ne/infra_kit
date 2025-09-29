# infra-kit

A MongoDB utility toolkit with structured logging and data access helpers.

```
pip install -e .
```

## Run Tests

The integration suite expects a MongoDB instance. Start one via the bundled
compose file and set the database name before running pytest:

```
docker compose -f src/infra_kit/db/docker/docker-compose.yml up -d
export MONGO_DB_NAME=infra_kit_test
PYTHONPATH=src pytest tests/test_db.py
```

## Custom Logger Resolver

`infra_kit.log.get_logger()` comes with sensible defaults. If your application
needs different routing rules, register a resolver function once during app
startup:

```python
from infra_kit.log import configure_logger_resolver, default_logger_resolver

def my_logger_resolver(name: str):
    # compose your own logic or fall back to the default resolver
    return logging.getLogger(f"my-app.{name}")

configure_logger_resolver(my_logger_resolver)
```

Call `configure_logger_resolver(None)` (or use `default_logger_resolver`) to
revert to the built-in behaviour.
