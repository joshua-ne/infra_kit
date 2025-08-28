import os
import traceback
from typing import Union, List, Tuple, Type, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from pymongo import MongoClient
from db.utils.mongoDBConnectionPool import MongoDBConnectionPool

from db.utils.mongodb import insert_data, get_data_by_id, find_objects, update_data_by_id, delete_data_by_id

# 加载 .env 文件
load_dotenv()

# Database connection configuration
USE_CONNECTION_POOL = os.getenv("USE_CONNECTION_POOL", "True").lower() == "true"
MONGO_USER = os.getenv("MONGO_USER")
MONGO_PASS = os.getenv("MONGO_PASS")
MONGO_HOST = os.getenv("MONGO_HOST", "localhost")
MONGO_PORT = int(os.getenv("MONGO_PORT", 27017))

# 连接池配置
# 根据应用规模选择合适的连接数：
# - 小型应用（并发用户<50）：10-20
# - 中型应用（并发用户50-200）：20-50
# - 大型应用（并发用户>200）：50-100
MAX_CONNECTIONS = 15  # 针对2vCPU 2GB服务器优化：减少连接数

# Initialize connection pool or client
if USE_CONNECTION_POOL:
    db_pool = MongoDBConnectionPool(
        host=MONGO_HOST,
        port=MONGO_PORT,
        username=MONGO_USER,
        password=MONGO_PASS,
        max_connections=MAX_CONNECTIONS
    )
    client = None
else:
    db_pool = None
    client = MongoClient(f'mongodb://{MONGO_USER}:{MONGO_PASS}@{MONGO_HOST}:{MONGO_PORT}/')


def get_db_client():
    """Get a database client based on configuration"""
    if USE_CONNECTION_POOL:
        error, conn = db_pool.get_connection()
        if error:
            raise Exception(f"Failed to get connection from pool: {error}")
        return conn
    return client


class SomethingWrong(BaseModel):
    title: Optional[str] = Field("错误", description="错误描述")
    info: Optional[str] = Field("", description="错误描述")
    exception: Optional[str] = Field("", description="Exception")
    traceback: Optional[str] = Field("", description="Traceback信息")
    fatal: Optional[bool] = Field(True, description="严重程度，是否fatal级别; 这里的fatal是指对parent task 的影响程度")

    def __init__(self, title="错误", info="", exception="", traceback="", fatal=True, **data):
        super().__init__(**data)
        self.title = title
        self.info = info
        self.exception = exception
        self.traceback = traceback
        self.fatal = fatal


# 辅助方法：将 MongoDB 的返回结果转换为对象
def _get_object_from_res(res, obj_class: Type[BaseModel]) -> Tuple[Union[None, SomethingWrong], Union[BaseModel, None]]:
    try:
        # 直接用 Pydantic 的 parse_obj 来创建对象
        return None, obj_class.parse_obj(res)
    except Exception as e:
        return SomethingWrong(title="_get_object_from_res 出错", exception=str(e),
                              traceback=traceback.format_exc()), None


# 增：插入对象到指定集合
def insert_object(obj: BaseModel, collection_name: str, db_name: str = "reading_club") -> Tuple[
    Union[None, SomethingWrong], Union[str, None]]:
    client = None
    try:
        obj_dict = obj.dict()  # Pydantic 对象转为字典
        obj_dict['_id'] = obj.id  # 假设 Pydantic 类中有 'id' 字段作为唯一标识

        # 获取数据库客户端
        client = get_db_client()

        # 插入主表数据
        ok, res = insert_data(db_name, collection_name, obj_dict, client=client)
        if not ok:
            return SomethingWrong(title=f"插入对象到数据库失败: {res}"), None

        return None, res
    except Exception as e:
        return SomethingWrong(title=f"插入对象到数据库失败", exception=str(e), traceback=traceback.format_exc()), None
    finally:
        if client and not USE_CONNECTION_POOL:
            client.close()


# 查：根据 ID 获取对象
def get_object_by_id(object_id: str, obj_class: Type[BaseModel], collection_name: str, db_name: str = "reading_club"
                     ) -> Tuple[Union[None, SomethingWrong], Union[BaseModel, None]]:
    client = None
    try:
        # 获取数据库客户端
        client = get_db_client()

        # 从 MongoDB 获取数据
        ok, res = get_data_by_id(db_name, collection_name, object_id, client=client)
        if not ok:
            return SomethingWrong(title=f"查询数据库失败: {res}"), None

        # 转换为 Pydantic 对象
        sw, obj = _get_object_from_res(res, obj_class)
        if sw:
            return sw, None

        return None, obj
    except Exception as e:
        return SomethingWrong(title=f"查询数据库时出错", exception=str(e), traceback=traceback.format_exc()), None
    finally:
        if client and not USE_CONNECTION_POOL:
            client.close()


def get_objects_by_conditions(
        conditions: dict,
        obj_class: Type[BaseModel],
        collection_name: str,
        db_name: str = "reading_club",
        limit: int = 0,
        show_hidden: bool = False
) -> Tuple[Union[None, SomethingWrong], Union[List[BaseModel], None]]:
    client = None
    try:
        # 获取数据库客户端
        client = get_db_client()

        # 如果 limit 大于 0，表示需要限制返回的数量
        query_limit = limit if limit > 0 else 0

        if not show_hidden and collection_name == "books":
            conditions['hidden'] = False

        # 查询符合条件的对象
        ok, res = find_objects(db_name, collection_name, conditions, client=client, limit=query_limit)
        if not ok:
            return SomethingWrong(title=f"根据条件查询对象失败: {res}"), None

        # 转换为 Pydantic 对象列表
        objects = []
        for raw_obj in res:
            sw, obj = _get_object_from_res(raw_obj, obj_class)
            if sw:
                return sw, None
            objects.append(obj)

        return None, objects
    except Exception as e:
        return SomethingWrong(title=f"根据条件查询对象时出错", exception=str(e), traceback=traceback.format_exc()), None
    finally:
        if client and not USE_CONNECTION_POOL:
            client.close()


# 更新：根据对象ID更新指定集合中的对象
def update_object(
        object_id: str,  # 更新对象的 ID
        obj: BaseModel,  # 更新的 Pydantic 对象
        collection_name: str,  # 集合名称
        db_name: str = "reading_club"  # 数据库名称
) -> Tuple[Union[None, SomethingWrong], Union[str, None]]:
    client = None
    try:
        # 获取数据库客户端
        client = get_db_client()

        # 将对象转换为字典形式
        obj_dict = obj.dict()  # exclude_unset=True 忽略没有修改的字段
        if '_id' in obj_dict:
            del obj_dict['_id']  # 删除 '_id' 字段，MongoDB 会自动处理此字段

        # 使用现有的 update_data_by_id 函数进行更新
        ok, res = update_data_by_id(db_name, collection_name, object_id, obj_dict, client=client)
        if not ok:
            return SomethingWrong(title=f"更新对象到数据库失败: {res}"), None

        return None, res
    except Exception as e:
        return SomethingWrong(title=f"更新对象到数据库时出错", exception=str(e), traceback=traceback.format_exc()), None
    finally:
        if client and not USE_CONNECTION_POOL:
            client.close()


def delete_object(
        object_id: str,
        collection_name: str,
        db_name: str = "reading_club"
) -> Tuple[Union[None, SomethingWrong], Union[str, None]]:
    client = None
    try:
        # 获取数据库客户端
        client = get_db_client()

        # 调用 delete_data_by_id 删除指定 ID 的对象
        ok, res = delete_data_by_id(db_name, collection_name, object_id, client=client)
        if not ok:
            return SomethingWrong(title=f"删除对象失败: {res}"), None

        return None, res
    except Exception as e:
        return SomethingWrong(title=f"删除对象时出错", exception=str(e), traceback=traceback.format_exc()), None
    finally:
        if client and not USE_CONNECTION_POOL:
            client.close()
