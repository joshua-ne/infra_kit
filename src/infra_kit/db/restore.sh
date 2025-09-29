#!/bin/bash

set -e

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKUP_DIR="$SCRIPT_DIR/backups"

# 选定 tar.gz 文件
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

# 判断恢复模式：根据文件名包含 books_users 判断为集合模式，否则为整库
FILENAME=$(basename "$BACKUP_TAR")
if [[ "$FILENAME" == *_books_users.tar.gz ]]; then
  RESTORE_MODE="collections"
else
  RESTORE_MODE="full"
fi

# 解压路径
BASENAME="${FILENAME%.tar.gz}"
EXTRACT_DIR="$BACKUP_DIR/extract_$BASENAME"
mkdir -p "$EXTRACT_DIR"
tar -xzf "$BACKUP_TAR" -C "$EXTRACT_DIR"

# MongoDB 连接配置
MONGO_HOST="localhost"
MONGO_PORT="27017"
MONGO_USER="root"
MONGO_PASS="121314"
AUTH_DB="admin"

if [ "$RESTORE_MODE" = "full" ]; then
  echo "📤 恢复整个数据库 reading_club ..."
  mongorestore \
    --host "$MONGO_HOST" \
    --port "$MONGO_PORT" \
    --username "$MONGO_USER" \
    --password "$MONGO_PASS" \
    --authenticationDatabase "$AUTH_DB" \
    --db reading_club \
    "$EXTRACT_DIR/reading_club" \
    --numInsertionWorkersPerCollection 1

elif [ "$RESTORE_MODE" = "collections" ]; then
  echo "📤 恢复部分集合至数据库 reading_club ..."
  for BSON_FILE in "$EXTRACT_DIR"/reading_club/*.bson; do
    COLLECTION=$(basename "$BSON_FILE" .bson)
    echo "   ↪ 恢复集合：$COLLECTION"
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

echo "🧹 清理解压目录：$EXTRACT_DIR"
rm -rf "$EXTRACT_DIR"
echo "✅ 恢复完成：MongoDB 数据已导入 reading_club"
