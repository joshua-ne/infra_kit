#!/bin/bash

set -e

# MongoDB 容器配置
CONTAINER_NAME="mongodb"
MONGO_USER="root"
MONGO_PASS="121314"
AUTH_DB="admin"
DB_NAME="database_name"

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET="$1"

if [ -z "$TARGET" ]; then
  echo "❌ Usage: $0 [all|some_collections]"
  exit 1
fi

# 时间戳和路径设置
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_ROOT="$SCRIPT_DIR/backups"
TEMP_DIR="$BACKUP_ROOT/tmp_$TIMESTAMP"
TAR_FILE="$BACKUP_ROOT/${TIMESTAMP}_${TARGET}.tar.gz"

# 创建临时目录
mkdir -p "$TEMP_DIR"

# 执行备份
if [ "$TARGET" = "all" ]; then
  echo "📦 Full backup of database '$DB_NAME'..."
  docker exec "$CONTAINER_NAME" mongodump \
    --username "$MONGO_USER" \
    --password "$MONGO_PASS" \
    --authenticationDatabase "$AUTH_DB" \
    --db "$DB_NAME" \
    --out "/data/backup/$TIMESTAMP"

elif [ "$TARGET" = "some_collections" ]; then
  echo "📦 Partial backup: collections = some_collections..."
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

# 拷贝备份并清理容器中的临时文件
docker cp "$CONTAINER_NAME:/data/backup/$TIMESTAMP" "$TEMP_DIR"
docker exec "$CONTAINER_NAME" rm -rf "/data/backup/$TIMESTAMP"

# 压缩并清理临时目录
cd "$TEMP_DIR/$TIMESTAMP"
tar -czf "$TAR_FILE" .
cd "$SCRIPT_DIR"
rm -rf "$TEMP_DIR"

echo "✅ Backup completed: $TAR_FILE"
