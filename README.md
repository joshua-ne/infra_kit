# infra-kit

一个包含结构化日志与数据访问辅助工具的 MongoDB 工具包。

```
pip install -e .
```

如果希望直接从 Git 安装指定版本，可以使用标签：

```
pip install "git+https://github.com/joshua-ne/infra_kit.git@v1.0.0"
```

想获取默认分支的最新代码，则去掉标签即可：

```
pip install --upgrade "git+https://github.com/joshua-ne/infra_kit.git@main"
``` 

升级：
```
pip install --upgrade "git+https://github.com/joshua-ne/infra_kit.git@v1.1.0"
```

### 在项目中声明依赖

- `requirements.txt`
  ```
  infra-kit @ git+https://github.com/joshua-ne/infra_kit.git@v1.0.0
  ```
- `pyproject.toml`（PEP 621）
  ```toml
  [project]
  dependencies = [
      "infra-kit @ git+https://github.com/joshua-ne/infra_kit.git@v1.0.0",
  ]
  ```
  如果希望始终拉取最新提交，可将版本标签换成 `@main`。

## 运行测试

测试套件需要可连接的 MongoDB 实例。若本地没有运行中的 Mongo，可按以下步骤使用 Docker 快速启动：

1. 安装 `docker` 与 `docker compose`，并确认 `docker compose version` 正常输出。
2. 在任意目录创建 `docker-compose.yml`，内容示例如下（可根据需要调整数据卷与端口）：
   ```yaml
   version: '3'
   services:
     mongodb:
       image: mongo:latest
       container_name: mongodb
       environment:
         MONGO_INITDB_ROOT_USERNAME: root
         MONGO_INITDB_ROOT_PASSWORD: 121314
       volumes:
         - ./mongodb_data:/data/db
       ports:
         - "28000:27017"
   ```
3. 执行 `docker compose up -d` 启动服务。

启动后设置环境变量并运行测试：

```
export MONGO_DB_NAME=infra_kit_test
PYTHONPATH=src pytest tests/test_db.py
```

## 自定义日志解析器

`infra_kit.log.get_logger()` 默认提供了常见的日志分发策略。如需按照业务需求调整，可以在应用启动时注册自定义解析器：

```python
from infra_kit.log import configure_logger_resolver, default_logger_resolver

def my_logger_resolver(name: str):
    # 根据需要返回任意 logging.Logger 实例
    return logging.getLogger(f"my-app.{name}")

configure_logger_resolver(my_logger_resolver)
```

调用 `configure_logger_resolver(None)`（或传入 `default_logger_resolver`）即可恢复默认行为。

### MongoDB 备份/恢复脚本示例

以下命令可作为运维参考，帮助备份或恢复 MongoDB 数据（需在容器内已设置 `mongodb` 服务，并根据实际环境修改账号、密码、数据库名称等参数）。

- **备份：**将脚本命名为 `backup.sh` 并赋予执行权限；使用 `./backup.sh all` 或 `./backup.sh some_collections`。

  ```bash
  #!/bin/bash
  set -e

  CONTAINER_NAME="mongodb"
  MONGO_USER="root"
  MONGO_PASS="121314"
  AUTH_DB="admin"
  DB_NAME="database_name"

  SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
  TARGET="$1"
  if [ -z "$TARGET" ]; then
    echo "❌ Usage: $0 [all|some_collections]"
    exit 1
  fi

  TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
  BACKUP_ROOT="$SCRIPT_DIR/backups"
  TEMP_DIR="$BACKUP_ROOT/tmp_$TIMESTAMP"
  TAR_FILE="$BACKUP_ROOT/${TIMESTAMP}_${TARGET}.tar.gz"

  mkdir -p "$TEMP_DIR"

  if [ "$TARGET" = "all" ]; then
    docker exec "$CONTAINER_NAME" mongodump \
      --username "$MONGO_USER" \
      --password "$MONGO_PASS" \
      --authenticationDatabase "$AUTH_DB" \
      --db "$DB_NAME" \
      --out "/data/backup/$TIMESTAMP"
  elif [ "$TARGET" = "some_collections" ]; then
    for COLLECTION in collection_1 collection_2 collection_n; do
      docker exec "$CONTAINER_NAME" mongodump \
        --username "$MONGO_USER" \
        --password "$MONGO_PASS" \
        --authenticationDatabase "$AUTH_DB" \
        --db "$DB_NAME" \
        --collection "$COLLECTION" \
        --out "/data/backup/$TIMESTAMP"
    done
  else
    echo "❌ Invalid target: $TARGET"
    exit 1
  fi

  docker cp "$CONTAINER_NAME:/data/backup/$TIMESTAMP" "$TEMP_DIR"
  docker exec "$CONTAINER_NAME" rm -rf "/data/backup/$TIMESTAMP"

  cd "$TEMP_DIR/$TIMESTAMP"
  tar -czf "$TAR_FILE" .
  cd "$SCRIPT_DIR"
  rm -rf "$TEMP_DIR"

  echo "✅ Backup completed: $TAR_FILE"
  ```

- **恢复：**命名为 `restore.sh` 后执行 `./restore.sh [备份文件名]`，文件名可选，若不指定将恢复最新的备份。

  ```bash
  #!/bin/bash
  set -e

  SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
  BACKUP_DIR="$SCRIPT_DIR/backups"

  SPECIFIED_TAR="$1"
  if [ -n "$SPECIFIED_TAR" ]; then
    BACKUP_TAR="$BACKUP_DIR/$SPECIFIED_TAR"
    if [ ! -f "$BACKUP_TAR" ]; then
      echo "❌ 指定的备份文件不存在: $BACKUP_TAR"
      exit 1
    fi
  else
    BACKUP_TAR=$(ls -t "$BACKUP_DIR"/*.tar.gz 2>/dev/null | head -n 1)
    if [ -z "$BACKUP_TAR" ]; then
      echo "❌ 未找到任何 .tar.gz 备份文件"
      exit 1
    fi
    echo "📦 使用最新备份文件: $(basename "$BACKUP_TAR")"
  fi

  FILENAME=$(basename "$BACKUP_TAR")
  if [[ "$FILENAME" == *_books_users.tar.gz ]]; then
    RESTORE_MODE="collections"
  else
    RESTORE_MODE="full"
  fi

  BASENAME="${FILENAME%.tar.gz}"
  EXTRACT_DIR="$BACKUP_DIR/extract_$BASENAME"
  mkdir -p "$EXTRACT_DIR"
  tar -xzf "$BACKUP_TAR" -C "$EXTRACT_DIR"

  MONGO_HOST="localhost"
  MONGO_PORT="27017"
  MONGO_USER="root"
  MONGO_PASS="121314"
  AUTH_DB="admin"

  if [ "$RESTORE_MODE" = "full" ]; then
    mongorestore \
      --host "$MONGO_HOST" \
      --port "$MONGO_PORT" \
      --username "$MONGO_USER" \
      --password "$MONGO_PASS" \
      --authenticationDatabase "$AUTH_DB" \
      --db reading_club \
      "$EXTRACT_DIR/reading_club" \
      --numInsertionWorkersPerCollection 1
  else
    for BSON_FILE in "$EXTRACT_DIR"/reading_club/*.bson; do
      COLLECTION=$(basename "$BSON_FILE" .bson)
      mongorestore \
        --drop \
        --host "$MONGO_HOST" \
        --port "$MONGO_PORT" \
        --username "$MONGO_USER" \
        --password "$MONGO_PASS" \
        --authenticationDatabase "$AUTH_DB" \
        --db reading_club \
        --collection "$COLLECTION" \
        "$BSON_FILE"
    done
  fi

  rm -rf "$EXTRACT_DIR"
  echo "✅ 恢复完成：MongoDB 数据已导入 reading_club"
  ```

### 环境变量说明

| 变量名 | 作用 | 默认值 / 说明 |
| ------ | ---- | ------------- |
| `LOG_DIR` | 指定日志文件保存目录 | 默认为 `<项目根目录>/logs`。允许使用相对路径或 `~`。 |
| `INFRA_KIT_PROJECT_DIR` | 手动指定项目根目录 | 若未设置，使用当前工作目录 (`Path.cwd()`)，便于在虚拟环境中仍将日志集中到业务项目目录。
| `PROJECT_DIR` | 兼容性变量，与 `INFRA_KIT_PROJECT_DIR` 作用一致 | 若两者同时存在，优先使用 `INFRA_KIT_PROJECT_DIR`。 |
| `PRESET_LOGGERS` | 预创建的日志名称列表 | 支持 Python/JSON 字面量列表或以逗号分隔的字符串，例如 `PRESET_LOGGERS=["worker","api"]` 或 `PRESET_LOGGERS=worker,api`。自动跳过空字符串及重复项，内置 `default` 始终存在。 |
| `MONGO_DB_NAME` | MongoDB 数据库名称 | **必填**。缺失时数据库相关模块会抛出异常。 |
| `MONGO_URI` / `MONGO_ATLAS_URI` | MongoDB 连接 URI | 设置任一即可覆盖主机/端口配置，优先级高于 `MONGO_HOST`/`MONGO_PORT`。 |
| `MONGO_HOST` / `MONGO_PORT` | MongoDB 主机与端口 | 默认 `localhost:27017`，当未提供 URI 时生效。 |
| `MONGO_USER` / `MONGO_PASS` | MongoDB 用户名、密码 | 若指定需要认证。 |
| `MONGO_AUTH_SOURCE` | 认证数据库 | 可选，默认 `admin`。 |
| `MONGO_MODE` | 选择连接模式（如 `atlas`） | 影响 URI 解析逻辑，详见 `db/op/db_connection.py`。 |
| `MONGO_SERVER_API_VERSION` | Atlas Server API 版本 | 仅在使用 Atlas 时可选，形如 `1`。 |
| `USE_CONNECTION_POOL` | 是否使用连接池 | 默认 `True`。设为 `False` 时使用直接连接。 |
| `MONGO_MAX_CONNECTIONS` 等 | 连接池配置 (`MONGO_MIN_POOL_SIZE`、`MONGO_MAX_IDLE_TIME_MS`、`MONGO_WAIT_QUEUE_TIMEOUT_MS`) | 可调节连接池上下限、等待超时等参数。 |
