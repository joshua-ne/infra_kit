import traceback
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple, Type, Union

from pymongo.errors import PyMongoError, ServerSelectionTimeoutError
from pydantic import BaseModel, Field

from infra_kit.db.op.db_connection import (
    MONGO_DB_NAME,
    get_db_client,
    release_db_client,
)
from infra_kit.db.utils.mongodb import (
    delete_data_by_id,
    find_objects,
    find_one_object as _find_one_raw,
    get_all_objects as _get_all_raw,
    get_data_by_id,
    insert_data,
    update_data_by_id,
)


class DBErrorCode(str, Enum):
    VALIDATION_ERROR = "validation_error"
    NOT_FOUND = "not_found"
    CONNECTION_ERROR = "connection_error"
    OPERATION_ERROR = "operation_error"
    UNKNOWN_ERROR = "unknown_error"


class SomethingWrong(BaseModel):
    title: str = Field("错误", description="错误描述")
    info: str = Field("", description="错误的补充说明")
    exception: str = Field("", description="异常信息")
    traceback: str = Field("", description="Traceback信息")
    fatal: bool = Field(True, description="严重程度，是否fatal级别; 这里的fatal是指对parent task 的影响程度")
    code: DBErrorCode = Field(DBErrorCode.UNKNOWN_ERROR, description="错误类型标识")
    details: Optional[Dict[str, Any]] = Field(default=None, description="额外上下文信息")

    def __init__(
        self,
        *,
        title: str = "错误",
        info: str = "",
        exception: str = "",
        traceback: str = "",
        fatal: bool = True,
        code: DBErrorCode = DBErrorCode.UNKNOWN_ERROR,
        details: Optional[Dict[str, Any]] = None,
        **data: Any,
    ) -> None:
        super().__init__(**data)
        self.title = title
        self.info = info
        self.exception = exception
        self.traceback = traceback
        self.fatal = fatal
        self.code = code
        self.details = details


def _build_sw_from_message(
    operation: str,
    message: Any,
    *,
    fatal: bool = True,
    details: Optional[Dict[str, Any]] = None,
) -> SomethingWrong:
    message_str = str(message) if message is not None else ""
    lowered = message_str.lower()

    if any(keyword in lowered for keyword in ("no object found", "not found")):
        return SomethingWrong(
            title=f"{operation}未找到数据",
            info=message_str,
            code=DBErrorCode.NOT_FOUND,
            fatal=False,
            details=details,
        )

    if any(keyword in lowered for keyword in ("no database client", "failed to get connection", "server selection")):
        return SomethingWrong(
            title=f"{operation}数据库连接失败",
            info=message_str,
            code=DBErrorCode.CONNECTION_ERROR,
            details=details,
        )

    return SomethingWrong(
        title=f"{operation}失败",
        info=message_str,
        code=DBErrorCode.OPERATION_ERROR,
        fatal=fatal,
        details=details,
    )


def _build_sw_from_exception(
    operation: str,
    exc: Exception,
    *,
    details: Optional[Dict[str, Any]] = None,
) -> SomethingWrong:
    if isinstance(exc, ServerSelectionTimeoutError):
        code = DBErrorCode.CONNECTION_ERROR
    elif isinstance(exc, PyMongoError):
        code = DBErrorCode.OPERATION_ERROR
    else:
        code = DBErrorCode.UNKNOWN_ERROR

    return SomethingWrong(
        title=f"{operation}异常",
        exception=str(exc),
        traceback=traceback.format_exc(),
        code=code,
        details=details,
    )


def _get_object_from_res(
    res: Optional[Dict[str, Any]],
    obj_class: Type[BaseModel],
) -> Tuple[Optional[SomethingWrong], Optional[BaseModel]]:
    if res is None:
        return (
            SomethingWrong(
                title="对象不存在",
                info="数据库返回空结果。",
                code=DBErrorCode.NOT_FOUND,
                fatal=False,
            ),
            None,
        )

    try:
        return None, obj_class.model_validate(res)
    except Exception as exc:  # noqa: BLE001
        return (
            SomethingWrong(
                title="转换数据库对象失败",
                exception=str(exc),
                traceback=traceback.format_exc(),
                code=DBErrorCode.VALIDATION_ERROR,
                details={"model": obj_class.__name__},
            ),
            None,
        )


# 增：插入对象到指定集合
def insert_object(
    obj: BaseModel,
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[str]]:
    operation = "插入对象到数据库"
    client = None
    try:
        obj_id = getattr(obj, "id", None)
        if not obj_id:
            return (
                SomethingWrong(
                    title=f"{operation}失败",
                    info="对象缺少 id 字段",
                    code=DBErrorCode.VALIDATION_ERROR,
                    fatal=False,
                ),
                None,
            )

        obj_dict = obj.model_dump()
        obj_dict['_id'] = obj_id  # 假设 Pydantic 类中有 'id' 字段作为唯一标识

        client = get_db_client()
        ok, res = insert_data(db_name, collection_name, obj_dict, client=client)
        if not ok:
            return _build_sw_from_message(operation, res), None

        return None, res
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc), None
    finally:
        release_db_client(client)


# 查：根据 ID 获取对象
def get_object_by_id(
    object_id: str,
    obj_class: Type[BaseModel],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[BaseModel]]:
    operation = "根据ID查询对象"
    client = None
    try:
        client = get_db_client()
        ok, res = get_data_by_id(db_name, collection_name, object_id, client=client)
        if not ok:
            return _build_sw_from_message(operation, res, details={"object_id": object_id}), None

        return _get_object_from_res(res, obj_class)
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"object_id": object_id}), None
    finally:
        release_db_client(client)


def get_objects_by_conditions(
    conditions: Dict[str, Any],
    obj_class: Type[BaseModel],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
    limit: int = 0,
    show_hidden: bool = False,
) -> Tuple[Optional[SomethingWrong], Optional[List[BaseModel]]]:
    operation = "根据条件查询对象"
    client = None
    try:
        client = get_db_client()

        query_limit = limit if limit > 0 else 0
        query_conditions = dict(conditions)
        if not show_hidden and collection_name == "books":
            query_conditions['hidden'] = False

        ok, res = find_objects(
            db_name,
            collection_name,
            query_conditions,
            client=client,
            limit=query_limit,
        )
        if not ok:
            return _build_sw_from_message(operation, res, details={"conditions": query_conditions}), None

        objects: List[BaseModel] = []
        for raw_obj in res:
            sw, obj = _get_object_from_res(raw_obj, obj_class)
            if sw:
                return sw, None
            objects.append(obj)

        return None, objects
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"conditions": conditions}), None
    finally:
        release_db_client(client)


# 更新：根据对象ID更新指定集合中的对象
def update_object(
    object_id: str,
    obj: BaseModel,
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
    *,
    partial: bool = False,
) -> Tuple[Optional[SomethingWrong], Optional[str]]:
    operation = "更新对象到数据库"
    client = None
    try:
        client = get_db_client()

        dump_kwargs: Dict[str, Any] = {}
        if partial:
            dump_kwargs["exclude_unset"] = True

        obj_dict = obj.model_dump(**dump_kwargs)
        obj_dict.pop('_id', None)
        if not obj_dict:
            return (
                SomethingWrong(
                    title=f"{operation}失败",
                    info="未提供需要更新的字段",
                    code=DBErrorCode.VALIDATION_ERROR,
                    fatal=False,
                    details={"object_id": object_id},
                ),
                None,
            )

        ok, res = update_data_by_id(
            db_name,
            collection_name,
            object_id,
            obj_dict,
            client=client,
        )
        if not ok:
            return _build_sw_from_message(operation, res, details={"object_id": object_id}), None

        return None, res
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"object_id": object_id}), None
    finally:
        release_db_client(client)


def delete_object(
    object_id: str,
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[str]]:
    operation = "删除对象"
    client = None
    try:
        client = get_db_client()
        ok, res = delete_data_by_id(db_name, collection_name, object_id, client=client)
        if not ok:
            return _build_sw_from_message(operation, res, details={"object_id": object_id}), None

        return None, res
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"object_id": object_id}), None
    finally:
        release_db_client(client)


def get_one_object_by_conditions(
    conditions: Dict[str, Any],
    obj_class: Type[BaseModel],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[BaseModel]]:
    operation = "根据条件查询单个对象"
    client = None
    try:
        client = get_db_client()
        ok, res = _find_one_raw(db_name, collection_name, conditions, client=client)
        if not ok:
            sw = _build_sw_from_message(operation, res, details={"conditions": conditions})
            if sw.code == DBErrorCode.NOT_FOUND:
                return sw, None
            return sw, None

        return _get_object_from_res(res, obj_class)
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"conditions": conditions}), None
    finally:
        release_db_client(client)


def get_all_objects(
    obj_class: Type[BaseModel],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[List[BaseModel]]]:
    operation = "获取全部对象"
    client = None
    try:
        client = get_db_client()
        ok, res = _get_all_raw(db_name, collection_name, client=client)
        if not ok:
            return _build_sw_from_message(operation, res), None

        objects: List[BaseModel] = []
        for raw_obj in res:
            sw, obj = _get_object_from_res(raw_obj, obj_class)
            if sw:
                return sw, None
            objects.append(obj)

        return None, objects
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc), None
    finally:
        release_db_client(client)


def count_objects(
    conditions: Optional[Dict[str, Any]],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[int]]:
    operation = "统计对象数量"
    client = None
    try:
        client = get_db_client()
        db = getattr(client, db_name)
        collection = getattr(db, collection_name)
        count = collection.count_documents(conditions or {})
        return None, count
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"conditions": conditions}), None
    finally:
        release_db_client(client)


def aggregate_objects(
    pipeline: Sequence[Dict[str, Any]],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
    obj_class: Optional[Type[BaseModel]] = None,
    allow_disk_use: bool = False,
) -> Tuple[Optional[SomethingWrong], Optional[List[Union[BaseModel, Dict[str, Any]]]]]:
    operation = "聚合查询对象"
    client = None
    try:
        client = get_db_client()
        db = getattr(client, db_name)
        collection = getattr(db, collection_name)
        cursor = collection.aggregate(pipeline, allowDiskUse=allow_disk_use)
        results: List[Dict[str, Any]] = list(cursor)

        if obj_class is None:
            return None, results

        objects: List[BaseModel] = []
        for raw_obj in results:
            sw, obj = _get_object_from_res(raw_obj, obj_class)
            if sw:
                return sw, None
            objects.append(obj)

        return None, objects
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"pipeline": pipeline}), None
    finally:
        release_db_client(client)


def object_exists(
    conditions: Dict[str, Any],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[bool]]:
    operation = "判断对象是否存在"
    client = None
    try:
        client = get_db_client()
        ok, res = _find_one_raw(db_name, collection_name, conditions, client=client)
        if not ok:
            sw = _build_sw_from_message(operation, res, details={"conditions": conditions})
            if sw.code == DBErrorCode.NOT_FOUND:
                return None, False
            return sw, None

        return None, True
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"conditions": conditions}), None
    finally:
        release_db_client(client)


def delete_objects_by_conditions(
    conditions: Dict[str, Any],
    collection_name: str,
    db_name: str = MONGO_DB_NAME,
) -> Tuple[Optional[SomethingWrong], Optional[int]]:
    operation = "根据条件删除对象"
    client = None
    try:
        client = get_db_client()
        ok, res = find_objects(db_name, collection_name, conditions, client=client)
        if not ok:
            return _build_sw_from_message(operation, res, details={"conditions": conditions}), None

        if not res:
            return (
                SomethingWrong(
                    title=f"{operation}未找到数据",
                    info="没有符合条件的对象。",
                    code=DBErrorCode.NOT_FOUND,
                    fatal=False,
                    details={"conditions": conditions},
                ),
                0,
            )

        deleted = 0
        for raw_obj in res:
            doc_id = raw_obj.get('_id')
            if doc_id is None:
                continue
            ok_del, del_res = delete_data_by_id(db_name, collection_name, doc_id, client=client)
            if not ok_del:
                return _build_sw_from_message(
                    operation,
                    del_res,
                    details={"conditions": conditions, "failed_id": doc_id},
                ), None
            deleted += 1

        return None, deleted
    except Exception as exc:  # noqa: BLE001
        return _build_sw_from_exception(operation, exc, details={"conditions": conditions}), None
    finally:
        release_db_client(client)
