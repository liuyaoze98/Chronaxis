"""在真正使用 CAN 库时给出缺依赖诊断，已安装的库仍按需导入。

输入为固定支持的模块名，输出为原模块；仅包装缺少模块的异常，其他导入错误
继续原样报告。不安装依赖、不读取输入、不修改 reader/decoder 的调用顺序。
"""
from importlib import import_module


CAN_INSTALL_HINT = (
    'Reinstall the local wheel in the same Python environment that runs the analysis; it installs the CAN dependencies by default: python -m pip install "./chronaxis-<version>-py3-none-any.whl". Replace the path with the package you received; offline, also have the dependency versions that wheel needs. Do not change signal fields to work around missing dependencies, and do not install a cantools version that is not checked.'
)


class CANDependencyError(ImportError):
    """保留缺失模块名与机器码的 CAN 环境错误，不冒充配置值错误。"""

    code = 'dependency_missing'

    def __init__(self, module_name):
        """保存缺项及安装建议。参数: module_name 为缺失模块名。返回: None。异常: 无。"""
        self.module_name = module_name
        self.hint = CAN_INSTALL_HINT
        super().__init__(f'Missing CAN read/decode dependency: {module_name}. {self.hint}')


def import_can_dependency(module_name):
    """按既有调用点导入实际需要的 CAN 库。

    参数: module_name 为 can、cantools 或 natsort。
    返回: 原 Python 模块。异常: CANDependencyError 表示模块或其依赖缺失；
    其他 ImportError 原样传播，避免将损坏或不兼容安装误报成信号错误。
    """
    if module_name not in ('can', 'cantools', 'natsort'):
        raise ValueError(' is not a declared CAN dependency')
    try:
        return import_module(module_name)
    except ModuleNotFoundError as error:
        # 间接依赖也可能缺失；保留具体名字供定位完整安装问题。
        raise CANDependencyError(error.name or module_name) from error


def runtime_dependency_versions():
    """取得当前解释器与CAN依赖的实际版本，用于父子环境一致性核对。

    参数: 无。返回: python、python-can、cantools、natsort版本字符串字典。
    异常: 缺少分发元数据时PackageNotFoundError；不导入CAN库或打开业务输入。
    支持版本范围由安装元数据和兼容矩阵定义，不用历史固定补丁号拒绝已验证版本。
    """
    from importlib import metadata
    import platform
    # 元数据只核对实际父子环境，不在模块导入时载入第三方CAN库。
    return {
        'python': platform.python_version(),
        **{name: metadata.version(name) for name in ('python-can', 'cantools', 'natsort')},
    }
