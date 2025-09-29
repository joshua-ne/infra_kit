import ast
import inspect
import logging
import os
import threading
from pathlib import Path
from typing import Callable, Optional
from logging.handlers import RotatingFileHandler

from icecream import ic

current_dir = Path(__file__).resolve().parent
project_dir = Path(
    os.getenv("INFRA_KIT_PROJECT_DIR") or os.getenv("PROJECT_DIR") or Path.cwd()
).resolve()

env_log_dir = os.getenv('LOG_DIR')
if env_log_dir:
    log_dir = Path(env_log_dir).expanduser().resolve()
else:
    log_dir = project_dir / 'logs'
log_dir.mkdir(parents=True, exist_ok=True)

loggers = {}
preset_loggers = ['default']


def _load_env_preset_loggers() -> list[str]:
    raw_value = os.getenv('PRESET_LOGGERS')
    if not raw_value:
        return []

    parsed: list[str]
    try:
        maybe_values = ast.literal_eval(raw_value)
    except (ValueError, SyntaxError):
        parsed = [item.strip() for item in raw_value.split(',') if item.strip()]
    else:
        if isinstance(maybe_values, (list, tuple)):
            parsed = [str(item) for item in maybe_values if isinstance(item, (str, bytes))]
        elif isinstance(maybe_values, (str, bytes)):
            parsed = [str(maybe_values)]
        else:
            parsed = []

    return [name for name in parsed if name and name != 'default']


for extra_logger in _load_env_preset_loggers():
    if extra_logger not in preset_loggers:
        preset_loggers.append(extra_logger)
_custom_logger_resolver: Optional[Callable[[str], logging.Logger]] = None


def setup_one_logger(logger_name, sub_folders=None, log_level=logging.DEBUG):
    """
    asctime: 日志事件的时间。默认格式为"2003-07-08 16:49:45,896"（逗号后的数字是毫秒）。你可以通过给 Formatter 的构造函数传递 datefmt 参数来自定义时间格式。
    name: 使用该 Logger 的名称。
    levelname: 文本形式的日志级别（'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'）。
    message: 日志消息，通过 LogRecord 的 getMessage() 方法计算得到。
    filename: 调用日志函数的源文件的文件名。
    pathname: 调用日志函数的源文件的完整路径名。
    module: 调用日志函数的模块名。它是 pathname 的文件名部分，去掉扩展名。
    funcName: 调用日志函数的函数名。
    lineno: 发生日志调用的源代码行号。
    thread: 调用日志函数的线程ID。
    threadName: 调用日志函数的线程名。
    process: 调用日志函数的进程ID。
    processName: 调用日志函数的进程名。
    :param sub_folders:
    :param log_level:
    :param logger_name:
    :return:
    """
    if sub_folders:
        log_path = log_dir.joinpath(*sub_folders, f"{logger_name}.log")
    else:
        log_path = log_dir / f"{logger_name}.log"

    directory = log_path.parent
    if not directory.exists():
        directory.mkdir(parents=True, exist_ok=True)

    new_logger = logging.getLogger(logger_name)
    fh = RotatingFileHandler(log_path, maxBytes=20 * 1024 * 1024, backupCount=200)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    fh.setFormatter(formatter)
    new_logger.addHandler(fh)
    new_logger.setLevel(log_level)
    loggers[logger_name] = new_logger
    return new_logger


def configure_logger_resolver(resolver: Optional[Callable[[str], logging.Logger]]) -> None:
    """Allow host applications to override the logger resolution logic."""
    global _custom_logger_resolver
    _custom_logger_resolver = resolver


def default_logger_resolver(logger_name: str) -> logging.Logger:
    cur_thread_name = threading.current_thread().name
    if ('executor' not in cur_thread_name and
            ("book_process_task" in cur_thread_name)):
        task_type, task_id = cur_thread_name.split('@')
        cur_logger_name = f"{task_id}_{logger_name}"
        if cur_logger_name not in loggers:
            setup_one_logger(cur_logger_name, sub_folders=[task_type])
        return loggers[cur_logger_name]

    main_thread_name = threading.main_thread().name
    if main_thread_name in loggers:
        return loggers[main_thread_name]
    return loggers['default']


def get_logger(logger_name) -> logging.Logger:
    if _custom_logger_resolver is not None:
        return _custom_logger_resolver(logger_name)
    return default_logger_resolver(logger_name)


# 初始化预设的日志记录器
for logger_name in preset_loggers:
    setup_one_logger(logger_name)


def get_caller_info(level: int = 2):
    caller = inspect.stack()[level]
    filename = caller.filename
    lineno = caller.lineno
    funcname = caller.function
    caller_info = f'{filename}:{lineno}:{funcname}'
    return caller_info


def log_info(msg, logger_name="default"):
    ic(msg)
    cur_logger = get_logger(logger_name)
    cur_logger.info(msg, extra={'caller': get_caller_info()})


def log_error(msg, logger_name="default"):
    ic(msg)
    cur_logger = get_logger(logger_name)
    cur_logger.error(msg, extra={'caller': get_caller_info()})


def log_debug(msg, logger_name="default"):
    ic(msg)
    cur_logger = get_logger(logger_name)
    cur_logger.debug(msg, extra={'caller': get_caller_info()})
