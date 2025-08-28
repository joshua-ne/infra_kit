import traceback
from typing import Union, Tuple, Any

from pymongo import MongoClient
from pymongo.errors import PyMongoError


class MongoDBConnectionPool:
    def __init__(self, host='localhost', port=27017, username=None, password=None, max_connections=20, **kwargs):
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
        :param kwargs: 传递给MongoClient的其他参数
        """
        try:
            # MongoDB的MongoClient本身就支持连接池
            # maxPoolSize参数控制连接池大小
            # minPoolSize参数设置最小连接数，默认为0
            # maxIdleTimeMS参数设置连接最大空闲时间，默认为None（无限）
            self.client = MongoClient(
                host=host,
                port=port,
                username=username,
                password=password,
                authSource='admin',  # 默认情况下，MongoDB的身份验证数据库是'admin'
                maxPoolSize=max_connections,
                minPoolSize=5,  # 保持最小5个连接
                maxIdleTimeMS=60000,  # 空闲连接1分钟后关闭
                waitQueueTimeoutMS=10000,  # 等待连接超时时间10秒
                **kwargs
            )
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
        try:
            with self.get_connection() as client:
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
        try:
            with self.get_connection() as client:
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
        try:
            with self.get_connection() as client:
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
