"""Đọc cột ô đội từ ảnh cắt thật (BlueStacks, 25/12/2026)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from dwauto.teams import Teams, read_teams

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "templates" / "slot_lock.png"


def frame(name: str) -> np.ndarray:
    crop = cv2.imread(str(ROOT / "tests" / "fixtures" / f"{name}.png"))
    img = np.zeros((900, 506, 3), np.uint8)
    img[395:600, 440:506] = crop
    return img


@pytest.mark.parametrize("name", ["teams_fighting", "teams_returning"])
def test_hai_doi_ban_mot_ranh_mot_khoa(name):
    assert read_teams(frame(name), LOCK) == Teams(busy=2, unlocked=3)


def test_doi_dang_hanh_quan_vong_cung_kin_huy_hieu_xanh():
    assert read_teams(frame("teams_marching"), LOCK) == Teams(busy=2, unlocked=3)


def test_cot_doi_bi_che_thi_tra_none():
    assert read_teams(np.zeros((900, 506, 3), np.uint8), LOCK) is None
