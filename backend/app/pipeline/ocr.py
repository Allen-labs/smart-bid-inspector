"""扫描页 OCR：把没有文本层的 PDF 页识别成文字块。

RapidOCR（onnxruntime）模型随包分发，识别全程离线，不联网下载。

坐标约定：与 app/schemas/document.py 一致，PDF 点、左下原点。
像素 → 点用 pixmap 自带的分辨率（page.get_pixmap(dpi=150) 得到的 pixmap 就是 150），
y 轴按整页高度翻转，所以调用方必须传整页 pixmap，不能传裁剪过的小图。

失败一律降级：引擎抛异常或单页超过 PAGE_TIMEOUT_SECONDS 都只记日志、返回空列表，
不把异常抛给解析流程；识别出的文字一律不写进日志。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

log = logging.getLogger("inspector")

OCR_DPI = 150  # 扫描页渲染分辨率，parsing.py 用它出 pixmap
PAGE_TIMEOUT_SECONDS = 60.0  # 单页识别超过这个时间就放弃这一页
MAX_BLOCKS_PER_PAGE = 200  # 一页最多保留的文字块数
POINTS_PER_INCH = 72.0

_engine: Any = None
_engine_lock = threading.Lock()


def _get_engine() -> Any:
    """引擎全局只初始化一次（模型加载约 1 秒），懒加载到第一次识别。"""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                from rapidocr_onnxruntime import RapidOCR

                _engine = RapidOCR()
    return _engine


def _is_rgb(pixmap: Any) -> bool:
    colorspace = getattr(pixmap, "colorspace", None)
    return "RGB" in (getattr(colorspace, "name", "") or "")


def _to_array(pixmap: Any) -> Any:
    """pixmap → numpy 数组，通道顺序按 RapidOCR 的预期给。"""
    import numpy as np

    channels = pixmap.n
    # 复制一份：frombuffer 出来的是只读视图，引擎内部要拿它做图像运算
    flat = np.frombuffer(pixmap.samples, dtype=np.uint8).copy()
    if pixmap.stride and pixmap.stride != pixmap.width * channels:  # 行尾有填充
        flat = flat[: pixmap.height * pixmap.stride].reshape(pixmap.height, pixmap.stride)
        flat = flat[:, : pixmap.width * channels]
    image = flat.reshape(pixmap.height, pixmap.width, channels)

    if channels == 1:
        return image.reshape(pixmap.height, pixmap.width)  # 灰度，引擎自己转三通道
    if channels == 3 and _is_rgb(pixmap):
        # 引擎收到 ndarray 时原样使用，而模型按 BGR 训练，这里先换成 BGR
        return np.ascontiguousarray(image[:, :, ::-1])
    return image


def _recognize(pixmap: Any) -> list[tuple[str, tuple[float, float, float, float]]]:
    engine = _get_engine()
    result, _elapse = engine(_to_array(pixmap))
    if not result:
        return []

    scale_x = POINTS_PER_INCH / (pixmap.xres or OCR_DPI)
    scale_y = POINTS_PER_INCH / (pixmap.yres or OCR_DPI)
    page_height = pixmap.height * scale_y

    if len(result) > MAX_BLOCKS_PER_PAGE:
        log.warning("OCR 识别出 %d 个文字块，只保留前 %d 个", len(result), MAX_BLOCKS_PER_PAGE)

    blocks: list[tuple[str, tuple[float, float, float, float]]] = []
    for item in result[:MAX_BLOCKS_PER_PAGE]:
        text = str(item[1]).strip()
        if not text:
            continue
        xs = [float(point[0]) for point in item[0]]
        ys = [float(point[1]) for point in item[0]]
        # 像素 y 向下增长，PDF 坐标 y 向上增长：整页高度减一下就是左下原点的 y
        bbox = (
            min(xs) * scale_x,
            page_height - max(ys) * scale_y,
            max(xs) * scale_x,
            page_height - min(ys) * scale_y,
        )
        blocks.append((text, bbox))
    return blocks


def ocr_page(pixmap: Any) -> list[tuple[str, tuple[float, float, float, float]]]:
    """识别一页图片，返回 [(文字, (x0, y0, x1, y1))]，坐标是 PDF 点、左下原点。

    识别失败（引擎异常、超时）返回空列表并记日志，不抛异常。
    超时只放弃这一页：onnxruntime 的推理线程杀不掉，会留在后台跑完。
    """
    outcome: dict[str, Any] = {}

    def work() -> None:
        try:
            outcome["blocks"] = _recognize(pixmap)
        except Exception as exc:  # noqa: BLE001 - 引擎异常类型不统一，识别失败一律降级
            outcome["error"] = exc

    worker = threading.Thread(target=work, name="ocr-page", daemon=True)
    worker.start()
    worker.join(PAGE_TIMEOUT_SECONDS)

    if worker.is_alive():
        log.warning("OCR 单页超过 %.0f 秒未返回，跳过该页", PAGE_TIMEOUT_SECONDS)
        return []
    if "error" in outcome:
        # 只记异常类型：异常信息里可能夹带识别内容
        log.warning("OCR 识别失败：%s", type(outcome["error"]).__name__)
        return []
    return outcome["blocks"]
