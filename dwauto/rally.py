"""State machine chu trình rally.

Luồng thật đo được từ recordings_mac (04/08/2026) — 4 click, không có bước chọn team:

    world map ──search_button──▶ panel Rally ──search_confirm──▶ popup mục tiêu
              ──rally_button──▶ panel March ──march_button──▶ world map

Mỗi bước đều **kiểm chứng được**: template của màn hình kế tiếp phải hiện ra sau
click, nếu không thì click lại. Nhờ vậy tool chịu được click bị macOS nuốt (khi
BlueStacks chưa được focus, click đầu tiên chỉ để focus cửa sổ — đã gặp lúc ghi),
animation chậm, và click trượt.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, NamedTuple

from dwauto.teams import Teams, read_teams

log = logging.getLogger(__name__)


class Step(NamedTuple):
    name: str
    template: str  # nút cần click (cũng là dấu hiệu "đang ở đúng màn hình")
    expect: str | None  # template phải hiện sau click; None = chờ nút vừa bấm biến mất


STEPS = (
    # Cập nhật 21/08/2026 (game update, đổi layout panel Search): giờ có 3 tab
    # Jungle | Gather | Rally, cả rally_tab_button lẫn search_confirm hiện đồng
    # thời ngay khi panel mở (bất kể tab nào đang chọn) — dùng rally_tab_button
    # làm dấu hiệu "đã mở đúng panel" cho bước search, RỒI mới bấm nó (đúng tab
    # hay chưa cũng không sao, bấm lại tab đang chọn không đổi gì) để chắc chắn
    # tìm đúng loại mục tiêu trước khi tin search_confirm sẽ search đúng Rally.
    Step("search", "search_button", "rally_tab_button"),
    Step("rally_tab", "rally_tab_button", "search_confirm"),
    Step("confirm", "search_confirm", "rally_button"),
    Step("rally", "rally_button", "march_button"),
    # Bấm March xong game chạy animation bay tới điểm tập kết, world map chưa hiện
    # ngay. Dấu hiệu đáng tin là panel March đóng lại, không phải map xuất hiện.
    Step("march", "march_button", None),
)

# March hỏng liên tiếp (hết energy, hết item...) thì giãn dần thời gian thử lại tới mức này.
MAX_BACKOFF = 300.0
# Ở world map mà cột đội bị che lâu hơn mức này thì vuốt nhẹ bản đồ để gỡ.
STUCK_SECONDS = 20.0

# Nút chỉ có trên popup/panel — còn thấy thì mới được tap ra ngoài.
POPUP_TEMPLATES = (
    "march_button", "march_button_disabled", "get_energy_button",
    "rally_tab_button", "search_confirm", "rally_button",
)


class RallyRunner:
    def __init__(
        self,
        screen,
        mouse,
        cfg,
        should_stop: Callable[[], bool] | None = None,
        focus: Callable[[], bool] | None = None,
    ):
        self.screen = screen
        self.mouse = mouse
        self.cfg = cfg
        self.should_stop = should_stop or (lambda: False)
        self.focus = focus or (lambda: True)
        self.marches_done = 0
        self.marches_failed = 0
        self.rally_full = False  # lượt vừa rồi bỏ qua vì rally đầy quân

    # ---------- tiện ích ----------

    def _tpl(self, name: str) -> str:
        return str(self.cfg.templates[name])

    def _wait(self, name: str, timeout: float | None = None):
        return self.screen.wait_for(
            self._tpl(name),
            timeout=self.cfg.step_timeout if timeout is None else timeout,
            interval=self.cfg.poll_interval,
            threshold=self.cfg.threshold_for(name),
        )

    def _find(self, name: str):
        return self.screen.find(self._tpl(name), threshold=self.cfg.threshold_for(name))

    def _has_template(self, name: str) -> bool:
        return name in self.cfg.templates

    def _click_match(self, match, label: str) -> None:
        if getattr(self.mouse, "uses_device_coords", False):
            mx, my = self.screen.to_device(match.x, match.y)
        else:
            mx, my = self.screen.to_mouse(match.x, match.y)
        self.mouse.click(mx, my, label=label)

    def _wait_gone(self, name: str) -> bool:
        """Chờ tới khi nút biến mất — dùng cho bước cuối, xem như click đã ăn."""
        deadline = time.monotonic() + self.cfg.step_timeout
        while True:
            if self._find(name) is None:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(self.cfg.poll_interval)

    def _reached(self, step: Step) -> bool:
        if step.expect is None:
            return self._wait_gone(step.template)
        if step.expect != "march_button":
            return self._wait(step.expect) is not None
        # Bước "rally" chờ march_button hiện ra sau khi bấm Rally — nhưng đôi khi
        # panel March mở ra ở MỘT BIẾN THỂ KHÁC, cùng vị trí/kích thước nhưng khác
        # template: rally đã đầy quân (March hiện xám, khoá) hoặc hết energy (nút
        # đổi thành Get Energy). Vẫn coi là "đã tới nơi" để bước march sau xử lý
        # tiếp (_skip_if_march_locked hoặc _refill_energy_if_needed) — không có
        # nhánh này thì do_step("rally") coi là thất bại luôn, không bao giờ chạy
        # tới bước "march" để nhận biết và xử lý đúng biến thể.
        # Bug thật đã gặp 22/08/2026: chỉ xử lý march_button_disabled, quên
        # get_energy_button — hết energy vẫn kẹt y hệt trước khi có fix này.
        # Dò cả ba cùng lúc để không phải chờ hết step_timeout mới thấy biến thể.
        names = [n for n in ("march_button", "march_button_disabled", "get_energy_button")
                 if self._has_template(n)]
        deadline = time.monotonic() + self.cfg.step_timeout
        while True:
            if any(self._find(n) is not None for n in names):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(self.cfg.poll_interval)

    def sleep(self, seconds: float) -> bool:
        """Nghỉ nhưng vẫn phản hồi lệnh dừng. Trả False nếu bị yêu cầu dừng."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.should_stop():
                return False
            time.sleep(min(0.25, deadline - time.monotonic()))
        return not self.should_stop()

    # ---------- một bước ----------

    def do_step(self, step: Step) -> bool:
        match = self._wait(step.template)
        if match is None:
            log.warning("[%s] %s not found - skipping this march", step.name, step.template)
            return False

        for attempt in range(self.cfg.retries + 1):
            self._click_match(match, label=f"{step.name}/{step.template}")

            if self._reached(step):
                return True

            if attempt < self.cfg.retries:
                log.warning(
                    "[%s] clicked but did not reach %s (attempt %d/%d) - retrying",
                    step.name, step.expect or f"{step.template} disappearing",
                    attempt + 1, self.cfg.retries,
                )
                if self.should_stop():
                    return False
                again = self._find(step.template)
                if again is None:
                    # Nút biến mất mà màn hình kế cũng chưa hiện → đang chuyển cảnh.
                    log.warning("[%s] %s vanished too - waiting for the transition", step.name, step.template)
                    return self._reached(step)
                match = again

        log.error("[%s] failed after %d clicks", step.name, self.cfg.retries + 1)
        return False

    # ---------- hết energy ----------

    def _refill_energy_if_needed(self) -> None:
        """Hết energy thì nút March đổi thành Get Energy — cùng vị trí/kích thước,
        chỉ khác chữ. Tự bấm Get Energy → x20 (dùng luôn item "10 Energy" có sẵn
        trong túi, game tự áp dụng + đóng popup, không cần bấm Use riêng) → chờ
        quay lại panel March, rồi để do_step(march) làm tiếp như bình thường.

        Không cấu hình 2 template này, còn đủ energy (còn thấy march_button), hoặc
        không tìm thấy Get Energy (hết vì lý do khác) thì bỏ qua im lặng — do_step
        tự báo lỗi theo đường cũ. Hết sạch item "10 Energy" (không thấy nút x20)
        cũng bỏ qua — không có gì bù thêm được, march sẽ báo lỗi bình thường.
        """
        if not self._has_template("get_energy_button") or not self._has_template("energy_x20_button"):
            return
        if self._find("march_button") is not None:
            return
        energy_btn = self._find("get_energy_button")
        if energy_btn is None:
            return

        log.info("[energy] Hết energy - bấm Get Energy")
        self._click_match(energy_btn, label="energy/get_energy_button")

        x20 = self._wait("energy_x20_button")
        if x20 is None:
            log.warning("[energy] Không thấy nút x20 (có thể hết item nạp energy) - bỏ qua")
            return
        log.info("[energy] Bấm x20 để dùng item nạp energy")
        self._click_match(x20, label="energy/energy_x20_button")
        self._wait("march_button")  # chờ quay lại panel March trước khi march tiếp

    # ---------- rally đã đầy quân ----------

    # Toạ độ Android thật để tap ra ngoài popup — LUÂN PHIÊN 2 điểm vì 2 dạng
    # panel có bố cục khác hẳn nhau, mỗi điểm chỉ "thấy" world map với đúng 1
    # dạng: panel March là card hẹp (world map lộ 2 bên) → điểm phía TRÊN cụm 4
    # avatar march góc phải; panel Search là bottom-sheet trải hết chiều ngang
    # (world map chỉ lộ phía TRÊN panel) → điểm giữa HUD trên và panel. Verify
    # tay 22/08/2026: dùng 1 điểm cho cả 2 dạng thất bại — tap đúng vào khoảng
    # trống BÊN TRONG panel Search, không có tác dụng dismiss gì cả.
    # (1000, 720): mép phải, phía trên 4 avatar — nằm ngoài cả panel March bản cao
    # (có Rally Restriction Settings, 25/12/2026) vốn đã che hai điểm cũ.
    _DISMISS_TAPS = ((1000, 720), (840, 620), (840, 800))

    def _sees(self, name: str, frame) -> bool:
        return self._has_template(name) and self.screen.find(
            self._tpl(name), threshold=self.cfg.threshold_for(name), screen=frame,
        ) is not None

    def _popup_open(self, frame=None) -> bool:
        if frame is None:
            frame = self.screen.capture()
        return any(self._sees(n, frame) for n in POPUP_TEMPLATES)

    def _on_world_map(self, frame=None) -> bool:
        """Thấy kính lúp chưa đủ: panel March là card hẹp, kính lúp vẫn lộ bên cạnh."""
        if frame is None:
            frame = self.screen.capture()
        return self._sees("search_button", frame) and not any(
            self._sees(n, frame)
            for n in ("march_button", "march_button_disabled", "get_energy_button")
        )

    def _dismiss_popup(self, times: int = 3) -> bool:
        """Tap ra ngoài popup để đóng nó — panel March không có nút X, và
        KEYCODE_BACK Android **KHÔNG AN TOÀN**: verify bằng tay 20/08/2026, Back
        bị game hiểu là thoát app, bật hộp thoại "Quit the game?" — nếu vô tình
        chạy tiếp mà không xử lý, có nguy cơ auto-thoát cả game. Tuyệt đối không
        dùng adb input keyevent KEYCODE_BACK ở đây hay bất cứ đâu trong rally.py.

        Verify tay 22/08/2026: đôi khi popup lồng nhiều lớp (March → panel Search
        → world map, khi server tự ghép rally bỏ qua bước target riêng) — 1 lần
        tap chỉ đóng lớp trên cùng, phải tap nhiều lần (luân phiên đúng điểm cho
        từng dạng panel — xem _DISMISS_TAPS) mới chắc chắn về world map, dừng
        sớm ngay khi đã thấy search_button.

        Chỉ làm được khi dùng AdbMouse (có sẵn adb_binary + target ADB thật) —
        backend Mouse (chuột thật) không dùng tính năng này, bỏ qua."""
        if not getattr(self.mouse, "uses_device_coords", False):
            return False
        for i in range(times):
            if self._on_world_map():
                return True
            # Popup đã đóng mà còn tap tiếp thì trúng bản đồ trống, bật vòng menu
            # Teleport/March che mất cột đội (bug thật 25/12/2026).
            if i and not self._popup_open():
                break
            x, y = self._DISMISS_TAPS[i % len(self._DISMISS_TAPS)]
            self.mouse.click(x, y, label="march/dismiss_popup")
            time.sleep(self.cfg.poll_interval)
        return self._on_world_map()

    def _skip_if_march_locked(self) -> bool:
        """Rally đã đầy quân (tổng troop CỦA RALLY vượt giới hạn — không phải của
        mình) thì March bị khoá: hiện đúng vị trí/kích thước march_button nhưng
        màu xám, không có cách nào march được (không giống hết energy, không có
        gì bù). Trước đây tool cứ chờ đủ step_timeout rồi mới báo lỗi, verify thật
        20/08/2026: kẹt hẳn ở panel này rất lâu vì recover() sau đó cũng không
        thấy world map (còn đang ở panel March, chưa thoát) — đúng bug người dùng
        báo "kẹt tại nút rally, tưởng là click nhầm chỗ".

        Tap ra ngoài popup để đóng ngay thay vì chờ vô ích, coi lượt này là bỏ qua
        có kiểm soát. Không cấu hình template này thì bỏ qua, để hành vi cũ (chờ
        rồi báo lỗi qua do_step) vẫn chạy như trước.
        """
        if not self._has_template("march_button_disabled"):
            return False
        if self._find("march_button") is not None:
            return False
        if self._find("march_button_disabled") is None:
            return False
        log.info("[march] Rally đã đầy quân (troop vượt giới hạn) - bỏ qua, thoát về world map")
        if self._dismiss_popup():
            self._wait("search_button", timeout=self.cfg.step_timeout)
        return True

    # ---------- một lượt march ----------

    def march_once(self) -> bool:
        self.rally_full = False
        if not self.focus():
            log.debug("Could not raise the emulator window - the first click may be swallowed")
        for step in STEPS:
            if self.should_stop():
                return False
            if step.name == "march":
                self._refill_energy_if_needed()
                if self._skip_if_march_locked():
                    self.rally_full = True
                    self.marches_failed += 1
                    return False
            if not self.do_step(step):
                self.marches_failed += 1
                if step.name == "march":
                    # Panel March không đóng dù đã bấm đủ số lần thử, và không
                    # khớp biến thể nào đã biết (khoá do đầy quân, hết energy) —
                    # ví dụ quân "không khả thi" để march (đủ 4 slot march đồng
                    # thời cùng lúc). Không có template riêng để nhận diện lý do,
                    # nhưng vẫn cần thoát khỏi panel treo — không thì lượt search
                    # kế tiếp cũng fail vì chưa phải world map, kẹt tiếp mãi.
                    self._dismiss_popup()
                return False
        self.marches_done += 1
        log.info("March done (%d succeeded / %d failed)", self.marches_done, self.marches_failed)
        return True

    def recover(self) -> bool:
        """Sau một lượt hỏng: chờ quay lại được world map thì mới đi tiếp."""
        log.info("Looking for the world map...")
        if self._wait("search_button", timeout=self.cfg.step_timeout * 2) is not None:
            return True
        log.error("Cannot find the world map - check the game and emulator window")
        return False

    # ---------- theo dõi đội rảnh ----------

    def read_teams(self) -> Teams | None:
        """None khi không ở world map hoặc không đọc được cột đội."""
        frame = self.screen.capture()
        if not self._on_world_map(frame):
            return None
        return read_teams(frame, self._tpl("slot_lock"))

    def _can_send(self, teams: Teams | None) -> bool:
        return teams is not None and teams.free > 0 and teams.busy < self.cfg.marches_per_round

    def _unstick(self) -> None:
        if not getattr(self.mouse, "uses_device_coords", False):
            return
        frame = self.screen.capture()
        if self._popup_open(frame):  # bảng Search/March bỏ dở từ lượt trước
            self._dismiss_popup()
        elif self._sees("search_button", frame):  # vòng menu bản đồ che cột đội
            self.mouse.swipe(700, 750, 620, 750, label="watch/unstick")

    def run_forever(self) -> None:
        """Hễ số đội đang đi ít hơn `marches_per_round` và còn ô rảnh là rally ngay."""
        backoff = self.cfg.retry_seconds
        last_status = None
        unreadable_since = None
        while not self.should_stop():
            teams = self.read_teams()
            if teams is not None:
                unreadable_since = None
            elif unreadable_since is None:
                unreadable_since = time.monotonic()
            elif time.monotonic() - unreadable_since >= STUCK_SECONDS:
                self._unstick()
                unreadable_since = None
            if teams is None:
                status = "Waiting for the world map..."
            else:
                status = f"Teams out: {teams.busy}/{self.cfg.marches_per_round}"
            if status != last_status:
                log.info(status)
                last_status = status

            pause = self.cfg.poll_seconds
            # Đọc 2 lần liên tiếp đều thấy rảnh mới đi — tránh khung hình chuyển cảnh.
            if self._can_send(teams) and self.sleep(1.0):
                teams = self.read_teams()
                if self._can_send(teams):
                    ok = self.march_once()
                    last_status = None
                    if self.should_stop():
                        break
                    if ok:
                        if not self.sleep(self.cfg.poll_seconds):
                            break
                        after = self.read_teams()
                        ok = after is None or after.busy > teams.busy
                        if not ok:
                            log.warning("March sent but no team shows as busy")
                    else:
                        self._dismiss_popup()
                    if ok:
                        backoff = self.cfg.retry_seconds
                        pause = 0.0
                    elif self.rally_full:
                        pause = 3 * self.cfg.poll_seconds  # không phải lỗi, tìm rally khác sớm
                    else:
                        log.info("Retrying in %g seconds", backoff)
                        pause = backoff
                        backoff = min(backoff * 2, max(MAX_BACKOFF, self.cfg.retry_seconds))
            if not self.sleep(pause):
                break
