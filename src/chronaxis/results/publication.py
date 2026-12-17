"""给同次输出分配时间文件名，并在已有结果目录中不覆盖地发布。

只检查本次候选路径，不扫描旧结果。平台不覆盖移动保护竞争期间出现的文件；
临时锁仅协调使用相同时间后缀的发布者，完成清单最后移动。失败回滚本次移动，
身份发生变化的路径保留给调用者处理，不删除其他运行或外部替换的文件。
"""

from datetime import datetime
import os
from pathlib import Path
from secrets import randbits
from .platform_files import move_no_replace, require_publication_platform
from .owned_directory import directory_identity


def output_root(value):
    """检查可复用结果根。参数: value路径。返回: 绝对Path。异常: 路径/平台错误。"""
    root = Path(value).absolute()
    require_publication_platform()
    if root.is_symlink() or root.is_junction() or (root.exists() and not root.is_dir()):
        raise FileExistsError('The output target must be a folder: ' + str(root))
    return root


def _identity(path):
    """取得文件身份。参数: path实际路径。返回: 设备和inode。异常: 原stat错误。"""
    value = path.lstat()
    return value.st_dev, value.st_ino


class PublicationNames:
    """独占本次时间后缀，保留有限文件映射及已移动文件身份。"""

    def __init__(self, root, names):
        """分配不冲突名称。参数: root输出根、names逻辑文件名。返回: 实例。异常: IO错。"""
        self.root = output_root(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._root_identity=directory_identity(self.root)
        self.lock = None
        self.moved = []
        self.completed = False
        names = tuple(names)
        if any(Path(n).name != n or n in ('.', '..') for n in names):
            raise ValueError('An output name must be a single file or folder name')
        base = datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f')
        index = 0
        permission_retry = False
        # 同刻、时钟回拨及已有输出均只影响本组候选，不遍历目录。
        while True:
            stamp = base if index == 0 else f'{base}_{index}'
            lock = self.root / ('.publishing-' + stamp)
            try:
                stream = lock.open('xb')
            except FileExistsError:
                index += 1
                continue
            except PermissionError:
                # Windows正在删除同刻锁时也会返回拒绝访问。只换一次独立候选；
                # 真正的目录权限错误仍立即传播，不能无限重试或删除别人的锁。
                if os.name!='nt' or permission_retry:
                    raise
                index = randbits(64) + 1
                permission_retry = True
                continue
            except BaseException:
                self.close()
                raise
            with stream:
                value = os.fstat(stream.fileno())
                self.lock = lock
                self.lock_identity = value.st_dev, value.st_ino
            try:
                self.names = {n: f'{Path(n).stem}_{stamp}{Path(n).suffix}' for n in names}
                if any(os.path.lexists(self.root / n) for n in self.names.values()):
                    self.close()
                    index += 1
                    continue
            except BaseException as error:
                try:
                    self.close()
                except BaseException as cleanup:
                    error.add_note('Failed to release the name lock: ' + str(cleanup))
                raise
            self.stamp = stamp
            return

    def publish(self, temporary, last, installer=None, *, only=None):
        """先移数据再移清单。参数: temporary临时目录、last完成文件、installer可选rename、only本次子集。返回: None。异常: IO/取消。"""
        move = move_no_replace if installer is None else installer
        if directory_identity(self.root)!=self._root_identity:
            raise ValueError('The identity of the output folder changed')
        temporary_identity=directory_identity(Path(temporary))
        # 同一报告再次写出时，既有成功移动不属于此次失败的回滚范围。
        self.moved = []
        self.completed = False
        selected = tuple(self.names) if only is None else tuple(only)
        if last not in selected or any(name not in self.names for name in selected):
            raise ValueError('The published files must belong to this run\'s names and include the completion manifest')
        try:
            for name in (*[n for n in selected if n != last], last):
                if directory_identity(Path(temporary))!=temporary_identity or directory_identity(self.root)!=self._root_identity:
                    raise ValueError('The identity of the output parent folder changed')
                source, target = Path(temporary) / name, self.root / self.names[name]
                identity = _identity(source)
                # 先登记候选身份，覆盖系统调用已完成却在返回前取消的情况。
                self.moved.append((source, target, identity))
                move(source, target)
                if _identity(target)!=identity:
                    raise ValueError('The identity of a published object changed after it was moved')
            # 释放失败也进入回滚，不能留下completed却报告本次没有发布。
            self.close()
            self.completed = True
        except BaseException as error:
            # 回滚只接管身份仍与移动前一致的对象；其他文件绝不覆盖。
            for source, target, identity in reversed(self.moved):
                rollback_started = False
                try:
                    if _identity(target) == identity:
                        rollback_started = True
                        move_no_replace(target, source)
                    elif target.name == self.names[last]:
                        # 外部替换的清单可能仍引用本次数据；不能删除其依赖。
                        error.add_note('The completion manifest was replaced; the published files are kept for checking')
                        break
                except BaseException as cleanup:
                    if not rollback_started and isinstance(cleanup, FileNotFoundError):
                        continue
                    error.add_note('Publish rollback did not finish: ' + str(cleanup))
                    if target.name == self.names[last]:
                        # rename可能已完成，随后目录fd关闭才报错；按实际文件身份判断。
                        try:
                            try:
                                target_identity = _identity(target)
                            except FileNotFoundError:
                                target_identity = None
                            try:
                                source_identity = _identity(source)
                            except FileNotFoundError:
                                source_identity = None
                        except BaseException as inspection:
                            error.add_note('Cannot confirm where the completion manifest is; the data are kept: ' + str(inspection))
                            break
                        if target_identity is None and source_identity == identity:
                            error.add_note('The completion manifest was moved back to the temporary folder; its data files are moved back next')
                            continue
                        self.completed = target_identity == identity
                        if self.completed:
                            error.add_note('The completion manifest is still published; its data files are all kept')
                        else:
                            error.add_note('The place or identity of the completion manifest changed; the data are kept for checking')
                        break
            try:
                self.close()
            except BaseException as cleanup:
                error.add_note('Failed to release the publish lock: ' + str(cleanup))
            raise

    def close(self):
        """释放本次命名锁。参数: 无。返回: None。异常: IO错，不删除其他身份的文件。"""
        if self.lock is not None:
            try:
                if _identity(self.lock) == self.lock_identity:
                    self.lock.unlink()
            except FileNotFoundError:
                pass
            self.lock = None
