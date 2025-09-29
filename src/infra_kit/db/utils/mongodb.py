from typing import Any, Dict, List, Optional, Tuple

from bson.json_util import dumps
from pymongo import MongoClient
from pymongo.errors import OperationFailure

from infra_kit.db.utils.chunk_handler import (
    CHUNK_SIZE,
    load_large_document,
    save_large_document,
)


def _ensure_client(client: Optional[MongoClient]) -> MongoClient:
    if client is None:
        raise ValueError("No database client provided.")
    return client


def _measure_bson_size(data: Any) -> int:
    """Return the serialized size (bytes) of the document when stored in MongoDB."""
    return len(dumps(data).encode('utf-8'))


def _get_collection(client: MongoClient, db_name: str, collection_name: str):
    db = client.get_database(db_name)
    return db.get_collection(collection_name)


def _get_chunk_collection(client: MongoClient, db_name: str, collection_name: str):
    return _get_collection(client, db_name, f"{collection_name}_chunks")


def _build_metadata_document(data: Dict[str, Any]) -> Dict[str, Any]:
    """Build a metadata document small enough for the main collection when chunks are used."""
    if '_id' not in data:
        raise ValueError("Document missing _id field for chunked storage.")

    metadata: Dict[str, Any] = {
        '_id': data['_id'],
        'is_chunked': True,
    }

    candidates: List[Tuple[str, Any, int]] = []
    for key, value in data.items():
        if key in {'_id', 'is_chunked'}:
            continue
        field_size = _measure_bson_size({key: value})
        candidates.append((key, value, field_size))

    # Prefer to keep smaller fields so we stay under the threshold.
    candidates.sort(key=lambda item: item[2])

    chunked_fields: List[str] = []
    current_size = _measure_bson_size(metadata)

    for key, value, field_size in candidates:
        # Recalculate with tentative insertion to account for BSON overhead accurately.
        metadata[key] = value
        new_size = _measure_bson_size(metadata)
        if new_size <= CHUNK_SIZE:
            current_size = new_size
            continue

        # Field does not fit – move it to chunk-only storage.
        metadata.pop(key, None)
        chunked_fields.append(key)

    if chunked_fields:
        metadata['__chunked_fields__'] = chunked_fields

    if _measure_bson_size(metadata) > CHUNK_SIZE:
        raise ValueError("Metadata document still exceeds CHUNK_SIZE after trimming fields.")

    return metadata


def insert_data(db_name, collection_name, data, client: Optional[MongoClient] = None):
    """
    插入数据到指定集合
    
    :param db_name: 数据库名称
    :param collection_name: 集合名称
    :param data: 要插入的数据
    :param client: MongoDB客户端实例（由调用者负责关闭）
    :return: (成功标志, 结果或错误消息)
    """
    try:
        mongo_client = _ensure_client(client)
        collection = _get_collection(mongo_client, db_name, collection_name)
        chunks_collection = _get_chunk_collection(mongo_client, db_name, collection_name)

        serialized_data = dumps(data)
        if len(serialized_data.encode('utf-8')) > CHUNK_SIZE:
            # 如果整体超过 CHUNK_SIZE，进行分块存储
            metadata = _build_metadata_document(data)
            chunks_collection.delete_many({'doc_id': str(data['_id'])})
            save_large_document(str(data['_id']), data, chunks_collection)
            result = collection.insert_one(metadata)
        else:
            # 如果没有超过限制，直接存储
            result = collection.insert_one(data)

        doc_id = str(result.inserted_id)
        return True, doc_id
    except OperationFailure as e:
        return False, f"Error during insertion: {e}"
    except Exception as e:  # noqa: BLE001
        return False, f"Unexpected error during insertion: {e}"


def get_data_by_id(db_name, collection_name, uuid, client: Optional[MongoClient] = None):
    """
    根据ID获取数据
    
    :param db_name: 数据库名称
    :param collection_name: 集合名称
    :param uuid: 文档ID
    :param client: MongoDB客户端实例（由调用者负责关闭）
    :return: (成功标志, 数据或错误消息)
    """
    try:
        mongo_client = _ensure_client(client)
        collection = _get_collection(mongo_client, db_name, collection_name)
        raw_data = collection.find_one({"_id": uuid})
        if not raw_data:
            return False, "No object found with given uuid."

        if raw_data.get("is_chunked"):
            # 如果是分块存储的文档，合并数据
            data = load_large_document(str(uuid), _get_chunk_collection(mongo_client, db_name, collection_name))
        else:
            # 普通文档，直接使用
            data = raw_data
        return True, data
    except Exception as e:
        return False, f"Error during retrieval: {e}"


def update_data_by_id(db_name, collection_name, uuid, update_data, client: Optional[MongoClient] = None):
    """
    根据ID更新数据
    
    :param db_name: 数据库名称
    :param collection_name: 集合名称
    :param uuid: 文档ID
    :param update_data: 要更新的数据
    :param client: MongoDB客户端实例（由调用者负责关闭）
    :return: (成功标志, 结果或错误消息)
    """
    def store_as_chunks(doc_id: Any, data: dict, chunks_collection):
        doc_id_str = str(doc_id)
        chunks_collection.delete_many({'doc_id': doc_id_str})
        save_large_document(doc_id_str, data, chunks_collection)

    def store_as_whole_doc(doc_id: Any, data: dict, collection, chunks_collection, was_chunked: bool):
        target_id = data.get('_id', doc_id)
        if was_chunked:
            chunks_collection.delete_many({'doc_id': str(target_id)})

        clean_data = dict(data)
        clean_data.pop('is_chunked', None)
        clean_data.pop('__chunked_fields__', None)
        clean_data['_id'] = target_id

        collection.replace_one({'_id': target_id}, clean_data, upsert=True)

    try:
        mongo_client = _ensure_client(client)
        collection = _get_collection(mongo_client, db_name, collection_name)
        chunks_collection = _get_chunk_collection(mongo_client, db_name, collection_name)

        existing_doc = collection.find_one({'_id': uuid})
        if not existing_doc:
            return False, "No object found with given uuid."

        # 获取当前文档完整内容（可能 chunked）
        if existing_doc.get("is_chunked"):
            current_data = dict(load_large_document(str(existing_doc['_id']), chunks_collection))
        else:
            current_data = dict(existing_doc)

        # 合并数据
        current_data.update(update_data)
        current_data['_id'] = existing_doc['_id']
        serialized_size = _measure_bson_size(current_data)

        # 决定存储方式
        if serialized_size > CHUNK_SIZE:
            metadata = _build_metadata_document(current_data)
            store_as_chunks(str(existing_doc['_id']), current_data, chunks_collection)
            collection.replace_one({'_id': existing_doc['_id']}, metadata, upsert=True)
        else:
            store_as_whole_doc(existing_doc['_id'], current_data, collection, chunks_collection, existing_doc.get("is_chunked"))

        return True, "Object updated successfully."
    except Exception as e:
        return False, f"Error during update: {e}"


def delete_data_by_id(db_name, collection_name, uuid, client: Optional[MongoClient] = None):
    """
    根据ID删除数据
    
    :param db_name: 数据库名称
    :param collection_name: 集合名称
    :param uuid: 文档ID
    :param client: MongoDB客户端实例（由调用者负责关闭）
    :return: (成功标志, 结果或错误消息)
    """
    try:
        mongo_client = _ensure_client(client)
        collection = _get_collection(mongo_client, db_name, collection_name)
        chunks_collection = _get_chunk_collection(mongo_client, db_name, collection_name)

        # 查询文档，判断是否分块存储
        existing_doc = collection.find_one({'_id': uuid})
        if not existing_doc:
            return False, "No object found with given uuid."

        if existing_doc.get("is_chunked"):
            # 删除所有相关分块
            chunk_result = chunks_collection.delete_many({'doc_id': str(existing_doc['_id'])})
            if not chunk_result.acknowledged:
                return False, "Failed to delete chunked document segments."

        # 删除主文档
        result = collection.delete_one({'_id': uuid})
        if not result.acknowledged or result.deleted_count == 0:
            return False, "No object found with given uuid."

        return True, "Object deleted successfully."
    except Exception as e:
        return False, f"Error during deletion: {e}"


def find_one_object(db_name, collection_name, *args: Any, client: Optional[MongoClient] = None, **kwargs: Any):
    """
    查找单个对象
    
    :param db_name: 数据库名称
    :param collection_name: 集合名称
    :param client: MongoDB客户端实例（由调用者负责关闭）
    :param args: 查询参数
    :param kwargs: 查询关键字参数
    :return: (成功标志, 数据或错误消息)
    """
    try:
        mongo_client = _ensure_client(client)
        collection = _get_collection(mongo_client, db_name, collection_name)
        chunks_collection = _get_chunk_collection(mongo_client, db_name, collection_name)

        data = collection.find_one(*args, **kwargs)
        if not data:
            return False, "No object found with given query."

        if data.get("is_chunked"):
            # 如果是分块存储，拼接数据
            data = load_large_document(str(data['_id']), chunks_collection)

        return True, data
    except Exception as e:
        return False, f"Error during find_one: {e}"


def find_objects(db_name, collection_name, *args: Any, client: Optional[MongoClient] = None, limit=None, **kwargs: Any):
    """
    查找多个对象
    
    :param db_name: 数据库名称
    :param collection_name: 集合名称
    :param client: MongoDB客户端实例（由调用者负责关闭）
    :param limit: 返回结果数量限制
    :param args: 查询参数
    :param kwargs: 查询关键字参数
    :return: (成功标志, 数据列表或错误消息)
    """
    try:
        mongo_client = _ensure_client(client)
        collection = _get_collection(mongo_client, db_name, collection_name)
        chunks_collection = _get_chunk_collection(mongo_client, db_name, collection_name)

        cursor = collection.find(*args, **kwargs)

        if limit is not None:
            cursor = cursor.limit(limit)

        results = []

        for doc in cursor:
            if doc.get("is_chunked"):
                # 如果是分块存储，拼接数据
                full_doc = load_large_document(str(doc['_id']), chunks_collection)
                results.append(full_doc)
            else:
                results.append(doc)

        return True, results
    except Exception as e:
        return False, f"Error during find: {e}"


def get_all_objects(db_name: str, collection_name: str, client: Optional[MongoClient] = None) -> tuple:
    """
    获取指定数据库和集合中的所有文档。

    :param db_name: 数据库名称
    :param collection_name: 集合名称
    :param client: MongoDB客户端实例（由调用者负责关闭）
    :return: (成功标志, 数据或错误消息)
    """
    try:
        mongo_client = _ensure_client(client)
        collection = _get_collection(mongo_client, db_name, collection_name)
        chunks_collection = _get_chunk_collection(mongo_client, db_name, collection_name)

        cursor = collection.find()  # 无条件查询所有文档
        results = []

        for doc in cursor:
            if doc.get("is_chunked"):
                # 如果是分块存储，拼接数据
                full_doc = load_large_document(str(doc['_id']), chunks_collection)
                results.append(full_doc)
            else:
                results.append(doc)

        return True, results
    except Exception as e:
        return False, f"Error during get_all_objects: {e}"
