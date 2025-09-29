# MongoDB 使用说明

## 环境准备
- 确保 `.env` 或环境变量中配置了 Mongo 连接参数：`MONGO_DB_NAME`、`MONGO_URI` / `MONGO_HOST`、`MONGO_PORT`、`MONGO_USER`、`MONGO_PASS` 等。
- 可通过 `USE_CONNECTION_POOL` 控制是否启用连接池，默认启用，具体逻辑见 `db/op/db_connection.py`。
- 推荐在虚拟环境中安装依赖：`pip install -r requirements.txt`。

## 定义 Pydantic 模型
- 模型必须包含 `id` 字段，作为 MongoDB `_id` 使用（字符串或 ObjectId 格式均可， default_factory=lambda: str(uuid.uuid4())）。
- 其余字段会按 `model_dump()` 的结果完整写入数据库，包括值为 `None` 的字段。
- 如果模型使用字段别名，需在 Pydantic v2 中设置 `model_config = ConfigDict(populate_by_name=True)`，以确保导出时包含原始字段名。

## 常用操作
所有函数位于 `db/op/object_op_sw.py`，返回 `(SomethingWrong | None, Result | None)`：

- `insert_object(model, collection)`：插入整份模型，必要时自动启用分块存储。
- `get_object_by_id(doc_id, Model, collection)`：按 `_id` 查询并返回 Pydantic 模型。
- `get_objects_by_conditions(conditions, Model, collection, limit=0)`：条件查询，可限制数量。
- `get_one_object_by_conditions(conditions, Model, collection)`：仅返回第一条记录。
- `update_object(doc_id, model, collection, partial=False)`：
  - `partial=False`（默认）：认为传入对象是“全量更新”，会写回全部字段。
  - `partial=True`：仅写入显式提供的字段，适合补丁式更新。
- `delete_object(doc_id, collection)`：删除单条记录。
- `delete_objects_by_conditions(conditions, collection)`：按条件批量删除，返回成功删除数量。
- `count_objects(conditions, collection)`、`object_exists(conditions, collection)`：统计或判断是否存在。
- `aggregate_objects(pipeline, collection, obj_class=None)`：执行聚合管道，支持返回字典或 Pydantic 模型列表。
- `get_all_objects(Model, collection)`：获取集合内所有文档。

## 大文档与分块存储
- 若文档 BSON 大小超过 `CHUNK_SIZE`（默认 15MB），系统会：
  1. 将完整文档写入 `<collection>_chunks` 辅助集合；
  2. 在主集合中只保留 `_id`、`is_chunked=True` 以及尽可能多的“小字段”；
  3. 记录被移入分块的字段名于 `__chunked_fields__`。
- 查询、更新时会自动合并分块数据；删除时会同时清理主文档与分块集合。
- 若业务需要针对大字段建立索引或过滤，请确保这些字段能保留在主集合中，或调整模型设计。

## 注意事项
- 任何数据库操作返回 `SomethingWrong` 时，优先检查 `code` 字段（`NOT_FOUND`、`CONNECTION_ERROR` 等）以判定错误类型。
- `update_object` 会调用 `model_dump()` 合并数据；传入局部模型时必须显式设置 `partial=True`。
- 删除或更新操作在失败时不会修改数据，不会残留脏状态。
- 所有函数要求调用方提供数据库客户端（内部由 `get_db_client()` 负责获取），不要在外部自行关闭连接池中的客户端。
- 如果应用需要事务或会话级别操作，需要额外封装本工具函数，目前尚未提供事务支持。

## 测试
- 在已配置好 MongoDB 的环境中运行：`python db/test/test_db.py`，覆盖常用 CRUD、聚合、分块逻辑等场景。
- 若使用自定义集合名称，请在测试前调整 `db/test/test_db.py` 中的 `COLLECTION` 常量。
