"""Temporary image capture for diagnosing anomalous exploration ticket OCR."""

from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np

from module.base.utils import save_image
from module.logger import logger


class TicketOcrDebugCapture:
    """Keep five recent frames and save them around an invalid OCR result."""

    FRAME_COUNT = 5

    def __init__(self):
        self.before_frames = deque(maxlen=self.FRAME_COUNT)

    def remember(self, image: np.ndarray) -> None:
        if image is not None:
            self.before_frames.append(image.copy())

    def fill_before(self, capture_frame) -> None:
        while len(self.before_frames) < self.FRAME_COUNT:
            try:
                self.remember(capture_frame())
            except Exception:
                logger.exception('突破券 OCR 前置采样截图失败，继续原任务')
                break

    def capture_after(self, capture_frame) -> list[np.ndarray]:
        frames = []
        for _ in range(self.FRAME_COUNT):
            try:
                image = capture_frame()
                if image is not None:
                    frames.append(image.copy())
            except Exception:
                logger.exception('突破券 OCR 异常采样截图失败，继续原任务')
                break
        return frames

    def save_anomaly(self, current: int, total: int, page_name: str,
                     after_frames: list[np.ndarray]) -> None:
        try:
            root = Path(__file__).resolve().parents[2] / 'log' / 'ticket_ocr_debug'
            stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            folder = root / f'{stamp}_{page_name}_{current}of{total}'
            folder.mkdir(parents=True, exist_ok=False)

            for index, image in enumerate(self.before_frames, start=1):
                save_image(image, folder / f'before_{index:02d}.png')
            for index, image in enumerate(after_frames, start=1):
                save_image(image, folder / f'after_{index:02d}.png')
            logger.warning(f'突破券 OCR 异常现场已保存：{folder.resolve()}')
        except Exception:
            logger.exception('保存突破券 OCR 异常现场失败，继续原任务')
