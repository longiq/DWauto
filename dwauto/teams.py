"""Đọc cột ô đội bên phải world map: bao nhiêu đội đang đi, bao nhiêu ô mở khoá.

Làm việc trên ảnh đã co về bề ngang template (506px). Đo trên BlueStacks 1080x1920:
đội bận có huy hiệu trạng thái ở góc trên-trái + vòng cung bên phải; đội rảnh chỉ
có avatar trơn; ô chưa mở hiện ổ khoá.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

SLOT_X = 470
SLOT_YS = (425, 472, 519, 566)


class Teams(NamedTuple):
    busy: int
    unlocked: int

    @property
    def free(self) -> int:
        return self.unlocked - self.busy


def _hsv(frame: np.ndarray, y: int, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
    crop = frame[y + y0:y + y1, SLOT_X + x0:SLOT_X + x1]
    return cv2.cvtColor(crop, cv2.COLOR_BGR2HSV).astype(int)


def _has_rim(frame: np.ndarray, y: int) -> bool:
    """Viền be của vòng tròn ô đội — không thấy nghĩa là cột này đang bị che."""
    h, s, v = _hsv(frame, y, -21, -3, -18, 3).reshape(-1, 3).mean(axis=0)
    return 5 <= h <= 25 and 35 <= s <= 115 and v >= 100


def _is_busy(frame: np.ndarray, y: int) -> bool:
    arc = _hsv(frame, y, 19, -12, 28, 18)
    track = (
        (arc[..., 0] >= 12) & (arc[..., 0] <= 18)
        & (arc[..., 1] >= 100) & (arc[..., 1] <= 175)
        & (arc[..., 2] >= 95) & (arc[..., 2] <= 150)
    ).mean()
    # Rãnh chỉ phủ một phần vùng đo; phủ gần kín là nền bản đồ bị tối, không phải rãnh.
    if 0.12 <= track <= 0.8:
        return True

    # Đội còn đầy thể lực thì vòng cung kín màu (xanh lá/cam/đỏ), không lộ rãnh.
    # Đậm hơn hẳn nền cát (S ~140).
    if ((arc[..., 1] >= 200) & (arc[..., 2] >= 170)).mean() >= 0.12:
        return True

    # Huy hiệu: đỏ khi đang đánh, xanh dương khi đang hành quân tới điểm rally.
    badge = _hsv(frame, y, -23, -22, -9, -8)
    hue, sat = badge[..., 0], badge[..., 1]
    red = ((hue < 8) | (hue > 172)) & (sat > 170)
    blue = (hue >= 95) & (hue <= 115) & (sat > 120)
    return bool((red | blue).mean() >= 0.15)


def _is_locked(frame: np.ndarray, y: int, lock: np.ndarray) -> bool:
    area = frame[y - 18:y + 18, SLOT_X - 18:SLOT_X + 18]
    return bool(cv2.matchTemplate(area, lock, cv2.TM_CCOEFF_NORMED).max() >= 0.8)


def read_teams(frame: np.ndarray, lock_template: str | Path | np.ndarray) -> Teams | None:
    """None khi không đọc được (không ở world map, popup che cột đội)."""
    if frame.shape[0] < SLOT_YS[-1] + 30 or not _has_rim(frame, SLOT_YS[0]):
        return None
    lock = lock_template if isinstance(lock_template, np.ndarray) else cv2.imread(str(lock_template))

    busy = unlocked = 0
    for y in SLOT_YS:
        if not _has_rim(frame, y) or _is_locked(frame, y, lock):
            continue
        unlocked += 1
        busy += _is_busy(frame, y)
    return Teams(busy, unlocked)
