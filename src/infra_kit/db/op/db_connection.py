import os
from contextlib import contextmanager
from typing import Iterator, Optional, Tuple, Dict, Any

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.server_api import ServerApi

from infra_kit.db.utils.mongoDBConnectionPool import MongoDBConnectionPool

# 加载环境变量
load_dotenv()

# 基础配置
USE_CONNECTION_POOL = os.getenv("USE_CONNECTION_POOL", "True").lower() == "true"
MONGO_USER = os.getenv("MONGO_USER")
MONGO_PASS = os.getenv("MONGO_PASS")
MONGO_HOST = os.getenv("MONGO_HOST", "localhost")
MONGO_PORT = int(os.getenv("MONGO_PORT", 27017))
MONGO_AUTH_SOURCE = os.getenv("MONGO_AUTH_SOURCE") or None
MONGO_MODE = os.getenv("MONGO_MODE", "local").strip().lower()
MONGO_URI = os.getenv("MONGO_URI")
MONGO_ATLAS_URI = os.getenv("MONGO_ATLAS_URI")
_raw_server_api_version = os.getenv("MONGO_SERVER_API_VERSION")
if _raw_server_api_version and _raw_server_api_version.strip().lower() != "none":
    MONGO_SERVER_API_VERSION: Optional[str] = _raw_server_api_version.strip()
else:
    MONGO_SERVER_API_VERSION = None
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "")
if not MONGO_DB_NAME:
    raise ValueError("MONGO_DB_NAME 未配置，请在环境变量或 .env 中提供数据库名称。")


def _parse_optional_int(env_name: str) -> Optional[int]:
    value = os.getenv(env_name)
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"Environment variable {env_name} must be an integer") from exc


MONGO_MIN_POOL_SIZE = _parse_optional_int("MONGO_MIN_POOL_SIZE")
MONGO_MAX_IDLE_TIME_MS = _parse_optional_int("MONGO_MAX_IDLE_TIME_MS")
MONGO_WAIT_QUEUE_TIMEOUT_MS = _parse_optional_int("MONGO_WAIT_QUEUE_TIMEOUT_MS")

# 连接池默认上限
default_max_connections = 15  # 针对2vCPU 2GB服务器优化
MAX_CONNECTIONS = int(os.getenv("MONGO_MAX_CONNECTIONS", default_max_connections))


def _resolve_connection_uri() -> Optional[str]:
    if MONGO_URI:
        return MONGO_URI
    if MONGO_MODE == "atlas":
        return MONGO_ATLAS_URI
    return None


def _build_client_pool_kwargs() -> Dict[str, Any]:
    connection_uri = _resolve_connection_uri()
    if MONGO_MODE == "atlas" and not connection_uri:
        raise ValueError("MONGO_MODE=atlas 但未配置 MONGO_ATLAS_URI 或 MONGO_URI")

    kwargs: Dict[str, Any] = {
        'max_connections': MAX_CONNECTIONS,
    }
    if MONGO_MIN_POOL_SIZE is not None:
        kwargs['min_pool_size'] = MONGO_MIN_POOL_SIZE
    if MONGO_MAX_IDLE_TIME_MS is not None:
        kwargs['max_idle_time_ms'] = MONGO_MAX_IDLE_TIME_MS
    if MONGO_WAIT_QUEUE_TIMEOUT_MS is not None:
        kwargs['wait_queue_timeout_ms'] = MONGO_WAIT_QUEUE_TIMEOUT_MS

    if connection_uri:
        kwargs['uri'] = connection_uri
        if MONGO_SERVER_API_VERSION:
            kwargs['server_api_version'] = MONGO_SERVER_API_VERSION
    else:
        kwargs['host'] = MONGO_HOST
        kwargs['port'] = MONGO_PORT
        if MONGO_USER:
            kwargs['username'] = MONGO_USER
        if MONGO_PASS:
            kwargs['password'] = MONGO_PASS
        if MONGO_AUTH_SOURCE:
            kwargs['auth_source'] = MONGO_AUTH_SOURCE

    return kwargs


def _build_direct_client_config() -> Tuple[Optional[str], Dict[str, Any]]:
    connection_uri = _resolve_connection_uri()
    if MONGO_MODE == "atlas" and not connection_uri:
        raise ValueError("MONGO_MODE=atlas 但未配置 MONGO_ATLAS_URI 或 MONGO_URI")

    kwargs: Dict[str, Any] = {}
    if MONGO_MIN_POOL_SIZE is not None:
        kwargs['minPoolSize'] = MONGO_MIN_POOL_SIZE
    if MONGO_MAX_IDLE_TIME_MS is not None:
        kwargs['maxIdleTimeMS'] = MONGO_MAX_IDLE_TIME_MS
    if MONGO_WAIT_QUEUE_TIMEOUT_MS is not None:
        kwargs['waitQueueTimeoutMS'] = MONGO_WAIT_QUEUE_TIMEOUT_MS
    if MONGO_SERVER_API_VERSION:
        kwargs['server_api'] = ServerApi(MONGO_SERVER_API_VERSION)

    if not connection_uri:
        if MONGO_AUTH_SOURCE:
            kwargs['authSource'] = MONGO_AUTH_SOURCE
        if MONGO_USER:
            kwargs['username'] = MONGO_USER
        if MONGO_PASS:
            kwargs['password'] = MONGO_PASS

    return connection_uri, kwargs


_db_pool: Optional[MongoDBConnectionPool] = None
_direct_client_config: Optional[Tuple[Optional[str], Dict[str, Any]]] = None

if USE_CONNECTION_POOL:
    pool_kwargs = _build_client_pool_kwargs()
    _db_pool = MongoDBConnectionPool(**pool_kwargs)
else:
    _direct_client_config = _build_direct_client_config()


def _create_direct_client() -> MongoClient:
    if not _direct_client_config:
        raise RuntimeError("Direct client configuration is missing")

    uri, client_kwargs = _direct_client_config
    if uri:
        return MongoClient(uri, **client_kwargs)
    return MongoClient(host=MONGO_HOST, port=MONGO_PORT, **client_kwargs)


def get_db_client() -> MongoClient:
    if USE_CONNECTION_POOL:
        if not _db_pool:
            raise RuntimeError("MongoDB connection pool is not initialized")
        error, conn = _db_pool.get_connection()
        if error:
            raise Exception(f"Failed to get connection from pool: {error}")
        return conn
    return _create_direct_client()


def release_db_client(client: MongoClient) -> None:
    if client and not USE_CONNECTION_POOL:
        client.close()


@contextmanager
def mongo_client() -> Iterator[MongoClient]:
    client = get_db_client()
    try:
        yield client
    finally:
        release_db_client(client)


__all__ = [
    "USE_CONNECTION_POOL",
    "get_db_client",
    "release_db_client",
    "mongo_client",
    "MONGO_DB_NAME",
]
