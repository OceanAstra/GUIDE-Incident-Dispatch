"""
run_namespace 隔离模块

为每个实验run提供独立的文件命名空间，避免多实验并发时文件冲突。
"""
import threading
from pathlib import Path

DEFAULT_NAMESPACE = "default"
BASE_DIR = Path("/root/autodl-tmp/nie-agent-work/审计日志")

# 线程本地的当前命名空间
_local = threading.local()


def get_current_namespace() -> str:
    """获取当前线程的命名空间，默认为 'default'"""
    return getattr(_local, "namespace", DEFAULT_NAMESPACE)


def set_run_namespace(ns: str):
    """设置当前线程的命名空间"""
    _local.namespace = ns


def get_namespace_path(filename: str, namespace: str = None) -> Path:
    """
    获取命名空间下的文件路径。

    Args:
        filename: 文件名（如 "audit.jsonl"）
        namespace: 命名空间，默认使用当前线程的命名空间
    """
    if namespace is None:
        namespace = get_current_namespace()
    return BASE_DIR / namespace / filename


def ensure_namespace_dir(namespace: str = None):
    """确保命名空间目录存在"""
    if namespace is None:
        namespace = get_current_namespace()
    (BASE_DIR / namespace).mkdir(parents=True, exist_ok=True)
    # 也创建 agent_demo 子目录（audit.py 需要）
    (BASE_DIR / namespace / "agent_demo").mkdir(parents=True, exist_ok=True)


def clean_reset(namespace: str = None):
    """
    删除命名空间下的所有文件（clean reset）。

    Args:
        namespace: 命名空间，默认使用当前线程的命名空间
    """
    import shutil
    if namespace is None:
        namespace = get_current_namespace()
    ns_dir = BASE_DIR / namespace
    if ns_dir.exists():
        shutil.rmtree(ns_dir)
