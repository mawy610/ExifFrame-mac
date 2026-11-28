"""统一的错误类型与错误码。

核心层（config / schema / presets / paths / geocode / exif_reader / image_loader）
只抛 ExifFrameError 及其子类；界面层按 ``code`` 翻译成用户提示，按 ``path`` /
``field`` 定位出问题的文件或字段。错误码字符串是稳定契约，不要随意改名。
"""
from __future__ import annotations

from typing import Any, Optional


class ErrorCode:
    """稳定的错误码常量（写进日志与测试断言，值不要改）。"""

    BAD_JSON = "bad_json"          # JSON 语法错误
    BAD_ENCODING = "bad_encoding"  # 不是 UTF-8
    BAD_TYPE = "bad_type"          # 节点/字段类型不对（如根节点不是对象）
    BAD_VALUE = "bad_value"        # 类型对但取值越界/非法
    UNKNOWN_FIELD = "unknown_field"  # 未知字段（已收进 x_legacy，不算错误）
    FUTURE_SCHEMA = "future_schema"  # 文件版本高于本程序，只读拒绝
    NAME_CONFLICT = "name_conflict"  # 预设重名
    NAME_INVALID = "name_invalid"    # 预设名非法（空/控制字符等）
    PATH_ESCAPE = "path_escape"      # 预设名试图逃出预设目录
    DECODE_FAILED = "decode_failed"  # 图片像素解码失败
    RENDER_FAILED = "render_failed"  # 渲染失败
    WRITE_FAILED = "write_failed"    # 写盘失败
    CANCELLED = "cancelled"          # 用户取消
    IO_ERROR = "io_error"            # 其他读写错误


class ExifFrameError(Exception):
    """所有可预期错误的基类。

    code    见 ErrorCode
    message 给用户看的中文说明
    path    相关文件路径（可选）
    field   相关字段名（可选，如 "watermark.border_px"）
    detail  附加信息（可选，如原始异常文本）
    """

    def __init__(self, code: str, message: str, path: Optional[str] = None,
                 field: Optional[str] = None, detail: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.path = path
        self.field = field
        self.detail = detail

    def __str__(self) -> str:
        text = f"{self.code}: {self.message}"
        if self.path:
            text += f"（{self.path}）"
        if self.field:
            text += f" 字段={self.field}"
        return text


class ConfigError(ExifFrameError):
    """配置文件读取/校验/写回失败。"""


class PresetError(ExifFrameError):
    """预设名称、导入导出或读写失败。"""


class MigrationError(ExifFrameError):
    """旧格式迁移失败（此时源文件必须保持原样）。"""


class ExportError(ExifFrameError):
    """批量导出失败。"""


class CancelledError(ExifFrameError):
    """用户主动取消（不算故障）。"""

    def __init__(self, message: str = "操作已取消", path: Optional[str] = None,
                 field: Optional[str] = None, detail: Any = None) -> None:
        super().__init__(ErrorCode.CANCELLED, message, path=path, field=field, detail=detail)
