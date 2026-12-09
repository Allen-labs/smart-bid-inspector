"""上传白名单：扩展名加文件头魔数双重校验。

只靠扩展名不行：把 .exe 改名成 .pdf 就能混进材料目录，审查时再去解析就是一颗雷。
只靠魔数也不行：用户看到“文件类型不对”却不知道该传什么。
所以两个都要过：扩展名在白名单里，且文件头确实是那种格式。

三个入口（kind）：
- material  材料：招标文件与投标文件，与 app/pipeline/parsing.py 登记的解析器一致
- evidence  存证：人工核验时上传的截图与文件
- knowledge 知识库：法规、规则、标准等条目附件

不合规一律抛 SYS_INVALID_INPUT（app/core/errors.invalid），消息里只说中文类型名，不堆扩展名。
"""

from __future__ import annotations

from pathlib import Path

from app.core.errors import invalid

# 扩展名 -> 文件头魔数。Office 的 docx 与 xlsx 都是 ZIP 容器，PDF 以 %PDF- 开头（前面允许有少量空白）。
MAGIC: dict[str, tuple[bytes, ...]] = {
    ".pdf": (b"%PDF-",),
    ".docx": (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"),
    ".xlsx": (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),  # 后面还要跟 WEBP，见 _check_magic
}
# 纯文本没有魔数：改用“能按文本解码且不含空字节”判断
TEXT_EXTENSIONS = frozenset({".csv"})

# 各入口允许的扩展名
KIND_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "material": (".pdf", ".docx", ".xlsx", ".csv"),
    "knowledge": (".pdf", ".docx", ".xlsx", ".csv"),
    "evidence": (".pdf", ".png", ".jpg", ".jpeg", ".webp"),
}

KIND_LABEL = {"material": "材料", "evidence": "存证文件", "knowledge": "知识库附件"}
EXT_LABEL = {
    ".pdf": "PDF",
    ".docx": "Word",
    ".xlsx": "Excel",
    ".csv": "CSV",
    ".png": "PNG 图片",
    ".jpg": "JPEG 图片",
    ".jpeg": "JPEG 图片",
    ".webp": "WebP 图片",
}

# CSV 允许的编码：带 BOM 的 UTF-8、纯 UTF-8、GBK（国内交易平台导出常见）
TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gbk")
# 文件头最多看这么多字节：够判断格式，又不必把 100 MB 的文件整块读进内存
HEAD_BYTES = 512


def allowed_extensions(kind: str) -> tuple[str, ...]:
    return KIND_EXTENSIONS.get(kind, ())


def allowed_label(kind: str) -> str:
    """给人看的白名单：中文类型名顿号分隔。"""
    return "、".join(EXT_LABEL[ext] for ext in allowed_extensions(kind))


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    return any(_decodes(head, encoding) for encoding in TEXT_ENCODINGS)


def _decodes(head: bytes, encoding: str) -> bool:
    try:
        head.decode(encoding)
    except UnicodeDecodeError:
        return False
    return True


def _check_magic(ext: str, head: bytes) -> bool:
    if ext in TEXT_EXTENSIONS:
        return _looks_like_text(head)
    if ext == ".webp":
        return head.startswith(b"RIFF") and head[8:12] == b"WEBP"
    return any(head.startswith(signature) for signature in MAGIC.get(ext, ()))


def validate_upload(file_name: str, content: bytes, kind: str) -> str:
    """校验上传的文件，返回它的小写扩展名（含点）。

    file_name 只用来取扩展名，路径部分一律丢弃；content 只需要前几百字节即可。
    """
    if kind not in KIND_EXTENSIONS:
        raise invalid("未知的上传类型", detail=f"上传类型只能是 {'、'.join(KIND_LABEL)}")
    name = Path(file_name or "").name
    ext = Path(name).suffix.lower()
    label = KIND_LABEL[kind]
    if not ext:
        raise invalid(f"没有识别出文件类型，{label}只支持 {allowed_label(kind)}")
    if ext not in KIND_EXTENSIONS[kind]:
        raise invalid(f"不支持的文件格式，{label}只支持 {allowed_label(kind)}")

    head = bytes(content[:HEAD_BYTES]) if content else b""
    if not head:
        raise invalid("文件是空的")
    if not _check_magic(ext, head):
        raise invalid(
            f"文件内容与扩展名不符：这不是一份{EXT_LABEL.get(ext, ext)}文件",
            detail=f"请用对应的软件重新导出后再上传；{label}只支持 {allowed_label(kind)}",
        )
    return ext
