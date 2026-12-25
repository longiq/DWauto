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


def test_kinh_lup_van_nhan_ra_tren_nen_bang_xanh():
    """Nền bản đồ lọt quanh nút tròn từng kéo điểm khớp xuống 0.75 (bug thật 25/12/2026)."""
    root = Path(__file__).parent.parent
    frame = cv2.imread(str(root / "tests/fixtures/search_button_icy_bg.png"))
    tpl = cv2.imread(str(root / "templates/search_button.png"))
    assert cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED).max() >= 0.9


def test_anh_chup_bi_cut_thi_chup_lai(monkeypatch):
    from dwauto.adb import AdbScreen

    frames = [b"\x89PNG cut", cv2.imencode(".png", np.zeros((20, 10, 3), np.uint8))[1].tobytes()]
    screen = AdbScreen.__new__(AdbScreen)
    screen.adb_binary = "adb"
    screen._grab_raw_via_binary = lambda: frames.pop(0)
    monkeypatch.setattr("dwauto.adb.time.sleep", lambda s: None)
    assert screen.grab_raw().shape == (20, 10, 3)
