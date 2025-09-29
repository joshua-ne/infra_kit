#!/usr/bin/env python
"""简单的 MongoDB 连接测试脚本，基于当前 .env/.环境变量配置。"""

import os
import sys
from contextlib import suppress
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

os.environ.setdefault("MONGO_DB_NAME", "infra_kit_test")

from infra_kit.db.op.db_connection import MONGO_DB_NAME, mongo_client


def main() -> int:
    print("🔍 使用当前环境变量测试 MongoDB 连接...")

    try:
        with mongo_client() as client:
            client.admin.command('ping')
            print("✅ admin.ping 成功")

            with suppress(Exception):
                db_names = client.list_database_names()
                print(f"📚 当前数据库列表：{', '.join(db_names)}")

            db = client[MONGO_DB_NAME]
            collections = db.list_collection_names()
            if collections:
                preview = ', '.join(collections[:10])
                print(f"📁 数据库 `{MONGO_DB_NAME}` 的集合：{preview}" + (" ..." if len(collections) > 10 else ""))
            else:
                print(f"⚠️ 数据库 `{MONGO_DB_NAME}` 下暂无集合")

        print("🎉 MongoDB 连接测试完成")
        return 0
    except Exception as exc:  # pylint: disable=broad-except
        print("❌ 连接测试失败：", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
