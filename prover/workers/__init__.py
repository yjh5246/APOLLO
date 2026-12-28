"""集中导出证明搜索、生成、提示修复和任务调度工作进程。"""

from importlib import import_module


_EXPORTS = {
    "DataLoader": (".data_loader", "DataLoader"),
    "JsonlDataLoader": (".data_loader", "JsonlDataLoader"),
    "Scheduler": (".scheduler", "Scheduler"),
    "ProcessScheduler": (".scheduler", "ProcessScheduler"),
    "AnalyzeProcess": (".batch_hint_fix", "AnalyzeProcess"),
    "SearchProcess": (".search", "SearchProcess"),
    "GeneratorProcess": (".generator", "GeneratorProcess"),
}


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = _EXPORTS[name]
    value = getattr(import_module(module_name, __name__), attribute_name)
    globals()[name] = value
    return value
