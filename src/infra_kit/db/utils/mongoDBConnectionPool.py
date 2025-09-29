import traceback
from typing import Union, Tuple, Any, Optional

from pymongo import MongoClient
from pymongo.errors import PyMongoError
from pymongo.server_api import ServerApi


class MongoDBConnectionPool:
    def __init__(
            self,
            host='localhost',
            port=27017,
            username=None,
            password=None,
            max_connections=20,
            auth_source='admin',
            min_pool_size=5,
            max_idle_time_ms=60000,
            wait_queue_timeout_ms=10000,
            uri: Optional[str] = None,
            server_api_version: Optional[str] = None,
            **kwargs
    ):
        """
        初始化MongoDB连接池
        
        :param host: MongoDB服务器地址
        :param port: MongoDB服务器端口
        :param username: MongoDB数据库用户名
        :param password: MongoDB数据库密码
        :param max_connections: 连接池允许的最大连接数
            建议设置：
            1. 小型应用（并发用户<50）：10-20
            2. 中型应用（并发用户50-200）：20-50
            3. 大型应用（并发用户>200）：50-100
            注意：不要超过MongoDB服务器的maxConnections限制（默认100）
        :param auth_source: 默认认证数据库，可为None（不传递该参数）
        :param min_pool_size: 最小连接数（None 表示沿用Mongo默认配置）
        :param max_idle_time_ms: 连接最大空闲时间（毫秒，None 表示无限）
        :param wait_queue_timeout_ms: 等待连接超时（毫秒，None 表示无限）
        :param uri: 完整的 MongoDB 连接字符串，优先级高于 host/port 组合
        :param server_api_version: Atlas Server API 版本，配置后将以 ServerApi 方式建立连接
        :param kwargs: 传递给MongoClient的其他参数
        """
        self.client: Optional[MongoClient] = None

        try:
            # MongoDB的MongoClient本身就支持连接池
            # maxPoolSize参数控制连接池大小
            # minPoolSize参数设置最小连接数，默认为0
            # maxIdleTimeMS参数设置连接最大空闲时间，默认为None（无限）
            client_kwargs = {
                'maxPoolSize': max_connections,
                **kwargs
            }

            if min_pool_size is not None:
                client_kwargs['minPoolSize'] = min_pool_size
            if max_idle_time_ms is not None:
                client_kwargs['maxIdleTimeMS'] = max_idle_time_ms
            if wait_queue_timeout_ms is not None:
                client_kwargs['waitQueueTimeoutMS'] = wait_queue_timeout_ms
            if server_api_version:
                client_kwargs['server_api'] = ServerApi(server_api_version)

            if uri:
                self.client = MongoClient(uri, **client_kwargs)
            else:
                host_kwargs = {
                    'host': host,
                    'port': port,
                    **client_kwargs
                }
                if username is not None:
                    host_kwargs['username'] = username
                if password is not None:
                    host_kwargs['password'] = password
                if auth_source:
                    host_kwargs['authSource'] = auth_source
                self.client = MongoClient(**host_kwargs)
            # 测试连接
            self.client.admin.command('ping')
        except PyMongoError as e:
            print(f"创建连接池失败: {str(e)} - {traceback.format_exc()}")
            raise

    def get_connection(self) -> Tuple[Union[None, str], Any]:
        """
        从连接池中获取一个MongoDB连接
        :return: (错误信息, MongoClient实例)
        """
        try:
            # 直接返回client实例，MongoDB的MongoClient会自动管理连接池
            return None, self.client
        except PyMongoError as e:
            error_info = f"DB_Pool: 从pool获取连接失败\nException: {str(e)}\nTraceback: {traceback.format_exc()}"
            return error_info, None

    def close(self):
        """
        关闭连接池
        """
        try:
            if self.client:
                self.client.close()
        except Exception as e:
            print(f"Failed to close connection pool: {e}")

    def __del__(self):
        """
        析构函数，确保连接池被正确关闭
        """
        self.close()

    def insert_document(self, db_name, collection_name, document):
        """
        插入一个文档到指定的数据库和集合中
        """
        error, client = self.get_connection()
        if error:
            raise PyMongoError(error)

        try:
            db = client[db_name]
            collection = db[collection_name]
            result = collection.insert_one(document)
            return result.inserted_id
        except PyMongoError as e:
            print(f"Failed to insert document: {e}")
            raise

    def update_document(self, db_name, collection_name, query, update_values):
        """
        更新指定数据库和集合中的文档
        """
        error, client = self.get_connection()
        if error:
            raise PyMongoError(error)

        try:
            db = client[db_name]
            collection = db[collection_name]
            result = collection.update_one(query, {'$set': update_values})
            return result.modified_count
        except PyMongoError as e:
            print(f"Failed to update document: {e}")
            raise

    def retrieve_documents(self, db_name, collection_name, query):
        """
        从指定数据库和集合中检索文档
        """
        error, client = self.get_connection()
        if error:
            raise PyMongoError(error)

        try:
            db = client[db_name]
            collection = db[collection_name]
            documents = list(collection.find(query))
            return documents
        except PyMongoError as e:
            print(f"Failed to retrieve documents: {e}")
            raise


# 使用示例
if __name__ == "__main__":
    pass
