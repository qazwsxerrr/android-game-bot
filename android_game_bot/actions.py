from __future__ import annotations

import json
import logging
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:  # pragma: no cover - optional at import time
    Image = None
    ImageChops = None
    ImageStat = None

from .config import get_project_paths
from .device import AndroidDeviceClient
from .page_detector import (
    CONTENT_CHANGE_BOX,
    DAILY_REQUIRED_PAGE,
    EQUIPMENT_OVERLAY_PAGE,
    GAME_MAIN_ENTRY_PAGE,
    HUNT_BEAST_MATCH_THRESHOLD,
    HUNT_BEAST_FOREST_PAGE,
    LAUNCH_HOME_PAGE,
    LAUNCH_NOTICE_DIALOG_PAGE,
    PageDetector,
    SERVER_SELECTION_PAGE,
    SPEED_SETTINGS_DIALOG_PAGE,
)
from .popup_handler import PopupHandler

KNOWN_WRONG_PAGES = {
    EQUIPMENT_OVERLAY_PAGE,
    SPEED_SETTINGS_DIALOG_PAGE,
}

CONTENT_CHANGE_SUCCESS_THRESHOLD = 8.0
# NOTE: Realm rows (天使/罗刹/海神) can appear much higher when a realm detail panel
# is expanded (list auto-scroll). Keep the search box wide enough so we can still
# locate the anchor and recover back to the stable overview.
HUNT_BEAST_REALM_TEMPLATE_SEARCH_BOX = (0.0185, 0.08, 0.977, 0.70)
CHALLENGE_BUTTON_BOX = (0.3241, 0.5875, 0.6482, 0.6438)
CHALLENGE_BUTTON_CORE_BOX = (0.3612, 0.5958, 0.6112, 0.6313)
YEAR_BEAST_ROW_LABELS = ("3300", "3200", "3100", "3000")
REALM_ANCHOR_MAX_SCORE = 40.0
# NOTE: Realm detail pages may slightly distort the anchor block (expanded panel / glow),
# so we allow a more relaxed match threshold when we only need the anchor position to
# tap the realm row again for "return to overview".
REALM_ANCHOR_RETURN_MAX_SCORE = 55.0
ACTIVE_CHALLENGE_BUTTON_SEARCH_BOX = (0.28, 0.34, 0.72, 0.53)
VICTORY_CONFIRM_BUTTON_SEARCH_BOX = (0.25, 0.58, 0.75, 0.70)
VICTORY_REWARD_CROP_BOX = (0.176, 0.15, 0.824, 0.775)
VICTORY_DIALOG_PANEL_BOX = (0.20, 0.10, 0.80, 0.86)
REALM_DETAIL_BANNER_BOX = (0.18, 0.135, 0.82, 0.255)
DEFAULT_REGION_OPEN_DELAY_SECONDS = 1.0
DEFAULT_DETAIL_SCROLL_DELAY_SECONDS = 1.0
DEFAULT_TRANSITION_DELAY_SECONDS = 1.0
DEFAULT_BATTLE_POLL_INTERVAL_SECONDS = 5.0
DEFAULT_BATTLE_TIMEOUT_SECONDS = 180.0
DEFAULT_REALM_WATCH_POLL_INTERVAL_SECONDS = 5.0
# When the top-priority realm (Sea God) is about to refresh, the "挑战" button can
# flip from gray to yellow within a few seconds. A short grace recheck avoids
# missing that window when poll intervals are large.
DEFAULT_REALM_WATCH_TOP_PRIORITY_GRACE_SECONDS = 10.0
DEFAULT_REALM_WATCH_TOP_PRIORITY_GRACE_POLL_SECONDS = 2.0
DEFAULT_REALM_DETAIL_RETURN_DELAY_SECONDS = 1.0
DEFAULT_ENTER_GAME_POLL_INTERVAL_SECONDS = 2.0
DEFAULT_ENTER_GAME_TIMEOUT_SECONDS = 300.0
ACTIVE_BUTTON_MIN_WIDTH = 140
ACTIVE_BUTTON_MIN_HEIGHT = 45
VICTORY_CONFIRM_MIN_WIDTH = 180
VICTORY_CONFIRM_MIN_HEIGHT = 60
FOREST_OVERVIEW_TEMPLATE_NAME = "tap_hunt_beast_1.png"
# Realm refresh priority: Sea God > Luosha > Angel
REALM_WATCH_PRIORITY = ("sea_god_realm", "luosha_realm", "angel_realm")
LAUNCH_NOTICE_CLOSE_RATIO = (0.94, 0.3475)
LAUNCH_HOME_ENTER_BUTTON_RATIO = (0.5019, 0.7083)
SERVER_SELECTION_ROW_RATIO = (0.5343, 0.1388)
# Fallback ratios for tapping the left-rail entry "猎捕魂兽" when template matching
# is not confident (UI skin changes). Values are relative to 1080x2400.
HUNT_BEAST_ENTRY_FALLBACK_RATIOS = (
    (0.078, 0.323),  # historical stable point (~84, 774)
    (0.078, 0.380),  # slightly lower
    (0.078, 0.420),  # much lower (for shifted rails)
)
LEFT_RAIL_ENTRY_VERTICAL_STEP_RATIO = 0.070
DAILY_REQUIRED_ENTRY_FALLBACK_RATIOS = (
    (0.078, 0.253),
    (0.078, 0.275),
    (0.078, 0.228),
)
# Candidate close points for common in-game (canvas) overlays.
# We do not rely on OCR/UI tree; instead we tap and validate via screenshot change.
# Candidate close points for common in-game (canvas) overlays.
#
# Important: keep these taps conservative (top-right close "X") to avoid opening
# new panels when we are already on the game main page.
GAME_DIALOG_CLOSE_CANDIDATE_RATIOS = (
    (0.9574, 0.1063),
    (0.9574, 0.0980),
    (0.9500, 0.1063),
    (0.946, 0.085),
    (0.946, 0.078),
    (0.946, 0.092),
    # Some dialogs (e.g. 用户协议) place the close button inside the center panel.
    (0.940, 0.3475),
    (0.935, 0.3475),
    (0.958, 0.352),
    (0.930, 0.352),
    (0.905, 0.190),
    (0.880, 0.205),
    (0.585, 0.688),
    (0.568, 0.688),
    (0.600, 0.688),
)
GAME_DIALOG_DISMISS_CONTENT_CHANGE_THRESHOLD = 6.0
DAILY_REQUIRED_DIALOG_CLOSE_CANDIDATE_RATIOS = (
    (0.842, 0.286),
    (0.852, 0.286),
    (0.832, 0.286),
    (0.842, 0.300),
)
# Candidate taps for closing/resetting the modal "魂兽森林" overlay when we drift into
# year-beast lists or other non-overview states.
#
# Important: these are only used when the dimmed modal overlay is detected; never tap
# them blindly on the normal game main page.
HUNT_BEAST_OVERLAY_CLOSE_CANDIDATE_RATIOS = (
    (0.9574, 0.1063),
    (0.9574, 0.0980),
    (0.946, 0.085),  # top-right close (X) on the forest overlay title bar
    (0.946, 0.092),
    (0.946, 0.078),
    (0.905, 0.190),  # common tooltip/dialog close (X) inside the overlay
    (0.880, 0.205),
)
HUNT_BEAST_OVERLAY_RETURN_RATIO = (0.082, 0.946)  # bottom-left "返回" button
HUNT_BEAST_OVERLAY_DISMISS_CONTENT_CHANGE_THRESHOLD = 6.0
DAILY_REQUIRED_REFERENCE_SCREENSHOT_NAME = "1.png"
DAILY_REQUIRED_REFERENCE_SCREENSHOT_RELATIVE_PATHS = (
    Path("task") / "1.png",
    Path("failures") / "scan_daily_required_visible_tasks_attempt1_current_20260404_215338_322258.png",
)
DAILY_REQUIRED_ROW_TEMPLATE_BOXES = {
    "hunt_beast_forest_task": (0.06, 0.226, 0.37, 0.294),
    "academy_trial_task": (0.06, 0.314, 0.37, 0.382),
    "slaying_city_task": (0.06, 0.401, 0.37, 0.469),
    "arena_task": (0.06, 0.489, 0.37, 0.557),
    "jingyang_mountains_task": (0.06, 0.576, 0.37, 0.644),
}
DAILY_REQUIRED_TASK_DISPLAY_NAMES = {
    "hunt_beast_forest_task": "魂兽森林",
    "academy_trial_task": "学院试炼",
    "slaying_city_task": "杀戮之都",
    "arena_task": "斗魂场",
    "jingyang_mountains_task": "景阳山脉",
}
DAILY_REQUIRED_KNOWN_TASK_KEYS = tuple(DAILY_REQUIRED_TASK_DISPLAY_NAMES.keys())
DAILY_REQUIRED_VISIBLE_SLOT_ROW_BOXES = (
    (0.06, 0.226, 0.37, 0.294),
    (0.06, 0.314, 0.37, 0.382),
    (0.06, 0.401, 0.37, 0.469),
    (0.06, 0.489, 0.37, 0.557),
    (0.06, 0.576, 0.37, 0.644),
)
DAILY_REQUIRED_VISIBLE_SLOT_BUTTON_BOXES = (
    (0.654, 0.295, 0.861, 0.327),
    (0.654, 0.380, 0.861, 0.412),
    (0.654, 0.464, 0.861, 0.497),
    (0.654, 0.549, 0.861, 0.582),
    (0.654, 0.634, 0.861, 0.666),
)
DAILY_REQUIRED_ROW_MATCH_MAX_SCORE = 55.0
DAILY_REQUIRED_ROW_SIGNATURE_RELATIVE_BOX = (0.0, 0.0, 0.86, 0.56)
DAILY_REQUIRED_ROW_PRESENCE_RELATIVE_BOX = (0.0, 0.0, 0.72, 0.70)
DAILY_REQUIRED_LIST_CONTENT_BOX = (0.04, 0.21, 0.90, 0.78)
DAILY_REQUIRED_SCROLL_UP_START_RATIO = (0.50, 0.70)
DAILY_REQUIRED_SCROLL_UP_END_RATIO = (0.50, 0.34)
DAILY_REQUIRED_SCROLL_DOWN_START_RATIO = (0.50, 0.36)
DAILY_REQUIRED_SCROLL_DOWN_END_RATIO = (0.50, 0.74)
DAILY_REQUIRED_SCROLL_DURATION_MS = 260
DAILY_REQUIRED_SCROLL_CHANGE_THRESHOLD = 2.5
DAILY_REQUIRED_MAX_SCROLL_STEPS = 12
DAILY_REQUIRED_MAX_RETURN_ATTEMPTS = 5
DAILY_REQUIRED_ACTION_DELAY_SECONDS = 1.2
DAILY_REQUIRED_ROW_CHANGE_THRESHOLD = 4.0
DAILY_REQUIRED_GO_ARENA_WAIT_TIMEOUT_SECONDS = 12.0
DAILY_REQUIRED_GO_ARENA_POLL_INTERVAL_SECONDS = 1.0
ARENA_MATCH_BUTTON_SEARCH_BOX = (0.18, 0.80, 0.84, 0.96)
ARENA_MATCH_BUTTON_MIN_WIDTH = 180
ARENA_MATCH_BUTTON_MIN_HEIGHT = 50
ARENA_SETTLEMENT_BUTTON_SEARCH_BOX = (0.18, 0.54, 0.82, 0.88)
ARENA_SETTLEMENT_BUTTON_MIN_WIDTH = 180
ARENA_SETTLEMENT_BUTTON_MIN_HEIGHT = 50
ARENA_SETTLEMENT_TIMEOUT_SECONDS = 90.0
ARENA_SETTLEMENT_POLL_INTERVAL_SECONDS = 2.0
ARENA_MATCH_BUTTON_TAP_RATIOS = (
    (0.500, 0.846),
    (0.500, 0.855),
    (0.500, 0.836),
)
ARENA_HOME_TAB_RATIO = (0.288, 0.935)
ARENA_REWARD_HOME_TAB_CANDIDATE_RATIOS = (
    (0.288, 0.935),
    (0.252, 0.935),
    (0.216, 0.935),
    (0.288, 0.905),
    (0.252, 0.905),
)
ARENA_REWARD_CLOSE_CANDIDATE_RATIOS = (
    (0.9574, 0.1063),
    (0.9574, 0.0980),
    (0.9430, 0.1063),
    (0.9430, 0.0980),
)


@dataclass(frozen=True)
class ForestRegionConfig:
    key: str
    display_name: str
    anchor_target: str
    detail_swipes: tuple[tuple[int, int, int, int], ...] = ()
    supports_direct_detail_start: bool = False
    challenge_button_search_box: tuple[float, float, float, float] = (
        ACTIVE_CHALLENGE_BUTTON_SEARCH_BOX
    )
    challenge_tap_ratio: tuple[float, float] | None = None
    detail_toggle_ratio: tuple[float, float] | None = None


FOREST_REGION_CONFIGS = {
    "year_3300": ForestRegionConfig(
        key="year_3300",
        display_name="3300年魂兽",
        anchor_target="3300",
        detail_swipes=(
            (540, 1650, 540, 900),
            (540, 1550, 540, 780),
            (540, 1450, 540, 700),
            (540, 1450, 540, 700),
        ),
    ),
    "angel_realm": ForestRegionConfig(
        key="angel_realm",
        display_name="天使之境",
        anchor_target="angel_realm",
        supports_direct_detail_start=True,
        # Narrow to the actual challenge button to avoid false positives on item icons.
        challenge_button_search_box=CHALLENGE_BUTTON_BOX,
        challenge_tap_ratio=(0.4935, 0.5992),
        detail_toggle_ratio=(0.4917, 0.4975),
    ),
    "luosha_realm": ForestRegionConfig(
        key="luosha_realm",
        display_name="罗刹之境",
        anchor_target="luosha_realm",
        supports_direct_detail_start=True,
        challenge_button_search_box=CHALLENGE_BUTTON_BOX,
        challenge_tap_ratio=(0.4935, 0.5992),
        detail_toggle_ratio=(0.4917, 0.5646),
    ),
    "sea_god_realm": ForestRegionConfig(
        key="sea_god_realm",
        display_name="海神之境",
        anchor_target="sea_god_realm",
        supports_direct_detail_start=True,
        challenge_button_search_box=CHALLENGE_BUTTON_BOX,
        challenge_tap_ratio=(0.4935, 0.5992),
        # Deprecated: return-to-overview is now handled via dynamic anchor-based tapping.
        detail_toggle_ratio=(0.4917, 0.6317),
    ),
}


@dataclass(frozen=True)
class ActionResult:
    label: str
    success: bool
    attempts: int
    last_error: str | None = None


@dataclass(frozen=True)
class ForestChallengeResult:
    region_key: str
    region_name: str
    success: bool
    attempts: int
    detail_screenshot_path: str | None = None
    challenge_screenshot_path: str | None = None
    transition_screenshot_path: str | None = None
    battle_screenshot_path: str | None = None
    victory_screenshot_path: str | None = None
    reward_crop_path: str | None = None
    after_confirm_screenshot_path: str | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class RealmWatchResult:
    success: bool
    loops: int
    completed_regions: tuple[str, ...]
    challenge_results: tuple[ForestChallengeResult, ...] = ()
    last_error: str | None = None


@dataclass(frozen=True)
class EnterGameMainResult:
    success: bool
    attempts: int
    final_page: str
    steps: tuple[str, ...] = ()
    screenshot_path: str | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class DailyRequiredTaskRow:
    slot_index: int
    task_key: str
    display_name: str
    button_state: str
    button_center: tuple[int, int]
    match_score: float
    fingerprint: str
    visible: bool = True


@dataclass(frozen=True)
class DailyRequiredScanResult:
    success: bool
    tasks: tuple[DailyRequiredTaskRow, ...] = ()
    screenshot_path: str | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class DailyRequiredTaskExecution:
    task_key: str
    display_name: str
    fingerprint: str
    action: str
    success: bool
    final_page: str
    before_screenshot_path: str | None = None
    after_screenshot_path: str | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class DailyRequiredPhase1Result:
    success: bool
    executions: tuple[DailyRequiredTaskExecution, ...] = ()
    pending_go_tasks: tuple[DailyRequiredTaskRow, ...] = ()
    final_page: str = "unknown"
    last_error: str | None = None


@dataclass(frozen=True)
class ArenaMatchRunResult:
    run_index: int
    success: bool
    start_screenshot_path: str | None = None
    after_tap_screenshot_path: str | None = None
    settlement_screenshot_path: str | None = None
    after_confirm_screenshot_path: str | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class ArenaTaskResult:
    success: bool
    planned_runs: int
    completed_runs: int
    runs: tuple[ArenaMatchRunResult, ...] = ()
    final_page: str = "unknown"
    last_screenshot_path: str | None = None
    last_error: str | None = None


def tap_with_retry(
    device: AndroidDeviceClient,
    x: int,
    y: int,
    *,
    validator: Callable[[], bool],
    label: str,
    retries: int = 3,
    delay_seconds: float = 1.0,
    logger: logging.Logger | None = None,
) -> ActionResult:
    if retries < 1:
        raise ValueError("retries must be >= 1")

    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    paths = get_project_paths()
    paths.ensure()

    last_error: str | None = None

    for attempt in range(1, retries + 1):
        before_path = paths.failures_dir / f"{label}_attempt{attempt}_before.png"
        after_path = paths.failures_dir / f"{label}_attempt{attempt}_after.png"

        _safe_capture(device, before_path, runtime_logger)
        runtime_logger.info(
            "Tap attempt %s/%s for %s at (%s, %s)",
            attempt,
            retries,
            label,
            x,
            y,
        )

        try:
            device.tap(x, y)
            time.sleep(delay_seconds)
            _safe_capture(device, after_path, runtime_logger)
            if validator():
                return ActionResult(label=label, success=True, attempts=attempt)
            last_error = "state validation failed"
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            runtime_logger.exception("Tap attempt failed for %s", label)

        runtime_logger.warning(
            "Tap attempt %s/%s failed for %s. before=%s after=%s reason=%s",
            attempt,
            retries,
            label,
            before_path,
            after_path,
            last_error,
        )

    return ActionResult(
        label=label,
        success=False,
        attempts=retries,
        last_error=last_error,
    )


def _safe_capture(
    device: AndroidDeviceClient,
    destination,
    logger: logging.Logger,
) -> None:
    try:
        device.save_failure_screenshot(destination)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to capture debug screenshot %s: %s", destination, exc)


def tap_hunt_beast_entry(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    template_path: Path | str | None = None,
    retries: int = 3,
    delay_seconds: float = 1.2,
    logger: logging.Logger | None = None,
) -> ActionResult:
    if retries < 1:
        raise ValueError("retries must be >= 1")

    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    last_error: str | None = None
    label = "tap_hunt_beast_entry"

    for attempt in range(1, retries + 1):
        before_screenshot, before_ui_dump = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage="before",
            dump_ui=False,
            logger=runtime_logger,
        )
        before_page = detector.detect(before_screenshot, before_ui_dump)
        if before_page.page_name == HUNT_BEAST_FOREST_PAGE:
            runtime_logger.info(
                "Attempt %s/%s starts inside %s. Nothing else to do.",
                attempt,
                retries,
                HUNT_BEAST_FOREST_PAGE,
            )
            return ActionResult(label=label, success=True, attempts=attempt - 1)

        if before_page.page_name in KNOWN_WRONG_PAGES:
            last_error = f"entry is blocked by {before_page.page_name}"
            runtime_logger.warning(
                "Attempt %s/%s starts on %s. Pressing back before retry.",
                attempt,
                retries,
                before_page.page_name,
            )
            device.press_back()
            time.sleep(1.0)
            continue

        before_match = detector.locate_hunt_beast_entry(
            before_screenshot,
            template_path=template_path,
        )
        tap_candidates: list[tuple[str, tuple[int, int]]] = []
        if before_match.matched and before_match.center is not None:
            tap_candidates.append(("template", before_match.center))
        for index, ratio in enumerate(HUNT_BEAST_ENTRY_FALLBACK_RATIOS, start=1):
            tap_candidates.append(
                (f"fallback_ratio_{index}", _point_from_relative_ratio(before_screenshot, ratio))
            )
        if not before_match.matched and before_match.center is not None:
            tap_candidates.append(("template_low_confidence", before_match.center))

        if not tap_candidates:
            last_error = before_match.reason or "no tap candidate available"
            runtime_logger.warning(
                "Attempt %s/%s could not locate hunt beast entry. score=%.2f reason=%s screenshot=%s",
                attempt,
                retries,
                before_match.score,
                last_error,
                before_screenshot,
            )
            continue

        runtime_logger.info(
            "Attempt %s/%s hunt-beast entry match summary: matched=%s score=%.2f center=%s bbox=%s scale=%s reason=%s",
            attempt,
            retries,
            before_match.matched,
            before_match.score,
            before_match.center,
            before_match.bbox,
            before_match.scale,
            before_match.reason,
        )

        for candidate_index, (candidate_label, (tap_x, tap_y)) in enumerate(
            tap_candidates, start=1
        ):
            runtime_logger.info(
                "Attempt %s/%s tapping hunt beast entry candidate %s/%s (%s) at (%s, %s)",
                attempt,
                retries,
                candidate_index,
                len(tap_candidates),
                candidate_label,
                tap_x,
                tap_y,
            )

            try:
                device.tap(tap_x, tap_y)
                time.sleep(delay_seconds)
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                runtime_logger.exception(
                    "Attempt %s/%s failed while tapping hunt beast entry (%s).",
                    attempt,
                    retries,
                    candidate_label,
                )
                continue

            after_screenshot, after_ui_dump = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage=f"after_{candidate_label}",
                dump_ui=False,
                logger=runtime_logger,
            )
            after_page = detector.detect(after_screenshot, after_ui_dump)
            content_change_score = detector.measure_content_change(
                before_screenshot,
                after_screenshot,
                crop_box=CONTENT_CHANGE_BOX,
            )
            anchor_match = _locate_forest_overview_anchor(after_screenshot)
            relaxed_anchor_match = _locate_forest_overview_anchor(
                after_screenshot,
                max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
            )

            runtime_logger.info(
                "Attempt %s/%s validation for %s. page=%s content_change=%.2f anchor=%s relaxed_anchor=%s",
                attempt,
                retries,
                candidate_label,
                after_page.page_name,
                content_change_score,
                anchor_match is not None,
                relaxed_anchor_match is not None,
            )

            if after_page.page_name == HUNT_BEAST_FOREST_PAGE or anchor_match is not None:
                return ActionResult(label=label, success=True, attempts=attempt)

            if (
                relaxed_anchor_match is not None
                and content_change_score >= 2.0
            ):
                # Some realm/forest screens slightly distort the anchor block so the
                # strict threshold may fail. If we see a relaxed anchor match plus a
                # meaningful content change, treat it as entering the forest flow.
                runtime_logger.info(
                    "Accepted relaxed forest anchor after %s (content_change=%.2f).",
                    candidate_label,
                    content_change_score,
                )
                return ActionResult(label=label, success=True, attempts=attempt)

            if after_page.page_name in KNOWN_WRONG_PAGES:
                last_error = f"opened wrong page: {after_page.page_name}"
                runtime_logger.warning(
                    "Attempt %s/%s opened %s after %s. Pressing back and retrying. after=%s",
                    attempt,
                    retries,
                    after_page.page_name,
                    candidate_label,
                    after_screenshot,
                )
                device.press_back()
                time.sleep(1.0)
                continue

            # If something changed a lot but we are not in the forest view, it likely opened
            # another menu. Go back before trying the next candidate.
            if (
                content_change_score >= CONTENT_CHANGE_SUCCESS_THRESHOLD
                and relaxed_anchor_match is None
            ):
                last_error = (
                    f"unexpected page after tap ({candidate_label}): "
                    f"page={after_page.page_name} content_change={content_change_score:.2f}"
                )
                runtime_logger.warning("%s. Pressing back before trying next candidate.", last_error)
                device.press_back()
                time.sleep(1.0)
                continue

            last_error = (
                f"tap did not change enough ({candidate_label}): content_change={content_change_score:.2f}"
            )

    return ActionResult(
        label=label,
        success=False,
        attempts=retries,
        last_error=last_error,
    )


def tap_daily_required_entry(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    template_path: Path | str | None = None,
    retries: int = 3,
    delay_seconds: float = 1.2,
    logger: logging.Logger | None = None,
) -> ActionResult:
    if retries < 1:
        raise ValueError("retries must be >= 1")

    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    last_error: str | None = None
    label = "tap_daily_required_entry"

    for attempt in range(1, retries + 1):
        before_screenshot, before_ui_dump = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage="before",
            dump_ui=False,
            logger=runtime_logger,
        )
        before_page = detector.detect(before_screenshot, before_ui_dump)
        if before_page.page_name == DAILY_REQUIRED_PAGE:
            runtime_logger.info(
                "Attempt %s/%s starts inside %s. Nothing else to do.",
                attempt,
                retries,
                DAILY_REQUIRED_PAGE,
            )
            return ActionResult(label=label, success=True, attempts=attempt - 1)

        if before_page.page_name in KNOWN_WRONG_PAGES:
            last_error = f"entry is blocked by {before_page.page_name}"
            runtime_logger.warning(
                "Attempt %s/%s starts on %s. Pressing back before retry.",
                attempt,
                retries,
                before_page.page_name,
            )
            device.press_back()
            time.sleep(1.0)
            continue

        hunt_match = detector.locate_hunt_beast_entry(
            before_screenshot,
            template_path=template_path,
        )
        tap_candidates: list[tuple[str, tuple[int, int]]] = []
        if hunt_match.center is not None:
            hunt_x, hunt_y = hunt_match.center
            with Image.open(before_screenshot) as screenshot_image:
                width, height = screenshot_image.size
            vertical_step = max(80, int(height * LEFT_RAIL_ENTRY_VERTICAL_STEP_RATIO))
            tap_candidates.append(
                (
                    "relative_to_hunt_beast",
                    (
                        max(0, min(width - 1, hunt_x)),
                        max(0, min(height - 1, hunt_y - vertical_step)),
                    ),
                )
            )

            if hunt_match.bbox is not None:
                left, top, right, bottom = hunt_match.bbox
                bbox_height = max(80, bottom - top)
                tap_candidates.append(
                    (
                        "relative_to_hunt_beast_bbox",
                        (
                            max(0, min(width - 1, (left + right) // 2)),
                            max(0, min(height - 1, ((top + bottom) // 2) - bbox_height)),
                        ),
                    )
                )

        for index, ratio in enumerate(DAILY_REQUIRED_ENTRY_FALLBACK_RATIOS, start=1):
            tap_candidates.append(
                (
                    f"fallback_ratio_{index}",
                    _point_from_relative_ratio(before_screenshot, ratio),
                )
            )

        if not tap_candidates:
            last_error = hunt_match.reason or "no tap candidate available"
            runtime_logger.warning(
                "Attempt %s/%s could not derive daily required entry from screenshot=%s reason=%s",
                attempt,
                retries,
                before_screenshot,
                last_error,
            )
            continue

        runtime_logger.info(
            "Attempt %s/%s daily-required anchor summary: hunt_matched=%s score=%.2f center=%s bbox=%s reason=%s",
            attempt,
            retries,
            hunt_match.matched,
            hunt_match.score,
            hunt_match.center,
            hunt_match.bbox,
            hunt_match.reason,
        )

        for candidate_index, (candidate_label, (tap_x, tap_y)) in enumerate(
            tap_candidates,
            start=1,
        ):
            runtime_logger.info(
                "Attempt %s/%s tapping daily-required entry candidate %s/%s (%s) at (%s, %s)",
                attempt,
                retries,
                candidate_index,
                len(tap_candidates),
                candidate_label,
                tap_x,
                tap_y,
            )

            try:
                device.tap(tap_x, tap_y)
                time.sleep(delay_seconds)
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                runtime_logger.exception(
                    "Attempt %s/%s failed while tapping daily-required entry (%s).",
                    attempt,
                    retries,
                    candidate_label,
                )
                continue

            after_screenshot, after_ui_dump = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage=f"after_{candidate_label}",
                dump_ui=False,
                logger=runtime_logger,
            )
            after_page = detector.detect(after_screenshot, after_ui_dump)
            content_change_score = detector.measure_content_change(
                before_screenshot,
                after_screenshot,
                crop_box=CONTENT_CHANGE_BOX,
            )

            runtime_logger.info(
                "Attempt %s/%s validation for %s. page=%s content_change=%.2f",
                attempt,
                retries,
                candidate_label,
                after_page.page_name,
                content_change_score,
            )

            if after_page.page_name == DAILY_REQUIRED_PAGE:
                return ActionResult(label=label, success=True, attempts=attempt)

            if after_page.page_name in KNOWN_WRONG_PAGES:
                last_error = f"opened wrong page: {after_page.page_name}"
                runtime_logger.warning(
                    "Attempt %s/%s opened %s after %s. Pressing back and retrying. after=%s",
                    attempt,
                    retries,
                    after_page.page_name,
                    candidate_label,
                    after_screenshot,
                )
                device.press_back()
                time.sleep(1.0)
                continue

            if content_change_score >= CONTENT_CHANGE_SUCCESS_THRESHOLD:
                last_error = (
                    f"unexpected page after tap ({candidate_label}): "
                    f"page={after_page.page_name} content_change={content_change_score:.2f}"
                )
                runtime_logger.warning(
                    "%s. Pressing back before trying next candidate.",
                    last_error,
                )
                device.press_back()
                time.sleep(1.0)
                continue

            last_error = (
                f"tap did not change enough ({candidate_label}): content_change={content_change_score:.2f}"
            )

    return ActionResult(
        label=label,
        success=False,
        attempts=retries,
        last_error=last_error,
    )


def scan_daily_required_visible_tasks(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
) -> DailyRequiredScanResult:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    screenshot_path, ui_dump_path = _capture_debug_state(
        device,
        paths,
        label="scan_daily_required_visible_tasks",
        attempt=1,
        stage="current",
        dump_ui=False,
        logger=runtime_logger,
    )
    current_page = detector.detect(screenshot_path, ui_dump_path)
    if current_page.page_name != DAILY_REQUIRED_PAGE:
        return DailyRequiredScanResult(
            success=False,
            screenshot_path=str(screenshot_path),
            last_error=f"not in {DAILY_REQUIRED_PAGE}: {current_page.page_name}",
        )

    if Image is None or ImageChops is None or ImageStat is None:
        return DailyRequiredScanResult(
            success=False,
            screenshot_path=str(screenshot_path),
            last_error="Pillow is unavailable.",
        )

    reference_screenshot_paths = [
        paths.artifacts_dir / relative_path
        for relative_path in DAILY_REQUIRED_REFERENCE_SCREENSHOT_RELATIVE_PATHS
        if (paths.artifacts_dir / relative_path).exists()
    ]
    if not reference_screenshot_paths:
        return DailyRequiredScanResult(
            success=False,
            screenshot_path=str(screenshot_path),
            last_error="no daily-required reference screenshots are available",
        )

    tasks: list[DailyRequiredTaskRow] = []
    with Image.open(screenshot_path) as screenshot_image:
        screenshot = screenshot_image.convert("RGB")
        reference_templates: list[tuple[str, "Image.Image"]] = []
        for reference_screenshot_path in reference_screenshot_paths:
            with Image.open(reference_screenshot_path) as reference_image:
                reference = reference_image.convert("RGB")
                for task_key, crop_box in DAILY_REQUIRED_ROW_TEMPLATE_BOXES.items():
                    reference_templates.append(
                        (
                            task_key,
                            _extract_daily_required_row_signature(
                                _crop_relative(reference, crop_box)
                            ),
                        )
                    )

        for slot_index, (row_box, button_box) in enumerate(
            zip(
                DAILY_REQUIRED_VISIBLE_SLOT_ROW_BOXES,
                DAILY_REQUIRED_VISIBLE_SLOT_BUTTON_BOXES,
            ),
            start=1,
        ):
            row_crop = _crop_relative(screenshot, row_box)
            if not _daily_required_row_present(row_crop):
                runtime_logger.info(
                    "Daily-required slot %s does not look like a populated row.",
                    slot_index,
                )
                continue
            button_crop = _crop_relative(screenshot, button_box)
            best_key, best_score = _match_daily_required_row(
                _extract_daily_required_row_signature(row_crop),
                reference_templates,
            )
            button_center = _box_center_from_relative(screenshot_path, button_box)
            button_state = _classify_daily_required_button(button_crop)
            fingerprint = _daily_required_row_fingerprint(row_crop)
            if best_key is None or best_score > DAILY_REQUIRED_ROW_MATCH_MAX_SCORE:
                runtime_logger.info(
                    "Daily-required slot %s is currently unknown to the template library. score=%.2f button=%s",
                    slot_index,
                    best_score,
                    button_state,
                )
                tasks.append(
                    DailyRequiredTaskRow(
                        slot_index=slot_index,
                        task_key=f"unknown_slot_{slot_index}",
                        display_name="unknown",
                        button_state=button_state,
                        button_center=button_center,
                        match_score=best_score,
                        fingerprint=fingerprint,
                    )
                )
                continue

            tasks.append(
                DailyRequiredTaskRow(
                    slot_index=slot_index,
                    task_key=best_key,
                    display_name=DAILY_REQUIRED_TASK_DISPLAY_NAMES[best_key],
                    button_state=button_state,
                    button_center=button_center,
                    match_score=best_score,
                    fingerprint=fingerprint,
                )
            )

    return DailyRequiredScanResult(
        success=True,
        tasks=tuple(tasks),
        screenshot_path=str(screenshot_path),
    )


def ensure_daily_required_page(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
) -> ActionResult:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    for attempt in range(1, DAILY_REQUIRED_MAX_RETURN_ATTEMPTS + 1):
        screenshot_path, ui_dump_path = _capture_debug_state(
            device,
            paths,
            label="ensure_daily_required_page",
            attempt=attempt,
            stage="probe",
            dump_ui=False,
            logger=runtime_logger,
        )
        current_page = detector.detect(screenshot_path, ui_dump_path).page_name
        if current_page == DAILY_REQUIRED_PAGE:
            return ActionResult(
                label="ensure_daily_required_page",
                success=True,
                attempts=attempt - 1,
            )

        if current_page == HUNT_BEAST_FOREST_PAGE:
            if _try_close_hunt_beast_overlay(
                device,
                screenshot_path,
                detector=detector,
                paths=paths,
                label="ensure_daily_required_page",
                attempt=attempt,
                logger=runtime_logger,
            ):
                continue

        if current_page == GAME_MAIN_ENTRY_PAGE:
            result = tap_daily_required_entry(
                device,
                page_detector=detector,
                retries=2,
                logger=runtime_logger,
            )
            if result.success:
                return ActionResult(
                    label="ensure_daily_required_page",
                    success=True,
                    attempts=attempt,
                )

        if current_page == "unknown" and _looks_like_game_main_canvas_page(screenshot_path):
            result = tap_daily_required_entry(
                device,
                page_detector=detector,
                retries=2,
                logger=runtime_logger,
            )
            if result.success:
                return ActionResult(
                    label="ensure_daily_required_page",
                    success=True,
                    attempts=attempt,
                )

        if current_page == "unknown":
            dismissed_screenshot = _try_dismiss_game_dialog_overlays(
                device,
                screenshot_path,
                detector=detector,
                paths=paths,
                label="ensure_daily_required_page",
                attempt=attempt,
                logger=runtime_logger,
            )
            if dismissed_screenshot is not None:
                dismissed_page = detector.detect(dismissed_screenshot).page_name
                if dismissed_page == GAME_MAIN_ENTRY_PAGE:
                    result = tap_daily_required_entry(
                        device,
                        page_detector=detector,
                        retries=2,
                        logger=runtime_logger,
                    )
                    if result.success:
                        return ActionResult(
                            label="ensure_daily_required_page",
                            success=True,
                            attempts=attempt,
                        )
                continue

        if current_page == "unknown":
            if _try_dismiss_daily_required_dialog_overlay(
                device,
                screenshot_path,
                detector=detector,
                logger=runtime_logger,
                attempt=attempt,
            ):
                continue

        device.press_back()
        time.sleep(1.0)
        PopupHandler(device, runtime_logger).dismiss_system_popups()

    return ActionResult(
        label="ensure_daily_required_page",
        success=False,
        attempts=DAILY_REQUIRED_MAX_RETURN_ATTEMPTS,
        last_error="failed to return to daily_required page",
    )


def scroll_daily_required_to_top(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
    max_steps: int = 6,
) -> bool:
    return _scroll_daily_required_list(
        device,
        direction="down",
        page_detector=page_detector,
        logger=logger,
        max_steps=max_steps,
    )


def scan_daily_required_all_tasks(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
) -> DailyRequiredScanResult:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)

    ensure_result = ensure_daily_required_page(
        device,
        page_detector=detector,
        logger=runtime_logger,
    )
    if not ensure_result.success:
        return DailyRequiredScanResult(
            success=False,
            last_error=ensure_result.last_error,
        )

    scroll_daily_required_to_top(
        device,
        page_detector=detector,
        logger=runtime_logger,
    )

    all_tasks: list[DailyRequiredTaskRow] = []
    seen_ids: set[str] = set()
    last_screenshot_path: str | None = None

    for _ in range(DAILY_REQUIRED_MAX_SCROLL_STEPS):
        visible_result = scan_daily_required_visible_tasks(
            device,
            page_detector=detector,
            logger=runtime_logger,
        )
        if not visible_result.success:
            return visible_result

        last_screenshot_path = visible_result.screenshot_path
        for task in visible_result.tasks:
            identity = _daily_required_task_identity(task)
            if identity in seen_ids:
                continue
            seen_ids.add(identity)
            all_tasks.append(task)

        if not _scroll_daily_required_list(
            device,
            direction="up",
            page_detector=detector,
            logger=runtime_logger,
            max_steps=1,
        ):
            break

    return DailyRequiredScanResult(
        success=True,
        tasks=tuple(all_tasks),
        screenshot_path=last_screenshot_path,
    )


def run_daily_required_phase1(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
    execute_go_tasks: bool = False,
) -> DailyRequiredPhase1Result:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)

    processed_ids: set[str] = set()
    executions: list[DailyRequiredTaskExecution] = []
    pending_go_by_identity: dict[str, DailyRequiredTaskRow] = {}
    stagnant_rounds = 0

    while stagnant_rounds < 2:
        ensure_result = ensure_daily_required_page(
            device,
            page_detector=detector,
            logger=runtime_logger,
        )
        if not ensure_result.success:
            return DailyRequiredPhase1Result(
                success=False,
                executions=tuple(executions),
                pending_go_tasks=tuple(pending_go_by_identity.values()),
                final_page="unknown",
                last_error=ensure_result.last_error,
            )

        scroll_daily_required_to_top(
            device,
            page_detector=detector,
            logger=runtime_logger,
        )

        executed_in_round = False
        reached_bottom = False
        round_tasks: list[DailyRequiredTaskRow] = []

        for _ in range(DAILY_REQUIRED_MAX_SCROLL_STEPS):
            visible_result = scan_daily_required_visible_tasks(
                device,
                page_detector=detector,
                logger=runtime_logger,
            )
            if not visible_result.success:
                return DailyRequiredPhase1Result(
                    success=False,
                    executions=tuple(executions),
                    pending_go_tasks=tuple(pending_go_by_identity.values()),
                    final_page="unknown",
                    last_error=visible_result.last_error,
                )

            for task in visible_result.tasks:
                identity = _daily_required_task_identity(task)
                if task.button_state == "go" and task.task_key in DAILY_REQUIRED_KNOWN_TASK_KEYS:
                    pending_go_by_identity[identity] = task
                if identity in processed_ids:
                    continue
                round_tasks.append(task)

            if not _scroll_daily_required_list(
                device,
                direction="up",
                page_detector=detector,
                logger=runtime_logger,
                max_steps=1,
            ):
                reached_bottom = True
                break

        selected_task = _select_daily_required_task_for_phase1(
            round_tasks,
            processed_ids=processed_ids,
            allow_go_execution=execute_go_tasks,
        )
        if selected_task is not None:
            execution = _execute_daily_required_task_row(
                device,
                selected_task,
                page_detector=detector,
                logger=runtime_logger,
            )
            executions.append(execution)
            processed_ids.add(_daily_required_task_identity(selected_task))
            executed_in_round = True

        if executed_in_round:
            stagnant_rounds = 0
            continue

        if reached_bottom:
            stagnant_rounds += 1
        else:
            stagnant_rounds += 1

    final_result = ensure_daily_required_page(
        device,
        page_detector=detector,
        logger=runtime_logger,
    )
    return DailyRequiredPhase1Result(
        success=final_result.success,
        executions=tuple(executions),
        pending_go_tasks=tuple(pending_go_by_identity.values()),
        final_page=DAILY_REQUIRED_PAGE if final_result.success else "unknown",
        last_error=final_result.last_error,
    )


def execute_daily_required_task_by_key(
    device: AndroidDeviceClient,
    *,
    task_key: str,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
) -> DailyRequiredTaskExecution:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)

    target_task = DailyRequiredTaskRow(
        slot_index=0,
        task_key=task_key,
        display_name=DAILY_REQUIRED_TASK_DISPLAY_NAMES.get(task_key, task_key),
        button_state="unknown",
        button_center=(0, 0),
        match_score=0.0,
        fingerprint=f"manual:{task_key}",
    )
    live_task = _locate_daily_required_task_for_execution(
        device,
        target_task,
        page_detector=detector,
        logger=runtime_logger,
    )
    if live_task is None:
        return DailyRequiredTaskExecution(
            task_key=task_key,
            display_name=target_task.display_name,
            fingerprint=target_task.fingerprint,
            action="skip",
            success=False,
            final_page=DAILY_REQUIRED_PAGE,
            last_error=f"task not found: {task_key}",
        )

    return _execute_daily_required_task_row(
        device,
        live_task,
        page_detector=detector,
        logger=runtime_logger,
    )


def tap_arena_match_opponent(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
) -> ActionResult:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    before_screenshot, before_ui_dump = _capture_debug_state(
        device,
        paths,
        label="tap_arena_match_opponent",
        attempt=1,
        stage="before",
        dump_ui=False,
        logger=runtime_logger,
    )
    before_page = detector.detect(before_screenshot, before_ui_dump).page_name
    if not _looks_like_arena_page(before_screenshot) or _looks_like_arena_reward_page(before_screenshot):
        restore_result = _open_arena_home_from_current_page(
            device,
            page_detector=detector,
            logger=runtime_logger,
        )
        if not restore_result["success"]:
            return ActionResult(
                label="tap_arena_match_opponent",
                success=False,
                attempts=0,
                last_error=restore_result["last_error"],
            )
        before_screenshot = Path(restore_result["screenshot_path"])
        before_page = str(restore_result["final_page"])

    last_error = "arena match button tap did not visibly change the page"
    candidate_points: list[tuple[int, int]] = []
    detected_button = _locate_arena_match_button(before_screenshot)
    if detected_button is not None:
        candidate_points.append(detected_button["center"])
    for tap_ratio in ARENA_MATCH_BUTTON_TAP_RATIOS:
        candidate_point = _point_from_relative_ratio(before_screenshot, tap_ratio)
        if candidate_point not in candidate_points:
            candidate_points.append(candidate_point)

    for attempt, tap_point in enumerate(candidate_points, start=1):
        runtime_logger.info(
            "Tapping arena match button candidate %s/%s at %s",
            attempt,
            len(candidate_points),
            tap_point,
        )
        device.tap(*tap_point)
        time.sleep(1.2)

        after_screenshot, after_ui_dump = _capture_debug_state(
            device,
            paths,
            label="tap_arena_match_opponent",
            attempt=attempt,
            stage="after",
            dump_ui=False,
            logger=runtime_logger,
        )
        after_page = detector.detect(after_screenshot, after_ui_dump).page_name
        content_change = detector.measure_content_change(
            before_screenshot,
            after_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        runtime_logger.info(
            "Arena match tap candidate %s/%s after_page=%s content_change=%.2f",
            attempt,
            len(candidate_points),
            after_page,
            content_change,
        )
        if _looks_like_arena_reward_page(after_screenshot):
            last_error = "arena match tap opened the reward page instead of matchmaking"
            break
        if content_change >= DAILY_REQUIRED_ROW_CHANGE_THRESHOLD or not _looks_like_arena_page(
            after_screenshot
        ):
            return ActionResult(
                label="tap_arena_match_opponent",
                success=True,
                attempts=attempt,
            )
        last_error = (
            f"arena match button candidate {attempt} did not change the page "
            f"(content_change={content_change:.2f})"
        )

    return ActionResult(
        label="tap_arena_match_opponent",
        success=False,
        attempts=len(candidate_points),
        last_error=last_error,
    )


def run_daily_required_arena_task(
    device: AndroidDeviceClient,
    *,
    max_runs: int = 10,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
) -> ArenaTaskResult:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    if max_runs < 1:
        raise ValueError("max_runs must be >= 1")

    run_results: list[ArenaMatchRunResult] = []
    final_page = "unknown"
    last_screenshot_path: str | None = None

    for run_index in range(1, max_runs + 1):
        arena_home_result = _open_arena_home_from_current_page(
            device,
            page_detector=detector,
            logger=runtime_logger,
        )
        if not arena_home_result["success"]:
            return ArenaTaskResult(
                success=False,
                planned_runs=max_runs,
                completed_runs=len([item for item in run_results if item.success]),
                runs=tuple(run_results),
                final_page=str(arena_home_result["final_page"]),
                last_screenshot_path=arena_home_result["screenshot_path"],
                last_error=arena_home_result["last_error"],
            )

        start_screenshot_path = str(arena_home_result["screenshot_path"])
        tap_result = tap_arena_match_opponent(
            device,
            page_detector=detector,
            logger=runtime_logger,
        )
        after_tap_screenshot, after_tap_ui_dump = _capture_debug_state(
            device,
            paths,
            label="run_daily_required_arena_task",
            attempt=run_index,
            stage="after_match_tap",
            dump_ui=False,
            logger=runtime_logger,
        )
        after_tap_page = detector.detect(after_tap_screenshot, after_tap_ui_dump).page_name
        last_screenshot_path = str(after_tap_screenshot)
        final_page = after_tap_page
        if not tap_result.success:
            run_results.append(
                ArenaMatchRunResult(
                    run_index=run_index,
                    success=False,
                    start_screenshot_path=start_screenshot_path,
                    after_tap_screenshot_path=str(after_tap_screenshot),
                    last_error=tap_result.last_error or "failed to tap arena match button",
                )
            )
            return ArenaTaskResult(
                success=False,
                planned_runs=max_runs,
                completed_runs=len([item for item in run_results if item.success]),
                runs=tuple(run_results),
                final_page=final_page,
                last_screenshot_path=last_screenshot_path,
                last_error=tap_result.last_error,
            )

        settlement_result = _wait_for_arena_settlement(
            device,
            initial_screenshot=after_tap_screenshot,
            page_detector=detector,
            logger=runtime_logger,
            run_index=run_index,
        )
        last_screenshot_path = settlement_result["screenshot_path"]
        final_page = str(settlement_result["final_page"])
        if not settlement_result["success"]:
            run_results.append(
                ArenaMatchRunResult(
                    run_index=run_index,
                    success=False,
                    start_screenshot_path=start_screenshot_path,
                    after_tap_screenshot_path=str(after_tap_screenshot),
                    settlement_screenshot_path=settlement_result["screenshot_path"],
                    last_error=settlement_result["last_error"],
                )
            )
            return ArenaTaskResult(
                success=False,
                planned_runs=max_runs,
                completed_runs=len([item for item in run_results if item.success]),
                runs=tuple(run_results),
                final_page=final_page,
                last_screenshot_path=last_screenshot_path,
                last_error=settlement_result["last_error"],
            )

        runtime_logger.info(
            "Arena run %s/%s settlement button detected at %s screenshot=%s",
            run_index,
            max_runs,
            settlement_result["confirm_button"]["center"],
            settlement_result["screenshot_path"],
        )
        device.tap(*settlement_result["confirm_button"]["center"])
        time.sleep(1.5)

        after_confirm_screenshot, after_confirm_ui_dump = _capture_debug_state(
            device,
            paths,
            label="run_daily_required_arena_task",
            attempt=run_index,
            stage="after_confirm",
            dump_ui=False,
            logger=runtime_logger,
        )
        final_page = detector.detect(after_confirm_screenshot, after_confirm_ui_dump).page_name
        last_screenshot_path = str(after_confirm_screenshot)
        run_results.append(
            ArenaMatchRunResult(
                run_index=run_index,
                success=True,
                start_screenshot_path=start_screenshot_path,
                after_tap_screenshot_path=str(after_tap_screenshot),
                settlement_screenshot_path=settlement_result["screenshot_path"],
                after_confirm_screenshot_path=str(after_confirm_screenshot),
            )
        )

    return ArenaTaskResult(
        success=True,
        planned_runs=max_runs,
        completed_runs=len(run_results),
        runs=tuple(run_results),
        final_page=final_page,
        last_screenshot_path=last_screenshot_path,
    )


def _locate_arena_match_button(
    screenshot_path: Path,
) -> dict[str, object] | None:
    return _locate_yellow_button_component(
        screenshot_path,
        ARENA_MATCH_BUTTON_SEARCH_BOX,
        min_width=ARENA_MATCH_BUTTON_MIN_WIDTH,
        min_height=ARENA_MATCH_BUTTON_MIN_HEIGHT,
    )


def _locate_arena_settlement_confirm_button(
    screenshot_path: Path,
) -> dict[str, object] | None:
    return _locate_yellow_button_component(
        screenshot_path,
        ARENA_SETTLEMENT_BUTTON_SEARCH_BOX,
        min_width=ARENA_SETTLEMENT_BUTTON_MIN_WIDTH,
        min_height=ARENA_SETTLEMENT_BUTTON_MIN_HEIGHT,
    )


def _looks_like_arena_settlement_page(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False
    if _looks_like_arena_page(screenshot_path) or _looks_like_arena_reward_page(screenshot_path):
        return False

    confirm_button = _locate_arena_settlement_confirm_button(screenshot_path)
    if confirm_button is None:
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            panel_crop = _crop_relative(screenshot, (0.18, 0.10, 0.82, 0.86))
            panel_stat = ImageStat.Stat(panel_crop)
    except Exception:  # noqa: BLE001
        return False

    panel_mean = sum(panel_stat.mean) / 3.0
    panel_std = sum(panel_stat.stddev) / 3.0
    return 35.0 <= panel_mean <= 185.0 and panel_std >= 18.0


def _restore_arena_home_from_reward_page(
    device: AndroidDeviceClient,
    reward_screenshot: Path,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> dict[str, object]:
    paths = get_project_paths()
    paths.ensure()

    for attempt, ratio in enumerate(ARENA_REWARD_HOME_TAB_CANDIDATE_RATIOS, start=1):
        tap_point = _point_from_relative_ratio(reward_screenshot, ratio)
        logger.info(
            "Trying arena reward home-tab candidate %s/%s at %s",
            attempt,
            len(ARENA_REWARD_HOME_TAB_CANDIDATE_RATIOS),
            tap_point,
        )
        device.tap(*tap_point)
        time.sleep(1.0)
        after_screenshot, after_ui_dump = _capture_debug_state(
            device,
            paths,
            label="restore_arena_home_from_reward",
            attempt=attempt,
            stage="home_tab",
            dump_ui=False,
            logger=logger,
        )
        after_page = page_detector.detect(after_screenshot, after_ui_dump).page_name
        if _looks_like_arena_page(after_screenshot) and not _looks_like_arena_reward_page(
            after_screenshot
        ):
            return {
                "success": True,
                "screenshot_path": str(after_screenshot),
                "final_page": after_page,
                "last_error": None,
            }
        if not _looks_like_arena_reward_page(after_screenshot):
            return {
                "success": False,
                "screenshot_path": str(after_screenshot),
                "final_page": after_page,
                "last_error": "left arena reward page but did not reach arena home",
            }

    for attempt, ratio in enumerate(ARENA_REWARD_CLOSE_CANDIDATE_RATIOS, start=1):
        tap_point = _point_from_relative_ratio(reward_screenshot, ratio)
        logger.info(
            "Trying arena reward close candidate %s/%s at %s",
            attempt,
            len(ARENA_REWARD_CLOSE_CANDIDATE_RATIOS),
            tap_point,
        )
        device.tap(*tap_point)
        time.sleep(1.0)
        after_screenshot, after_ui_dump = _capture_debug_state(
            device,
            paths,
            label="restore_arena_home_from_reward",
            attempt=attempt,
            stage="close",
            dump_ui=False,
            logger=logger,
        )
        after_page = page_detector.detect(after_screenshot, after_ui_dump).page_name
        if _looks_like_arena_page(after_screenshot) and not _looks_like_arena_reward_page(
            after_screenshot
        ):
            return {
                "success": True,
                "screenshot_path": str(after_screenshot),
                "final_page": after_page,
                "last_error": None,
            }
        if not _looks_like_arena_reward_page(after_screenshot):
            return {
                "success": False,
                "screenshot_path": str(after_screenshot),
                "final_page": after_page,
                "last_error": "closed arena reward page to a non-arena page",
            }

    return {
        "success": False,
        "screenshot_path": str(reward_screenshot),
        "final_page": "unknown",
        "last_error": "failed to leave arena reward page",
    }


def _open_arena_home_from_task_row(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> dict[str, object]:
    paths = get_project_paths()
    paths.ensure()

    before_screenshot, before_ui_dump = _capture_debug_state(
        device,
        paths,
        label=f"daily_required_go_{task.task_key}",
        attempt=1,
        stage="before",
        dump_ui=False,
        logger=logger,
    )
    before_page = page_detector.detect(before_screenshot, before_ui_dump).page_name
    if before_page != DAILY_REQUIRED_PAGE:
        return {
            "success": False,
            "before": str(before_screenshot),
            "after": None,
            "final_page": before_page,
            "last_error": f"go started outside {DAILY_REQUIRED_PAGE}: {before_page}",
        }

    logger.info(
        "Entering arena task task_key=%s display_name=%s center=%s",
        task.task_key,
        task.display_name,
        task.button_center,
    )
    device.tap(*task.button_center)
    time.sleep(DAILY_REQUIRED_ACTION_DELAY_SECONDS)

    arena_screenshot, arena_ready = _wait_for_arena_match_button(
        device,
        page_detector=page_detector,
        logger=logger,
        label=f"daily_required_go_{task.task_key}",
    )
    after_page = page_detector.detect(arena_screenshot).page_name if arena_screenshot else "unknown"
    return {
        "success": arena_screenshot is not None and arena_ready,
        "before": str(before_screenshot),
        "after": str(arena_screenshot) if arena_screenshot else None,
        "final_page": after_page,
        "last_error": None if arena_screenshot is not None and arena_ready else "arena page did not expose a match button in time",
    }


def _open_arena_home_from_current_page(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> dict[str, object]:
    paths = get_project_paths()
    paths.ensure()

    probe_screenshot, probe_ui_dump = _capture_debug_state(
        device,
        paths,
        label="open_arena_home_from_current_page",
        attempt=1,
        stage="probe",
        dump_ui=False,
        logger=logger,
    )
    probe_page = page_detector.detect(probe_screenshot, probe_ui_dump).page_name
    if _looks_like_arena_page(probe_screenshot) and not _looks_like_arena_reward_page(probe_screenshot):
        return {
            "success": True,
            "screenshot_path": str(probe_screenshot),
            "final_page": probe_page,
            "last_error": None,
        }

    if _looks_like_arena_reward_page(probe_screenshot):
        restore_result = _restore_arena_home_from_reward_page(
            device,
            probe_screenshot,
            page_detector=page_detector,
            logger=logger,
        )
        if restore_result["success"]:
            return restore_result

    target_task = DailyRequiredTaskRow(
        slot_index=0,
        task_key="arena_task",
        display_name=DAILY_REQUIRED_TASK_DISPLAY_NAMES["arena_task"],
        button_state="go",
        button_center=(0, 0),
        match_score=0.0,
        fingerprint="manual:arena_task",
    )
    live_task = _locate_daily_required_task_for_execution(
        device,
        target_task,
        page_detector=page_detector,
        logger=logger,
    )
    if live_task is None:
        return {
            "success": False,
            "screenshot_path": str(probe_screenshot),
            "final_page": probe_page,
            "last_error": "failed to locate arena task in daily required page",
        }

    open_result = _open_arena_home_from_task_row(
        device,
        live_task,
        page_detector=page_detector,
        logger=logger,
    )
    return {
        "success": open_result["success"],
        "screenshot_path": open_result["after"] or open_result["before"],
        "final_page": open_result["final_page"],
        "last_error": open_result["last_error"],
    }


def _wait_for_arena_settlement(
    device: AndroidDeviceClient,
    *,
    initial_screenshot: Path,
    page_detector: PageDetector,
    logger: logging.Logger,
    run_index: int,
) -> dict[str, object]:
    paths = get_project_paths()
    paths.ensure()

    deadline = time.monotonic() + ARENA_SETTLEMENT_TIMEOUT_SECONDS
    current_screenshot = Path(initial_screenshot)
    final_page = page_detector.detect(current_screenshot).page_name

    while True:
        if _looks_like_arena_reward_page(current_screenshot):
            return {
                "success": False,
                "screenshot_path": str(current_screenshot),
                "final_page": final_page,
                "confirm_button": None,
                "last_error": "arena match flow drifted into reward page",
            }

        confirm_button = _locate_arena_settlement_confirm_button(current_screenshot)
        if confirm_button is not None and _looks_like_arena_settlement_page(current_screenshot):
            return {
                "success": True,
                "screenshot_path": str(current_screenshot),
                "final_page": final_page,
                "confirm_button": confirm_button,
                "last_error": None,
            }

        if time.monotonic() >= deadline:
            return {
                "success": False,
                "screenshot_path": str(current_screenshot),
                "final_page": final_page,
                "confirm_button": None,
                "last_error": f"did not reach arena settlement page within {ARENA_SETTLEMENT_TIMEOUT_SECONDS:.0f}s",
            }

        time.sleep(ARENA_SETTLEMENT_POLL_INTERVAL_SECONDS)
        current_screenshot, current_ui_dump = _capture_debug_state(
            device,
            paths,
            label="wait_for_arena_settlement",
            attempt=run_index,
            stage=f"poll_{int(time.monotonic())}",
            dump_ui=False,
            logger=logger,
        )
        final_page = page_detector.detect(current_screenshot, current_ui_dump).page_name


def challenge_forest_region(
    device: AndroidDeviceClient,
    *,
    region_key: str,
    page_detector: PageDetector | None = None,
    retries: int = 3,
    open_delay_seconds: float = DEFAULT_REGION_OPEN_DELAY_SECONDS,
    detail_scroll_delay_seconds: float = DEFAULT_DETAIL_SCROLL_DELAY_SECONDS,
    transition_delay_seconds: float = DEFAULT_TRANSITION_DELAY_SECONDS,
    battle_poll_interval_seconds: float = DEFAULT_BATTLE_POLL_INTERVAL_SECONDS,
    battle_timeout_seconds: float = DEFAULT_BATTLE_TIMEOUT_SECONDS,
    logger: logging.Logger | None = None,
) -> ForestChallengeResult:
    if retries < 1:
        raise ValueError("retries must be >= 1")

    region_config = FOREST_REGION_CONFIGS.get(region_key)
    if region_config is None:
        supported = ", ".join(sorted(FOREST_REGION_CONFIGS))
        raise ValueError(
            f"Unsupported forest region '{region_key}'. Supported regions: {supported}"
        )

    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    last_error: str | None = None
    detail_screenshot_path: str | None = None
    challenge_screenshot_path: str | None = None
    transition_screenshot_path: str | None = None
    battle_screenshot_path: str | None = None
    victory_screenshot_path: str | None = None
    reward_crop_path: str | None = None
    after_confirm_screenshot_path: str | None = None
    label = f"challenge_{region_config.key}"

    for attempt in range(1, retries + 1):
        overview_screenshot, overview_ui_dump = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage="overview",
            logger=runtime_logger,
        )
        current_page = detector.detect(overview_screenshot, overview_ui_dump)
        if current_page.page_name in KNOWN_WRONG_PAGES:
            last_error = (
                f"forest region selection is blocked by {current_page.page_name}"
            )
            runtime_logger.warning(
                "Attempt %s/%s starts on %s. Pressing back before retry.",
                attempt,
                retries,
                current_page.page_name,
            )
            device.press_back()
            time.sleep(0.9)
            continue

        detail_screenshot = overview_screenshot
        challenge_button = None
        if region_config.supports_direct_detail_start:
            challenge_button = _locate_active_challenge_button(
                overview_screenshot,
                search_box=region_config.challenge_button_search_box,
            )
            if challenge_button is not None:
                detail_screenshot_path = str(overview_screenshot)
                runtime_logger.info(
                    "Attempt %s/%s starts inside %s detail page. Reusing current screen.",
                    attempt,
                    retries,
                    region_config.display_name,
                )

        if challenge_button is None:
            region_center = _locate_forest_region_center(
                overview_screenshot,
                region_config,
            )
            if region_center is None:
                last_error = (
                    f"could not locate region center for {region_config.display_name}"
                )
                runtime_logger.warning(
                    "Attempt %s/%s could not derive region center for %s from overview screenshot=%s",
                    attempt,
                    retries,
                    region_config.display_name,
                    overview_screenshot,
                )
                continue

            runtime_logger.info(
                "Attempt %s/%s tapping %s at (%s, %s)",
                attempt,
                retries,
                region_config.display_name,
                region_center[0],
                region_center[1],
            )
            device.tap(*region_center)
            time.sleep(open_delay_seconds)

            detail_screenshot, detail_ui_dump = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage="detail",
                logger=runtime_logger,
            )
            detail_screenshot_path = str(detail_screenshot)
            detail_page = detector.detect(detail_screenshot, detail_ui_dump)
            if detail_page.page_name in KNOWN_WRONG_PAGES:
                last_error = f"opened wrong page: {detail_page.page_name}"
                runtime_logger.warning(last_error)
                device.press_back()
                time.sleep(0.8)
                continue

            challenge_button = _locate_active_challenge_button(
                detail_screenshot,
                search_box=region_config.challenge_button_search_box,
            )

        for swipe_index, swipe_coords in enumerate(region_config.detail_swipes, start=1):
            if challenge_button is not None:
                break

            runtime_logger.info(
                "Attempt %s/%s swiping detail content for %s: %s",
                attempt,
                retries,
                region_config.display_name,
                swipe_coords,
            )
            device.swipe(
                swipe_coords[0],
                swipe_coords[1],
                swipe_coords[2],
                swipe_coords[3],
                duration_ms=150,
            )
            time.sleep(detail_scroll_delay_seconds)
            detail_screenshot, _ = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage=f"detail_swipe{swipe_index}",
                logger=runtime_logger,
            )
            detail_screenshot_path = str(detail_screenshot)
            challenge_button = _locate_active_challenge_button(
                detail_screenshot,
                search_box=region_config.challenge_button_search_box,
            )

        if region_config.challenge_tap_ratio is not None and challenge_button is not None:
            # Use a stable tap point once the button is confirmed active.
            challenge_button = {
                "center": _point_from_relative_ratio(
                    detail_screenshot,
                    region_config.challenge_tap_ratio,
                )
            }

        if challenge_button is None:
            last_error = (
                f"no active challenge button found for {region_config.display_name}"
            )
            runtime_logger.warning(
                "Attempt %s/%s could not find an active challenge button on %s",
                attempt,
                retries,
                detail_screenshot,
            )
            continue

        challenge_screenshot_path = str(detail_screenshot)
        runtime_logger.info(
            "Attempt %s/%s found active challenge button for %s at %s",
            attempt,
            retries,
            region_config.display_name,
            challenge_button["center"],
        )
        device.tap(*challenge_button["center"])
        time.sleep(transition_delay_seconds)

        transition_screenshot, transition_ui_dump = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage="transition",
            logger=runtime_logger,
        )
        transition_screenshot_path = str(transition_screenshot)
        transition_page = detector.detect(transition_screenshot, transition_ui_dump)
        transition_change = detector.measure_content_change(
            detail_screenshot,
            transition_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        if (
            _locate_active_challenge_button(
                transition_screenshot,
                search_box=region_config.challenge_button_search_box,
            )
            is not None
            and transition_page.page_name == HUNT_BEAST_FOREST_PAGE
            and transition_change < CONTENT_CHANGE_SUCCESS_THRESHOLD
        ):
            last_error = (
                f"challenge tap did not leave the region detail for "
                f"{region_config.display_name}; content_change={transition_change:.2f}"
            )
            runtime_logger.warning(last_error)
            continue

        battle_screenshot, victory_screenshot, confirm_button = _wait_for_victory_dialog(
            device,
            paths,
            label=label,
            logger=runtime_logger,
            initial_screenshot=transition_screenshot,
            poll_interval_seconds=battle_poll_interval_seconds,
            timeout_seconds=battle_timeout_seconds,
        )
        battle_screenshot_path = str(battle_screenshot) if battle_screenshot else None
        if victory_screenshot is None or confirm_button is None:
            last_error = (
                f"did not reach victory dialog for {region_config.display_name} "
                f"within {battle_timeout_seconds:.0f}s"
            )
            runtime_logger.warning(last_error)
            return ForestChallengeResult(
                region_key=region_config.key,
                region_name=region_config.display_name,
                success=False,
                attempts=attempt,
                detail_screenshot_path=detail_screenshot_path,
                challenge_screenshot_path=challenge_screenshot_path,
                transition_screenshot_path=transition_screenshot_path,
                battle_screenshot_path=battle_screenshot_path,
                last_error=last_error,
            )

        victory_screenshot_path = str(victory_screenshot)
        reward_crop = _save_victory_reward_crop(
            victory_screenshot,
            paths,
            label=label,
        )
        reward_crop_path = str(reward_crop)

        runtime_logger.info(
            "Attempt %s/%s found victory confirm button for %s at %s",
            attempt,
            retries,
            region_config.display_name,
            confirm_button["center"],
        )
        device.tap(*confirm_button["center"])
        time.sleep(1.5)

        after_confirm_screenshot, _ = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage="after_confirm",
            logger=runtime_logger,
        )
        after_confirm_screenshot_path = str(after_confirm_screenshot)

        return ForestChallengeResult(
            region_key=region_config.key,
            region_name=region_config.display_name,
            success=True,
            attempts=attempt,
            detail_screenshot_path=detail_screenshot_path,
            challenge_screenshot_path=challenge_screenshot_path,
            transition_screenshot_path=transition_screenshot_path,
            battle_screenshot_path=battle_screenshot_path,
            victory_screenshot_path=victory_screenshot_path,
            reward_crop_path=reward_crop_path,
            after_confirm_screenshot_path=after_confirm_screenshot_path,
        )

    return ForestChallengeResult(
        region_key=region_config.key,
        region_name=region_config.display_name,
        success=False,
        attempts=retries,
        detail_screenshot_path=detail_screenshot_path,
        challenge_screenshot_path=challenge_screenshot_path,
        transition_screenshot_path=transition_screenshot_path,
        battle_screenshot_path=battle_screenshot_path,
        victory_screenshot_path=victory_screenshot_path,
        reward_crop_path=reward_crop_path,
        after_confirm_screenshot_path=after_confirm_screenshot_path,
        last_error=last_error,
    )


def challenge_year_3300_beast(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    retries: int = 3,
    logger: logging.Logger | None = None,
) -> ForestChallengeResult:
    return challenge_forest_region(
        device,
        region_key="year_3300",
        page_detector=page_detector,
        retries=retries,
        logger=logger,
    )


def watch_realm_refresh_and_fight(
    device: AndroidDeviceClient,
    *,
    region_keys: tuple[str, ...] = REALM_WATCH_PRIORITY,
    page_detector: PageDetector | None = None,
    popup_handler: PopupHandler | None = None,
    poll_interval_seconds: float = DEFAULT_REALM_WATCH_POLL_INTERVAL_SECONDS,
    top_priority_grace_seconds: float = DEFAULT_REALM_WATCH_TOP_PRIORITY_GRACE_SECONDS,
    top_priority_grace_poll_seconds: float = DEFAULT_REALM_WATCH_TOP_PRIORITY_GRACE_POLL_SECONDS,
    recheck_top_priority_before_lower_fight: bool = True,
    recheck_top_min_interval_seconds: float = 30.0,
    recheck_top_skip_if_remaining_seconds_gt: float = 60.0,
    prewake_seconds: float = 120.0,
    cooldown_seconds: float = 3600.0,
    timeout_seconds: float | None = None,
    logger: logging.Logger | None = None,
) -> RealmWatchResult:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()
    pending_regions = _normalize_realm_watch_keys(region_keys)
    loop_forever = timeout_seconds is None
    history_size = 60 if loop_forever else 200
    challenge_results: "deque[ForestChallengeResult]" = deque(maxlen=history_size)
    completed_regions: "deque[str]" = deque(maxlen=history_size)
    last_error: str | None = None
    started_at = time.monotonic()
    loop_count = 0
    # Tracks when we expect a realm to refresh again (monotonic timestamp), based on
    # successful fights in this process. Used as a heuristic to skip expensive
    # top-priority rechecks when the top realm is clearly far from refreshing.
    cooldown_deadlines: dict[str, float] = {}
    last_status_log_at = 0.0
    state_path = paths.artifacts_dir / "realm_watch_state.json"
    state_dirty = False

    def _load_state_deadlines() -> None:
        """Seed cooldown estimates from the last run (best-effort).

        We persist deadlines in wall-clock epoch seconds and convert to monotonic time
        for this process.
        """

        if not state_path.exists():
            return

        try:
            raw = state_path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except Exception as exc:  # noqa: BLE001
            runtime_logger.warning("Failed to load realm watch state from %s: %s", state_path, exc)
            return

        if not isinstance(data, dict):
            return

        realms = data.get("realms")
        if not isinstance(realms, dict):
            return

        now_epoch = time.time()
        now_mono = time.monotonic()
        for key in pending_regions:
            next_ready_at = realms.get(key)
            if isinstance(next_ready_at, dict):
                next_ready_at = next_ready_at.get("next_ready_at")
            if not isinstance(next_ready_at, (int, float)):
                continue
            remaining = float(next_ready_at) - now_epoch
            cooldown_deadlines[key] = now_mono + max(0.0, remaining)

        if cooldown_deadlines:
            runtime_logger.info(
                "Loaded realm cooldown estimates from %s: %s",
                state_path,
                ", ".join(sorted(cooldown_deadlines)),
            )

    def _persist_state_deadlines() -> None:
        nonlocal state_dirty
        if not state_dirty:
            return

        try:
            now_epoch = time.time()
            now_mono = time.monotonic()
            realms: dict[str, float] = {}
            for key, deadline in cooldown_deadlines.items():
                remaining = float(deadline - now_mono)
                realms[key] = now_epoch + max(0.0, remaining)

            payload = {
                "version": 1,
                "updated_at": now_epoch,
                "cooldown_seconds": float(cooldown_seconds),
                "realms": realms,
            }
            state_path.write_text(
                json.dumps(payload, ensure_ascii=True, indent=2),
                encoding="utf-8",
            )
            state_dirty = False
        except Exception as exc:  # noqa: BLE001
            runtime_logger.warning("Failed to persist realm watch state to %s: %s", state_path, exc)

    _load_state_deadlines()

    def _format_remaining(seconds: float) -> str:
        seconds_int = max(0, int(seconds))
        hours, remainder = divmod(seconds_int, 3600)
        minutes, secs = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _timeout_result() -> RealmWatchResult:
        err = last_error or f"realm watch timed out after {timeout_seconds:.0f}s"
        return RealmWatchResult(
            success=False,
            loops=loop_count,
            completed_regions=tuple(completed_regions),
            challenge_results=tuple(challenge_results),
            last_error=err,
        )

    while pending_regions:
        if timeout_seconds is not None and time.monotonic() - started_at >= timeout_seconds:
            return _timeout_result()

        loop_count += 1
        runtime_logger.info(
            "Realm watch loop %s started. pending_regions=%s",
            loop_count,
            pending_regions,
        )
        now_for_status = time.monotonic()
        if now_for_status - last_status_log_at >= 30.0 and cooldown_deadlines:
            status_parts: list[str] = []
            for key in pending_regions:
                deadline = cooldown_deadlines.get(key)
                if deadline is None:
                    continue
                region_name = FOREST_REGION_CONFIGS[key].display_name
                status_parts.append(f"{key}({region_name})~{_format_remaining(deadline - now_for_status)}")
            if status_parts:
                runtime_logger.info("Realm cooldown status (estimated): %s", ", ".join(status_parts))
                last_status_log_at = now_for_status
        overview_screenshot = _ensure_hunt_beast_forest_overview(
            device,
            page_detector=detector,
            popup_handler=popup_handler,
            logger=runtime_logger,
        )
        if overview_screenshot is None:
            last_error = "could not recover hunt beast forest overview"
            runtime_logger.warning(last_error)
            time.sleep(min(poll_interval_seconds, 3.0))
            continue

        challenged_any_region = False
        top_priority_key = pending_regions[0] if pending_regions else None
        top_priority_probed_at: float | None = None
        for region_key in tuple(pending_regions):
            if timeout_seconds is not None and time.monotonic() - started_at >= timeout_seconds:
                return _timeout_result()

            region_config = FOREST_REGION_CONFIGS[region_key]
            region_label = f"{region_config.key}({region_config.display_name})"
            detail_screenshot = _open_forest_region_detail(
                device,
                overview_screenshot,
                region_config=region_config,
                logger=runtime_logger,
            )
            if detail_screenshot is None:
                last_error = f"could not open {region_label} detail page"
                runtime_logger.warning(last_error)
                overview_screenshot = _ensure_hunt_beast_forest_overview(
                    device,
                    page_detector=detector,
                    popup_handler=popup_handler,
                    logger=runtime_logger,
                )
                if overview_screenshot is None:
                    last_error = (
                        last_error
                        or "could not recover hunt beast forest overview after open failure"
                    )
                    runtime_logger.warning(last_error)
                    break
                continue

            challenge_button = _locate_active_challenge_button(
                detail_screenshot,
                search_box=region_config.challenge_button_search_box,
            )
            if region_key == top_priority_key:
                top_priority_probed_at = time.monotonic()
            if challenge_button is None:
                if (
                    top_priority_key == region_key
                    and top_priority_grace_seconds > 0.0
                    and top_priority_grace_poll_seconds > 0.0
                ):
                    runtime_logger.info(
                        "%s is cooling down. Waiting up to %.1fs for a refresh (poll %.1fs).",
                        region_label,
                        top_priority_grace_seconds,
                        top_priority_grace_poll_seconds,
                    )
                    refreshed = _probe_realm_challengeable_with_grace(
                        device,
                        region_config=region_config,
                        grace_seconds=top_priority_grace_seconds,
                        poll_seconds=top_priority_grace_poll_seconds,
                        logger=runtime_logger,
                    )
                    if refreshed is not None:
                        detail_screenshot = refreshed
                        challenge_button = _locate_active_challenge_button(
                            detail_screenshot,
                            search_box=region_config.challenge_button_search_box,
                        )

                if challenge_button is None:
                    predicted_deadline = cooldown_deadlines.get(region_key)
                    if predicted_deadline is not None:
                        now_mono = time.monotonic()
                        remaining = predicted_deadline - now_mono
                        if remaining <= -5.0:
                            runtime_logger.info(
                                "%s is cooling down but predicted refresh time already passed by %.0fs. "
                                "Dropping stale cooldown estimate and falling back to short polling.",
                                region_label,
                                -remaining,
                            )
                            cooldown_deadlines.pop(region_key, None)
                            state_dirty = True
                            remaining = 0.0

                        if remaining > 0:
                            runtime_logger.info(
                                "%s is cooling down (estimated remaining %.0fs, based on cooldown_seconds=%.0fs).",
                                region_label,
                                remaining,
                                cooldown_seconds,
                            )
                    runtime_logger.info(
                        "%s is still cooling down. Switching to next realm.",
                        region_label,
                    )
                    # Fast path: return from the current realm detail screen back to the
                    # overview by tapping the same realm row again. If it fails, fall back
                    # to the heavier recovery routine.
                    returned = _return_from_realm_detail_to_overview(
                        device,
                        detail_screenshot,
                        region_config=region_config,
                        logger=runtime_logger,
                    )
                    overview_screenshot = returned or _ensure_hunt_beast_forest_overview(
                        device,
                        page_detector=detector,
                        popup_handler=popup_handler,
                        logger=runtime_logger,
                    )
                    if overview_screenshot is None:
                        last_error = "could not recover hunt beast forest overview after cooldown probe"
                        runtime_logger.warning(last_error)
                        break
                    continue

            if (
                recheck_top_priority_before_lower_fight
                and top_priority_key is not None
                and region_key != top_priority_key
                and top_priority_key in pending_regions
            ):
                top_config = FOREST_REGION_CONFIGS[top_priority_key]
                top_label = f"{top_config.key}({top_config.display_name})"
                now = time.monotonic()
                predicted_top_deadline = cooldown_deadlines.get(top_priority_key)
                predicted_top_remaining = (
                    (predicted_top_deadline - now)
                    if predicted_top_deadline is not None
                    else None
                )
                if (
                    top_priority_probed_at is not None
                    and (now - top_priority_probed_at) < recheck_top_min_interval_seconds
                ):
                    runtime_logger.info(
                        "%s is challengeable, but %s was already probed %.1fs ago (<%.1fs). "
                        "Skipping top-priority recheck to start quickly.",
                        region_label,
                        top_label,
                        now - top_priority_probed_at,
                        recheck_top_min_interval_seconds,
                    )
                elif (
                    predicted_top_remaining is not None
                    and predicted_top_remaining > recheck_top_skip_if_remaining_seconds_gt
                ):
                    runtime_logger.info(
                        "%s is challengeable, but %s is expected to refresh in %.0fs (>%.0fs). "
                        "Skipping top-priority recheck to start quickly.",
                        region_label,
                        top_label,
                        predicted_top_remaining,
                        recheck_top_skip_if_remaining_seconds_gt,
                    )
                else:
                    runtime_logger.info(
                        "%s is challengeable, but %s has higher priority. Rechecking %s before starting.",
                        region_label,
                        top_label,
                        top_label,
                    )
                    # Fast path: keep recheck bounded. A full recovery can take minutes on
                    # unstable overlay states, which defeats the purpose of reacting fast.
                    did_open_top_detail = False
                    overview_screenshot = _ensure_hunt_beast_forest_overview(
                        device,
                        page_detector=detector,
                        popup_handler=popup_handler,
                        retries=1,
                        logger=runtime_logger,
                    )
                    if overview_screenshot is None:
                        runtime_logger.warning(
                            "could not recover hunt beast forest overview before top-priority recheck. "
                            "Skipping recheck and starting %s immediately.",
                            region_label,
                        )
                    else:
                        top_detail = _open_forest_region_detail(
                            device,
                            overview_screenshot,
                            region_config=top_config,
                            logger=runtime_logger,
                        )
                        if top_detail is not None:
                            did_open_top_detail = True
                            top_button = _locate_active_challenge_button(
                                top_detail,
                                search_box=top_config.challenge_button_search_box,
                            )
                            if top_button is None and top_priority_grace_seconds > 0.0 and top_priority_grace_poll_seconds > 0.0:
                                runtime_logger.info(
                                    "%s is cooling on recheck. Waiting up to %.1fs for refresh (poll %.1fs).",
                                    top_label,
                                    top_priority_grace_seconds,
                                    top_priority_grace_poll_seconds,
                                )
                                refreshed = _probe_realm_challengeable_with_grace(
                                    device,
                                    region_config=top_config,
                                    grace_seconds=top_priority_grace_seconds,
                                    poll_seconds=top_priority_grace_poll_seconds,
                                    logger=runtime_logger,
                                )
                                if refreshed is not None:
                                    top_detail = refreshed
                                    top_button = _locate_active_challenge_button(
                                        top_detail,
                                        search_box=top_config.challenge_button_search_box,
                                    )

                            if top_button is not None:
                                runtime_logger.info(
                                    "%s refreshed while probing lower realms. Preempting to fight it first.",
                                    top_label,
                                )
                                challenge_result = challenge_forest_region(
                                    device,
                                    region_key=top_priority_key,
                                    page_detector=detector,
                                    retries=1,
                                    logger=runtime_logger,
                                )
                                challenge_results.append(challenge_result)
                                if challenge_result.success:
                                    completed_regions.append(top_priority_key)
                                    if not loop_forever and top_priority_key in pending_regions:
                                        pending_regions.remove(top_priority_key)
                                    challenged_any_region = True
                                    last_error = None
                                if cooldown_seconds > 0:
                                    cooldown_deadlines[top_priority_key] = time.monotonic() + cooldown_seconds
                                    state_dirty = True
                                    runtime_logger.info(
                                        "Recorded %s cooldown deadline in %.0fs (cooldown_seconds=%.0fs).",
                                        top_label,
                                        cooldown_seconds,
                                        cooldown_seconds,
                                    )
                                    runtime_logger.info(
                                        "%s challenge flow completed successfully.",
                                        top_label,
                                    )
                                else:
                                    last_error = challenge_result.last_error or (
                                        f"{top_label} challenge flow failed"
                                    )
                                    runtime_logger.warning(last_error)

                                if pending_regions:
                                    overview_screenshot = _ensure_hunt_beast_forest_overview(
                                        device,
                                        page_detector=detector,
                                        popup_handler=popup_handler,
                                        retries=1,
                                        logger=runtime_logger,
                                    )
                                    if overview_screenshot is None:
                                        last_error = "could not recover hunt beast forest overview after top-priority fight"
                                        runtime_logger.warning(last_error)
                                        break

                                # Restart the scanning loop with updated pending order.
                                top_priority_key = pending_regions[0] if pending_regions else None
                                break

                        if did_open_top_detail:
                            # We are currently on the top-priority realm detail page after recheck.
                            # Recover back to a stable overview before starting the lower-priority fight;
                            # otherwise the next `challenge_forest_region` may capture the wrong screen.
                            overview_screenshot = _ensure_hunt_beast_forest_overview(
                                device,
                                page_detector=detector,
                                popup_handler=popup_handler,
                                retries=1,
                                logger=runtime_logger,
                            )
                            if overview_screenshot is None:
                                last_error = "could not recover hunt beast forest overview after top-priority recheck"
                                runtime_logger.warning(last_error)
                                break

            runtime_logger.info(
                "%s is challengeable now. Starting challenge flow.",
                region_label,
            )
            challenge_result = challenge_forest_region(
                device,
                region_key=region_key,
                page_detector=detector,
                retries=1,
                logger=runtime_logger,
            )
            challenge_results.append(challenge_result)
            if challenge_result.success:
                completed_regions.append(region_key)
                if not loop_forever:
                    pending_regions.remove(region_key)
                challenged_any_region = True
                last_error = None
                if cooldown_seconds > 0:
                    cooldown_deadlines[region_key] = time.monotonic() + cooldown_seconds
                    state_dirty = True
                    runtime_logger.info(
                        "Recorded %s cooldown deadline in %.0fs (cooldown_seconds=%.0fs).",
                        region_label,
                        cooldown_seconds,
                        cooldown_seconds,
                    )
                runtime_logger.info(
                    "%s challenge flow completed successfully.",
                    region_label,
                )
            else:
                last_error = challenge_result.last_error or (
                    f"{region_label} challenge flow failed"
                )
                runtime_logger.warning(last_error)

            if pending_regions:
                overview_screenshot = _ensure_hunt_beast_forest_overview(
                    device,
                    page_detector=detector,
                    popup_handler=popup_handler,
                    logger=runtime_logger,
                )
                if overview_screenshot is None:
                    last_error = "could not recover hunt beast forest overview after fight"
                    runtime_logger.warning(last_error)
                    break

        if pending_regions and not challenged_any_region:
            if timeout_seconds is not None and time.monotonic() - started_at >= timeout_seconds:
                return _timeout_result()

            _persist_state_deadlines()

            sleep_seconds = poll_interval_seconds
            if loop_forever and cooldown_deadlines:
                known_deadlines = [
                    cooldown_deadlines[key]
                    for key in pending_regions
                    if key in cooldown_deadlines
                ]
                if len(known_deadlines) == len(pending_regions):
                    soonest_deadline = min(known_deadlines)
                    remaining = soonest_deadline - time.monotonic()
                    if remaining > max(0.0, prewake_seconds):
                        sleep_seconds = max(1.0, remaining - max(0.0, prewake_seconds))

            runtime_logger.info(
                "No realm refreshed in loop %s. Sleeping %.1fs before retry.",
                loop_count,
                sleep_seconds,
            )
            if timeout_seconds is not None:
                remaining = timeout_seconds - (time.monotonic() - started_at)
                if remaining <= 0:
                    return _timeout_result()
                sleep_seconds = min(sleep_seconds, remaining)
            time.sleep(sleep_seconds)

        _persist_state_deadlines()

    return RealmWatchResult(
        success=True,
        loops=loop_count,
        completed_regions=tuple(completed_regions),
        challenge_results=tuple(challenge_results),
        last_error=last_error,
    )


def _probe_realm_challengeable_with_grace(
    device: AndroidDeviceClient,
    *,
    region_config: ForestRegionConfig,
    grace_seconds: float,
    poll_seconds: float,
    logger: logging.Logger,
) -> Path | None:
    """Wait briefly on a realm detail screen to see if the challenge button becomes active.

    We avoid OCR and rely on the existing yellow-button component detector.
    Returns a fresh screenshot path when the button becomes active, otherwise None.
    """

    if grace_seconds <= 0.0 or poll_seconds <= 0.0:
        return None

    paths = get_project_paths()
    paths.ensure()
    detector = PageDetector(logger)
    deadline = time.monotonic() + grace_seconds
    probe_index = 0
    last_probe: Path | None = None

    while time.monotonic() < deadline:
        probe_index += 1
        time.sleep(poll_seconds)
        probe_path = (
            paths.screenshots_dir
            / f"{region_config.key}_detail_probe_grace{probe_index}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        try:
            device.screenshot(probe_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Grace probe screenshot failed for %s: %s", region_config.display_name, exc)
            return None
        last_probe = probe_path

        # If we drifted away from the hunt-beast overlay entirely, stop waiting.
        if detector.detect(probe_path).page_name in KNOWN_WRONG_PAGES:
            logger.info(
                "Grace probe reached wrong page for %s. Stop waiting. screenshot=%s",
                region_config.display_name,
                probe_path,
            )
            return None

        button = _locate_active_challenge_button(
            probe_path,
            search_box=region_config.challenge_button_search_box,
        )
        if button is not None:
            logger.info(
                "%s challenge button became active during grace probe. screenshot=%s",
                region_config.display_name,
                probe_path,
            )
            return probe_path

    if last_probe is not None:
        logger.info(
            "%s still cooling after %.1fs grace window. last_probe=%s",
            region_config.display_name,
            grace_seconds,
            last_probe,
        )
    return None


def _try_dismiss_game_dialog_overlays(
    device: AndroidDeviceClient,
    before_screenshot: Path,
    *,
    detector: PageDetector,
    paths,
    label: str,
    attempt: int,
    logger: logging.Logger,
    delay_seconds: float = 0.8,
) -> Path | None:
    for index, ratio in enumerate(GAME_DIALOG_CLOSE_CANDIDATE_RATIOS, start=1):
        tap_point = _point_from_relative_ratio(before_screenshot, ratio)
        logger.info(
            "Trying to dismiss in-game overlay via candidate %s/%s at %s",
            index,
            len(GAME_DIALOG_CLOSE_CANDIDATE_RATIOS),
            tap_point,
        )
        try:
            device.tap(*tap_point)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Dismiss overlay tap failed at %s: %s", tap_point, exc)
            continue

        time.sleep(delay_seconds)
        after_screenshot, after_ui_dump = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage=f"dismiss_game_overlay_{index}",
            dump_ui=False,
            logger=logger,
        )
        content_change = detector.measure_content_change(
            before_screenshot,
            after_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        after_page = detector.detect(after_screenshot, after_ui_dump)
        logger.info(
            "Dismiss overlay candidate %s content_change=%.2f page=%s after=%s",
            index,
            content_change,
            after_page.page_name,
            after_screenshot,
        )
        if content_change >= GAME_DIALOG_DISMISS_CONTENT_CHANGE_THRESHOLD:
            logger.info(
                "In-game overlay likely dismissed (content_change=%.2f >= %.2f).",
                content_change,
                GAME_DIALOG_DISMISS_CONTENT_CHANGE_THRESHOLD,
            )
            return after_screenshot
    return None


def _try_close_hunt_beast_overlay(
    device: AndroidDeviceClient,
    before_screenshot: Path,
    *,
    detector: PageDetector,
    paths,
    label: str,
    attempt: int,
    logger: logging.Logger,
    delay_seconds: float = 0.8,
) -> bool:
    """Try to close/reset the forest modal overlay back to a stable state.

    We prefer tapping the close (X) / return buttons over `back`, because the game
    often maps `back` to an exit confirmation dialog.
    """

    for index, ratio in enumerate(HUNT_BEAST_OVERLAY_CLOSE_CANDIDATE_RATIOS, start=1):
        tap_point = _point_from_relative_ratio(before_screenshot, ratio)
        logger.info(
            "Trying to reset forest overlay via close candidate %s/%s at %s",
            index,
            len(HUNT_BEAST_OVERLAY_CLOSE_CANDIDATE_RATIOS),
            tap_point,
        )
        try:
            device.tap(*tap_point)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Forest overlay close tap failed at %s: %s", tap_point, exc)
            continue

        time.sleep(delay_seconds)
        after_screenshot, after_ui_dump = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage=f"reset_forest_overlay_close_{index}",
            dump_ui=False,
            logger=logger,
        )
        content_change = detector.measure_content_change(
            before_screenshot,
            after_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        overlay_still_present = _is_hunt_beast_modal_overlay_present(after_screenshot)
        anchor_match = _locate_forest_overview_anchor(after_screenshot)
        relaxed_anchor_match = _locate_forest_overview_anchor(
            after_screenshot,
            max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
        )
        after_page = detector.detect(after_screenshot, after_ui_dump)
        logger.info(
            "Forest overlay close candidate %s content_change=%.2f overlay_present=%s anchor=%s relaxed_anchor=%s page=%s after=%s",
            index,
            content_change,
            overlay_still_present,
            anchor_match is not None,
            relaxed_anchor_match is not None,
            after_page.page_name,
            after_screenshot,
        )
        if after_page.page_name == HUNT_BEAST_FOREST_PAGE or anchor_match is not None or relaxed_anchor_match is not None:
            logger.info("Forest overlay reset reached hunt-beast forest view after candidate %s.", index)
            return True
        if (
            content_change >= HUNT_BEAST_OVERLAY_DISMISS_CONTENT_CHANGE_THRESHOLD
            and not overlay_still_present
        ):
            logger.info(
                "Forest overlay likely closed (content_change=%.2f >= %.2f).",
                content_change,
                HUNT_BEAST_OVERLAY_DISMISS_CONTENT_CHANGE_THRESHOLD,
            )
            return True

    # Fallback: tap the "返回" button inside the overlay.
    tap_point = _point_from_relative_ratio(before_screenshot, HUNT_BEAST_OVERLAY_RETURN_RATIO)
    logger.info("Trying to reset forest overlay via return button at %s", tap_point)
    try:
        device.tap(*tap_point)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Forest overlay return tap failed at %s: %s", tap_point, exc)
        return False

    time.sleep(delay_seconds)
    after_screenshot, after_ui_dump = _capture_debug_state(
        device,
        paths,
        label=label,
        attempt=attempt,
        stage="reset_forest_overlay_return",
        dump_ui=False,
        logger=logger,
    )
    content_change = detector.measure_content_change(
        before_screenshot,
        after_screenshot,
        crop_box=CONTENT_CHANGE_BOX,
    )
    overlay_still_present = _is_hunt_beast_modal_overlay_present(after_screenshot)
    anchor_match = _locate_forest_overview_anchor(after_screenshot)
    relaxed_anchor_match = _locate_forest_overview_anchor(
        after_screenshot,
        max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
    )
    after_page = detector.detect(after_screenshot, after_ui_dump)
    logger.info(
        "Forest overlay return tap content_change=%.2f overlay_present=%s anchor=%s relaxed_anchor=%s page=%s after=%s",
        content_change,
        overlay_still_present,
        anchor_match is not None,
        relaxed_anchor_match is not None,
        after_page.page_name,
        after_screenshot,
    )
    if after_page.page_name == HUNT_BEAST_FOREST_PAGE or anchor_match is not None or relaxed_anchor_match is not None:
        logger.info("Forest overlay reset reached hunt-beast forest view after return tap.")
        return True
    return content_change >= HUNT_BEAST_OVERLAY_DISMISS_CONTENT_CHANGE_THRESHOLD and not overlay_still_present


def _looks_like_game_main_canvas_page(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists() or _is_game_modal_overlay_present(screenshot_path):
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            left_rail = _crop_relative(screenshot, (0.0, 0.16, 0.18, 0.72))
            right_icons = _crop_relative(screenshot, (0.70, 0.12, 1.0, 0.72))
            bottom_nav = _crop_relative(screenshot, (0.0, 0.88, 1.0, 1.0))
            center_panel = _crop_relative(screenshot, (0.28, 0.18, 0.72, 0.78))
            left_stat = ImageStat.Stat(left_rail)
            right_stat = ImageStat.Stat(right_icons)
            bottom_stat = ImageStat.Stat(bottom_nav)
            center_stat = ImageStat.Stat(center_panel)
    except Exception:  # noqa: BLE001
        return False

    left_std = sum(left_stat.stddev) / 3.0
    right_std = sum(right_stat.stddev) / 3.0
    bottom_std = sum(bottom_stat.stddev) / 3.0
    center_std = sum(center_stat.stddev) / 3.0
    center_mean = sum(center_stat.mean) / 3.0

    return (
        left_std >= 20.0
        and right_std >= 24.0
        and bottom_std >= 18.0
        and center_std >= 18.0
        and center_mean <= 175.0
    )


def enter_game_main_page(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    poll_interval_seconds: float = DEFAULT_ENTER_GAME_POLL_INTERVAL_SECONDS,
    timeout_seconds: float = DEFAULT_ENTER_GAME_TIMEOUT_SECONDS,
    logger: logging.Logger | None = None,
) -> EnterGameMainResult:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()
    started_at = time.monotonic()
    steps: list[str] = []
    attempts = 0
    last_error: str | None = None
    final_page = "unknown"
    last_screenshot_path: str | None = None
    last_transition_step: str | None = None

    while time.monotonic() - started_at <= timeout_seconds:
        attempts += 1
        screenshot_path, ui_dump_path = _capture_debug_state(
            device,
            paths,
            label="enter_game_main_page",
            attempt=attempts,
            stage="probe",
            logger=runtime_logger,
        )
        last_screenshot_path = str(screenshot_path)
        current_page = detector.detect(screenshot_path, ui_dump_path)
        final_page = current_page.page_name
        runtime_logger.info(
            "Enter-game attempt %s current_page=%s screenshot=%s",
            attempts,
            current_page.page_name,
            screenshot_path,
        )

        if current_page.page_name == GAME_MAIN_ENTRY_PAGE:
            # If a modal dialog is covering the main entry (e.g. 充值回馈), close it first.
            if _is_game_modal_overlay_present(screenshot_path):
                steps.append("probe_game_overlay")
                if _try_dismiss_game_dialog_overlays(
                    device,
                    screenshot_path,
                    detector=detector,
                    paths=paths,
                    label="enter_game_main_page",
                    attempt=attempts,
                    logger=runtime_logger,
                ):
                    steps.append("dismiss_game_overlay")
                    last_transition_step = "dismiss_game_overlay"
                    time.sleep(poll_interval_seconds)
                    continue
            return EnterGameMainResult(
                success=True,
                attempts=attempts,
                final_page=current_page.page_name,
                steps=tuple(steps),
                screenshot_path=last_screenshot_path,
            )

        if current_page.page_name == LAUNCH_NOTICE_DIALOG_PAGE:
            tap_point = _point_from_relative_ratio(
                screenshot_path,
                LAUNCH_NOTICE_CLOSE_RATIO,
            )
            runtime_logger.info("Closing launch notice popup at %s", tap_point)
            device.tap(*tap_point)
            steps.append("close_launch_notice")
            last_transition_step = "close_launch_notice"
            time.sleep(poll_interval_seconds)
            continue

        if current_page.page_name == SERVER_SELECTION_PAGE:
            tap_point = _point_from_relative_ratio(
                screenshot_path,
                SERVER_SELECTION_ROW_RATIO,
            )
            runtime_logger.info("Selecting recent server row at %s", tap_point)
            device.tap(*tap_point)
            steps.append("select_recent_server")
            last_transition_step = "select_recent_server"
            time.sleep(poll_interval_seconds)
            continue

        if current_page.page_name == LAUNCH_HOME_PAGE:
            tap_point = _point_from_relative_ratio(
                screenshot_path,
                LAUNCH_HOME_ENTER_BUTTON_RATIO,
            )
            runtime_logger.info("Tapping enter game button at %s", tap_point)
            device.tap(*tap_point)
            steps.append("tap_launch_progress_entry")
            last_transition_step = "tap_launch_progress_entry"
            time.sleep(poll_interval_seconds)
            continue

        if _looks_like_white_loading_screen(screenshot_path):
            runtime_logger.info("White loading screen detected. Waiting for transition.")
            steps.append("wait_white_loading")
            last_transition_step = "wait_white_loading"
            time.sleep(poll_interval_seconds)
            continue

        if _looks_like_account_loading_ui(ui_dump_path):
            runtime_logger.info("Account loading overlay detected. Waiting for transition.")
            steps.append("wait_account_loading")
            last_transition_step = "wait_account_loading"
            time.sleep(poll_interval_seconds)
            continue

        if current_page.page_name == "unknown" and _is_game_modal_overlay_present(screenshot_path):
            steps.append("probe_game_overlay_unknown")
            if _try_dismiss_game_dialog_overlays(
                device,
                screenshot_path,
                detector=detector,
                paths=paths,
                label="enter_game_main_page",
                attempt=attempts,
                logger=runtime_logger,
            ):
                steps.append("dismiss_game_overlay")
                last_transition_step = "dismiss_game_overlay"
                time.sleep(poll_interval_seconds)
                continue

        if last_transition_step in {
            "tap_launch_progress_entry",
            "wait_launch_progress",
            "wait_account_loading",
            "wait_white_loading",
        }:
            runtime_logger.info(
                "Unknown page after launch transition step %s. Waiting for progress.",
                last_transition_step,
            )
            steps.append("wait_launch_progress")
            last_transition_step = "wait_launch_progress"
            time.sleep(poll_interval_seconds)
            continue

        last_error = (
            f"unsupported page while entering game: {current_page.page_name}"
        )
        runtime_logger.warning("%s screenshot=%s", last_error, screenshot_path)
        time.sleep(poll_interval_seconds)

    if last_error is None:
        last_error = f"timed out after {timeout_seconds:.0f}s while entering game"
    return EnterGameMainResult(
        success=False,
        attempts=attempts,
        final_page=final_page,
        steps=tuple(steps),
        screenshot_path=last_screenshot_path,
        last_error=last_error,
    )


def _capture_debug_state(
    device: AndroidDeviceClient,
    paths,
    *,
    label: str,
    attempt: int,
    stage: str,
    dump_ui: bool = True,
    logger: logging.Logger,
) -> tuple[Path, Path | None]:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    screenshot_path = (
        paths.failures_dir / f"{label}_attempt{attempt}_{stage}_{timestamp}.png"
    )
    ui_dump_path = paths.failures_dir / f"{label}_attempt{attempt}_{stage}_{timestamp}.xml"

    device.save_failure_screenshot(screenshot_path)
    saved_ui_dump: Path | None = None
    if dump_ui and device.u2_device is not None:
        try:
            device.dump_hierarchy(ui_dump_path)
            saved_ui_dump = ui_dump_path
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to dump hierarchy for %s: %s", ui_dump_path, exc)

    return screenshot_path, saved_ui_dump


def _normalize_realm_watch_keys(region_keys: tuple[str, ...]) -> list[str]:
    selected_keys: list[str] = []
    for region_key in region_keys:
        region_config = FOREST_REGION_CONFIGS.get(region_key)
        if region_config is None:
            supported = ", ".join(sorted(FOREST_REGION_CONFIGS))
            raise ValueError(
                f"Unsupported forest region '{region_key}'. Supported regions: {supported}"
            )
        if not region_config.supports_direct_detail_start:
            raise ValueError(
                f"Forest region '{region_key}' does not support realm watch polling."
            )
        if region_key not in selected_keys:
            selected_keys.append(region_key)
    return [region_key for region_key in REALM_WATCH_PRIORITY if region_key in selected_keys]


def _infer_realm_key_from_banner(screenshot_path: Path) -> str | None:
    """Heuristically infer which realm detail banner is currently visible.

    Returns:
    - 'angel_realm' / 'luosha_realm' / 'sea_god_realm' if banner looks like that realm.
    - None if banner looks like a normal overview list (non-realm detail) or PIL is unavailable.
    """

    if Image is None or ImageStat is None:
        return None

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return None

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            # Guard: On the game main page there are many blue/purple/yellow elements that
            # can accidentally satisfy the simple banner color heuristic. Only treat the
            # banner as a realm header when the modal "魂兽森林" overlay is likely present
            # (center panel bright, side margins dim).
            if not _looks_like_hunt_beast_modal_overlay(screenshot):
                return None
            banner = _crop_relative(screenshot, REALM_DETAIL_BANNER_BOX)
            mean_red, mean_green, mean_blue = ImageStat.Stat(banner).mean
    except Exception:  # noqa: BLE001
        return None

    # Yellow-ish: Angel. Purple-ish: Luosha. Blue-ish: Sea God.
    yellow_score = (mean_red + mean_green) / 2.0 - mean_blue
    purple_score = (mean_red + mean_blue) / 2.0 - mean_green
    blue_score = mean_blue - (mean_red + mean_green) / 2.0

    scores = {
        "angel_realm": yellow_score,
        "luosha_realm": purple_score,
        "sea_god_realm": blue_score,
    }
    best_key = max(scores, key=scores.__getitem__)
    best_score = float(scores[best_key])
    if best_score < 10.0:
        return None
    return best_key


def _looks_like_hunt_beast_modal_overlay(image: "Image.Image") -> bool:
    """Heuristic to detect the modal forest overlay vs. the main game scene.

    The forest overlay renders as a bright center panel with dimmed side margins.
    """

    if ImageStat is None:
        return False

    try:
        # Use a narrower center area and thinner side margins so the comparison is
        # less sensitive to the panel border thickness (which changes between pages).
        center = _crop_relative(image, (0.26, 0.16, 0.74, 0.84))
        left = _crop_relative(image, (0.0, 0.20, 0.06, 0.80))
        right = _crop_relative(image, (0.94, 0.20, 1.0, 0.80))
        center_mean = ImageStat.Stat(center).mean
        left_mean = ImageStat.Stat(left).mean
        right_mean = ImageStat.Stat(right).mean
    except Exception:  # noqa: BLE001
        return False

    def brightness(mean_rgb: list[float]) -> float:
        return float(sum(mean_rgb) / 3.0)

    center_brightness = brightness(center_mean)
    side_brightness = max(brightness(left_mean), brightness(right_mean))

    # Tuned for emulator screenshots: the modal panel is much brighter than the margins.
    return center_brightness >= 110.0 and (center_brightness - side_brightness) >= 24.0


def _is_hunt_beast_modal_overlay_present(screenshot_path: Path) -> bool:
    """Return True if the screenshot likely contains the '魂兽森林' modal overlay.

    This is a lightweight heuristic (brightness comparison). We use it to decide whether
    we should dismiss/close an in-game overlay before attempting left-rail navigation.
    """

    if Image is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            return _looks_like_hunt_beast_modal_overlay(screenshot)
    except Exception:  # noqa: BLE001
        return False


def _looks_like_game_modal_overlay(image: "Image.Image") -> bool:
    """Heuristic to detect generic in-game modal dialogs (not just the forest overlay).

    Some popups (e.g. 用户协议) keep the side background relatively bright, so the
    center-vs-side contrast is smaller than the forest overlay. We use a relaxed
    threshold here and only apply it when deciding whether to try close taps.
    """

    if ImageStat is None:
        return False

    try:
        center = _crop_relative(image, (0.26, 0.16, 0.74, 0.84))
        left = _crop_relative(image, (0.0, 0.20, 0.06, 0.80))
        right = _crop_relative(image, (0.94, 0.20, 1.0, 0.80))
        center_mean = ImageStat.Stat(center).mean
        left_mean = ImageStat.Stat(left).mean
        right_mean = ImageStat.Stat(right).mean
    except Exception:  # noqa: BLE001
        return False

    def brightness(mean_rgb: list[float]) -> float:
        return float(sum(mean_rgb) / 3.0)

    center_brightness = brightness(center_mean)
    side_brightness = max(brightness(left_mean), brightness(right_mean))
    return center_brightness >= 110.0 and (center_brightness - side_brightness) >= 18.0


def _is_game_modal_overlay_present(screenshot_path: Path) -> bool:
    if Image is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            return _looks_like_game_modal_overlay(screenshot)
    except Exception:  # noqa: BLE001
        return False


def _ensure_hunt_beast_forest_overview(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector,
    popup_handler: PopupHandler | None = None,
    retries: int = 3,
    logger: logging.Logger,
) -> Path | None:
    paths = get_project_paths()
    paths.ensure()
    label = "ensure_hunt_beast_forest_overview"

    for attempt in range(1, retries + 1):
        if popup_handler is not None:
            popup_handler.dismiss_system_popups(max_rounds=1)

        screenshot_path, ui_dump_path = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage="probe",
            dump_ui=False,
            logger=logger,
        )
        strict_anchor = _locate_forest_overview_anchor(screenshot_path)
        relaxed_anchor = None if strict_anchor is not None else _locate_forest_overview_anchor(
            screenshot_path,
            max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
        )
        inferred_realm = _infer_realm_key_from_banner(screenshot_path)
        overlay_present = _is_hunt_beast_modal_overlay_present(screenshot_path)

        if strict_anchor is not None or relaxed_anchor is not None:
            # Sometimes the "realm list" anchor is visible even when a realm detail panel
            # is expanded. If we keep the emulator parked on the last realm detail page
            # (often Angel), it looks like we are "stuck" there. Try to collapse back to
            # a stable overview first.
            if inferred_realm is not None:
                logger.info(
                    "Forest anchor is visible but realm banner detected (%s). Trying to collapse to overview.",
                    inferred_realm,
                )
                returned = _return_from_realm_detail_to_overview(
                    device,
                    screenshot_path,
                    region_config=None,
                    logger=logger,
                    preferred_region_key=inferred_realm,
                )
                if returned is not None and _infer_realm_key_from_banner(returned) is None:
                    return returned

                # Fallback: close the overlay (back) and re-enter via left rail.
                logger.info(
                    "Collapse attempt did not reach a stable overview. Resetting overlay via close/return."
                )
                _try_close_hunt_beast_overlay(
                    device,
                    screenshot_path,
                    detector=page_detector,
                    paths=paths,
                    label=label,
                    attempt=attempt,
                    logger=logger,
                )
                time.sleep(0.9)
                continue

            logger.info(
                "Recovered hunt beast forest overview on attempt %s/%s.",
                attempt,
                retries,
            )
            return screenshot_path

        if inferred_realm is not None:
            # On some realm detail pages the list auto-scrolls to the very top, hiding the
            # overview anchor. The fastest way back is usually tapping the colorful realm
            # banner strip to collapse the expanded panel (avoids `back` -> exit confirm).
            toggle_point = _box_center_from_relative(
                screenshot_path,
                REALM_DETAIL_BANNER_BOX,
            )
            logger.info(
                "Realm banner detected (%s) but anchor is missing. Tapping banner at %s to collapse.",
                inferred_realm,
                toggle_point,
            )
            device.tap(*toggle_point)
            if popup_handler is not None:
                popup_handler.dismiss_system_popups(max_rounds=2)
            time.sleep(0.9)
            continue

        if overlay_present:
            # We are inside the modal forest overlay but not in a stable overview state.
            # This can happen when we drift into year-beast lists (e.g. 3500/3400) or when
            # an in-game tooltip dialog covers the overlay. Prefer resetting via the
            # overlay close/return buttons because `back` often triggers exit-confirm.
            if _try_close_hunt_beast_overlay(
                device,
                screenshot_path,
                detector=page_detector,
                paths=paths,
                label=label,
                attempt=attempt,
                logger=logger,
            ):
                time.sleep(0.6)
                continue

            logger.info(
                "Forest overlay detected but overview anchor is missing, and close/return did not work. Pressing back as last resort."
            )
            device.press_back()
            if popup_handler is not None:
                popup_handler.dismiss_system_popups(max_rounds=2)
            time.sleep(0.9)
            continue

        current_page = page_detector.detect(screenshot_path, ui_dump_path)
        logger.info(
            "Overview recovery attempt %s/%s current_page=%s screenshot=%s",
            attempt,
            retries,
            current_page.page_name,
            screenshot_path,
        )

        if current_page.page_name == HUNT_BEAST_FOREST_PAGE:
            if _looks_like_forest_realm_overview_rows(screenshot_path):
                logger.info(
                    "Forest overview fallback matched realm-row layout on attempt %s/%s.",
                    attempt,
                    retries,
                )
                return screenshot_path
            # We are inside the forest overlay but not in a stable overview list state.
            # Prefer close/return over `back` to avoid exit-confirm dialogs.
            logger.info(
                "Forest overlay detected but overview anchor is missing. Trying close/return to reset."
            )
            _try_close_hunt_beast_overlay(
                device,
                screenshot_path,
                detector=page_detector,
                paths=paths,
                label=label,
                attempt=attempt,
                logger=logger,
            )
            time.sleep(0.9)
            continue

        entry_result = tap_hunt_beast_entry(
            device,
            page_detector=page_detector,
            retries=1,
            logger=logger,
        )
        if entry_result.success:
            entry_screenshot, _ = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage="after_entry",
                dump_ui=False,
                logger=logger,
            )
            if _is_hunt_beast_forest_overview(entry_screenshot):
                return entry_screenshot
            relaxed_anchor = _locate_forest_overview_anchor(
                entry_screenshot,
                max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
            )
            if relaxed_anchor is not None:
                returned_screenshot = _return_from_realm_detail_to_overview(
                    device,
                    entry_screenshot,
                    region_config=None,
                    logger=logger,
                )
                return returned_screenshot or entry_screenshot
        elif current_page.page_name == "unknown":
            # On unknown pages, a back press is usually safer than trying to "return"
            # via template anchors (which may be false positives).
            device.press_back()
            if popup_handler is not None:
                popup_handler.dismiss_system_popups(max_rounds=2)
            time.sleep(0.9)

        if current_page.page_name in KNOWN_WRONG_PAGES:
            device.press_back()
            if popup_handler is not None:
                popup_handler.dismiss_system_popups(max_rounds=2)
            time.sleep(0.8)

    return None


def enter_lowest_available_year_beast_fight(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector | None = None,
    retries: int = 4,
    delay_seconds: float = 1.2,
    logger: logging.Logger | None = None,
) -> ActionResult:
    if retries < 1:
        raise ValueError("retries must be >= 1")

    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    last_error: str | None = None
    label = "enter_lowest_available_year_beast_fight"

    for attempt in range(1, retries + 1):
        list_screenshot, list_ui_dump = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=attempt,
            stage="list",
            logger=runtime_logger,
        )
        current_page = detector.detect(list_screenshot, list_ui_dump)
        if current_page.page_name == "unknown":
            runtime_logger.info(
                "Attempt %s/%s starts on unknown page. Pressing back to recover the forest list.",
                attempt,
                retries,
            )
            device.press_back()
            time.sleep(0.9)
            list_screenshot, list_ui_dump = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage="recovered_list",
                logger=runtime_logger,
            )
            current_page = detector.detect(list_screenshot, list_ui_dump)
        elif current_page.page_name in KNOWN_WRONG_PAGES:
            last_error = f"entry is blocked by {current_page.page_name}"
            runtime_logger.warning(
                "Attempt %s/%s starts on %s. Pressing back before recovery.",
                attempt,
                retries,
                current_page.page_name,
            )
            device.press_back()
            time.sleep(0.9)
            list_screenshot, list_ui_dump = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage="recovered_list",
                logger=runtime_logger,
            )
            current_page = detector.detect(list_screenshot, list_ui_dump)

        if current_page.page_name not in {HUNT_BEAST_FOREST_PAGE, "unknown"}:
            last_error = f"expected {HUNT_BEAST_FOREST_PAGE}, got {current_page.page_name}"
            runtime_logger.warning(
                "Attempt %s/%s is not on hunt beast forest page after recovery. page=%s",
                attempt,
                retries,
                current_page.page_name,
            )
            continue

        anchor_match = _locate_exact_template(
            list_screenshot,
            paths.artifacts_dir / "task" / "tap_hunt_beast_1.png",
            HUNT_BEAST_REALM_TEMPLATE_SEARCH_BOX,
            max_score=REALM_ANCHOR_MAX_SCORE,
        )
        if anchor_match is None:
            last_error = "could not locate the hunt beast realm anchor block"
            runtime_logger.warning(
                "Attempt %s/%s could not locate the realm anchor block. screenshot=%s",
                attempt,
                retries,
                list_screenshot,
            )
            continue

        row_candidates = _derive_year_beast_row_centers(anchor_match["bbox"])
        runtime_logger.info(
            "Attempt %s/%s derived year beast row centers: %s",
            attempt,
            retries,
            row_candidates,
        )

        for row_label, center in row_candidates:
            runtime_logger.info(
                "Attempt %s/%s probing %s-year beast at (%s, %s)",
                attempt,
                retries,
                row_label,
                center[0],
                center[1],
            )
            device.tap(center[0], center[1])
            time.sleep(delay_seconds)

            detail_screenshot, detail_ui_dump = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage=f"detail_{row_label}",
                logger=runtime_logger,
            )
            detail_page = detector.detect(detail_screenshot, detail_ui_dump)
            if detail_page.page_name in KNOWN_WRONG_PAGES:
                last_error = f"opened wrong page after {row_label}: {detail_page.page_name}"
                runtime_logger.warning(last_error)
                device.press_back()
                time.sleep(0.8)
                continue

            detail_anchor_match = _locate_exact_template(
                detail_screenshot,
                paths.artifacts_dir / "task" / "tap_hunt_beast_1.png",
                HUNT_BEAST_REALM_TEMPLATE_SEARCH_BOX,
                max_score=REALM_ANCHOR_MAX_SCORE,
            )
            if detail_anchor_match is not None:
                last_error = (
                    f"{row_label}-year beast tap did not leave the list page; "
                    f"anchor_bbox={detail_anchor_match['bbox']}"
                )
                runtime_logger.warning(last_error)
                continue

            if not _is_challenge_button_active(detail_screenshot):
                runtime_logger.info(
                    "%s-year beast is not challengeable right now. Going back to list.",
                    row_label,
                )
                device.press_back()
                time.sleep(0.8)
                continue

            button_center = _box_center_from_relative(
                detail_screenshot,
                CHALLENGE_BUTTON_BOX,
            )
            runtime_logger.info(
                "Challenge button is active for %s-year beast. Tapping at (%s, %s).",
                row_label,
                button_center[0],
                button_center[1],
            )
            device.tap(*button_center)
            time.sleep(1.5)

            fight_screenshot, fight_ui_dump = _capture_debug_state(
                device,
                paths,
                label=label,
                attempt=attempt,
                stage=f"fight_{row_label}",
                logger=runtime_logger,
            )
            fight_page = detector.detect(fight_screenshot, fight_ui_dump)
            content_change = detector.measure_content_change(
                detail_screenshot,
                fight_screenshot,
                crop_box=CONTENT_CHANGE_BOX,
            )
            runtime_logger.info(
                "After challenge tap for %s-year beast: page=%s content_change=%.2f",
                row_label,
                fight_page.page_name,
                content_change,
            )
            fight_anchor_match = _locate_exact_template(
                fight_screenshot,
                paths.artifacts_dir / "task" / "tap_hunt_beast_1.png",
                HUNT_BEAST_REALM_TEMPLATE_SEARCH_BOX,
                max_score=REALM_ANCHOR_MAX_SCORE,
            )
            if (
                fight_page.page_name not in KNOWN_WRONG_PAGES
                and fight_anchor_match is None
                and content_change >= CONTENT_CHANGE_SUCCESS_THRESHOLD
            ):
                return ActionResult(label=label, success=True, attempts=attempt)

            last_error = (
                f"challenge tap did not leave {HUNT_BEAST_FOREST_PAGE}; "
                f"page={fight_page.page_name} content_change={content_change:.2f}"
            )
            runtime_logger.warning(last_error)
            device.press_back()
            time.sleep(0.8)

    return ActionResult(
        label=label,
        success=False,
        attempts=retries,
        last_error=last_error,
    )


def _open_forest_region_detail(
    device: AndroidDeviceClient,
    overview_screenshot: Path,
    *,
    region_config: ForestRegionConfig,
    logger: logging.Logger,
) -> Path | None:
    paths = get_project_paths()
    detector = PageDetector(logger)
    region_center = _locate_forest_region_center(overview_screenshot, region_config)
    if region_center is None:
        logger.warning(
            "Could not locate overview center for %s from screenshot=%s",
            f"{region_config.key}({region_config.display_name})",
            overview_screenshot,
        )
        return None

    logger.info(
        "Opening %s detail at (%s, %s)",
        f"{region_config.key}({region_config.display_name})",
        region_center[0],
        region_center[1],
    )
    device.tap(*region_center)
    time.sleep(DEFAULT_REGION_OPEN_DELAY_SECONDS)

    detail_screenshot = (
        paths.screenshots_dir
        / f"{region_config.key}_detail_probe_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    )
    device.screenshot(detail_screenshot)
    inferred_realm = _infer_realm_key_from_banner(detail_screenshot)
    if (
        inferred_realm is None
        and _locate_forest_overview_anchor(
            detail_screenshot,
            max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
        )
        is None
        and detector.detect(detail_screenshot).page_name != HUNT_BEAST_FOREST_PAGE
    ):
        # Some realm taps trigger an intermediate loading scene. Wait briefly until
        # we are back on the forest overlay before continuing. Note that realm detail
        # screens are often detected as "unknown" by PageDetector, so also accept a
        # visible realm banner (blue/purple/yellow).
        logger.info(
            "Realm detail probe is not on %s yet. Waiting for transition. screenshot=%s",
            HUNT_BEAST_FOREST_PAGE,
            detail_screenshot,
        )
        for poll_index in range(1, 8):
            time.sleep(1.0)
            polled_screenshot = (
                paths.screenshots_dir
                / f"{region_config.key}_detail_probe_wait{poll_index}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            )
            device.screenshot(polled_screenshot)
            if (
                _infer_realm_key_from_banner(polled_screenshot) is not None
                or detector.detect(polled_screenshot).page_name == HUNT_BEAST_FOREST_PAGE
            ):
                detail_screenshot = polled_screenshot
                break

    if (
        region_config.supports_direct_detail_start
        and not _looks_like_realm_detail_banner(detail_screenshot)
    ):
        if _is_hunt_beast_forest_overview(detail_screenshot):
            # Sometimes a center notice banner (e.g. 新功能开启) intercepts taps on the
            # realm rows. Avoid `back` here because it often triggers an exit-confirm
            # dialog; instead, try to dismiss the banner by tapping near the center
            # and then re-tap the intended realm row once.
            logger.info(
                "Realm detail banner check failed for %s but we are still on the forest overview. "
                "Trying to dismiss center notice banner and re-tap. screenshot=%s",
                region_config.display_name,
                detail_screenshot,
            )
            dismiss_ratios = (
                (0.50, 0.55),
                (0.50, 0.52),
            )
            for index, ratio in enumerate(dismiss_ratios, start=1):
                dismiss_point = _point_from_relative_ratio(detail_screenshot, ratio)
                logger.info(
                    "Trying to dismiss center notice banner via candidate %s/%s at %s",
                    index,
                    len(dismiss_ratios),
                    dismiss_point,
                )
                try:
                    device.tap(*dismiss_point)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Notice-banner dismiss tap failed at %s: %s", dismiss_point, exc)
                    continue

                time.sleep(0.8)
                dismissed_probe = (
                    paths.screenshots_dir
                    / f"{region_config.key}_detail_probe_notice_dismiss_{index}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                )
                device.screenshot(dismissed_probe)

                device.tap(*region_center)
                time.sleep(DEFAULT_REGION_OPEN_DELAY_SECONDS)
                retry_screenshot = (
                    paths.screenshots_dir
                    / f"{region_config.key}_detail_probe_retry_after_notice_{index}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                )
                device.screenshot(retry_screenshot)
                if _looks_like_realm_detail_banner(retry_screenshot):
                    logger.info(
                        "Recovered realm detail banner for %s after notice dismiss. Continuing with screenshot=%s",
                        region_config.display_name,
                        retry_screenshot,
                    )
                    return retry_screenshot

                detail_screenshot = retry_screenshot

            logger.warning(
                "Could not open %s detail page (blocked by center notice banner). screenshot=%s",
                region_config.display_name,
                detail_screenshot,
            )
            return None

        # Mis-taps can land on year beasts (e.g. 3500/3400) which show a gray header row.
        # Another common case is an in-game tooltip overlay that hides the colorful banner.
        # Try a single `back` to dismiss the overlay and re-probe before giving up.
        logger.info(
            "Realm detail banner check failed for %s. Trying back once to dismiss overlay and re-probe. screenshot=%s",
            region_config.display_name,
            detail_screenshot,
        )
        device.press_back()
        time.sleep(0.9)
        retry_screenshot = (
            paths.screenshots_dir
            / f"{region_config.key}_detail_probe_after_back_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(retry_screenshot)
        if _looks_like_realm_detail_banner(retry_screenshot):
            logger.info(
                "Recovered realm detail banner for %s after back. Continuing with screenshot=%s",
                region_config.display_name,
                retry_screenshot,
            )
            return retry_screenshot

        logger.warning(
            "Opened a non-realm detail screen while probing %s (likely a year beast). screenshot=%s",
            region_config.display_name,
            detail_screenshot,
        )
        return None

    if _is_hunt_beast_forest_overview(detail_screenshot):
        # Some realms expand in-place without scrolling the list to the top. In that
        # case the anchor template is still visible, but the content should change
        # noticeably (expanded panel appears).
        content_change = PageDetector(logger).measure_content_change(
            overview_screenshot,
            detail_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        if content_change < CONTENT_CHANGE_SUCCESS_THRESHOLD:
            logger.warning(
                "Tap for %s did not leave forest overview and content change is too small (%.2f). screenshot=%s",
                region_config.display_name,
                content_change,
                detail_screenshot,
            )
            return None

        logger.info(
            "Tap for %s kept anchor visible but content changed (%.2f). Accepting as realm detail screen.",
            region_config.display_name,
            content_change,
        )
    return detail_screenshot


def _derive_year_beast_row_centers(
    anchor_bbox: tuple[int, int, int, int],
) -> list[tuple[str, tuple[int, int]]]:
    left, top, right, bottom = anchor_bbox
    row_height = (bottom - top) // 2
    center_x = left + (right - left) // 2
    row_centers: list[tuple[str, tuple[int, int]]] = []
    for index, label in enumerate(YEAR_BEAST_ROW_LABELS):
        multiplier = index + 0.5
        center_y = int(top - row_height * multiplier)
        row_centers.append((label, (center_x, center_y)))
    return row_centers


def _locate_forest_region_center(
    screenshot_path: Path,
    region_config: ForestRegionConfig,
) -> tuple[int, int] | None:
    # Use the strict anchor threshold here. Relaxed matching is only for emergency
    # "return" operations; using it for region selection can lead to false matches
    # and mis-taps (e.g. opening year beasts like 3500/3400).
    anchor_match = _locate_forest_overview_anchor(screenshot_path)
    if anchor_match is None:
        return None

    region_centers = dict(_derive_year_beast_row_centers(anchor_match["bbox"]))
    region_centers.update(_derive_realm_row_centers(anchor_match["bbox"]))
    return region_centers.get(region_config.anchor_target)


def _locate_forest_overview_anchor(
    screenshot_path: Path,
    *,
    max_score: float = REALM_ANCHOR_MAX_SCORE,
) -> dict[str, object] | None:
    paths = get_project_paths()
    match = _locate_exact_template(
        screenshot_path,
        paths.artifacts_dir / "task" / FOREST_OVERVIEW_TEMPLATE_NAME,
        HUNT_BEAST_REALM_TEMPLATE_SEARCH_BOX,
        max_score=max_score,
        ignore_right_fraction=0.82,
    )
    if match is None:
        return None

    bbox = match.get("bbox")
    if (
        not isinstance(bbox, tuple)
        or len(bbox) != 4
        or not _looks_like_forest_overview_anchor_signature(screenshot_path, bbox)
    ):
        # Guard against false-positive template matches on year-beast detail screens.
        return None
    return match


def _is_hunt_beast_forest_overview(screenshot_path: Path) -> bool:
    return (
        _locate_forest_overview_anchor(screenshot_path) is not None
        or _looks_like_forest_realm_overview_rows(screenshot_path)
    )


def _looks_like_forest_realm_overview_rows(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    row_boxes = (
        (0.08, 0.34, 0.92, 0.42),   # angel row
        (0.08, 0.42, 0.92, 0.50),   # luosha row
        (0.08, 0.50, 0.92, 0.58),   # sea-god row
    )

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            row_stats = [
                ImageStat.Stat(_crop_relative(screenshot, row_box))
                for row_box in row_boxes
            ]
    except Exception:  # noqa: BLE001
        return False

    row_means = [stat.mean for stat in row_stats]
    row_stddevs = [stat.stddev for stat in row_stats]

    angel_red, angel_green, angel_blue = row_means[0]
    luosha_red, luosha_green, luosha_blue = row_means[1]
    sea_red, sea_green, sea_blue = row_means[2]
    avg_stddevs = [sum(values) / 3.0 for values in row_stddevs]

    if min(avg_stddevs) < 25.0:
        return False
    if angel_red < luosha_red + 8.0:
        return False
    if angel_green < luosha_green + 8.0:
        return False
    if sea_blue < luosha_blue + 18.0:
        return False
    if sea_blue < sea_red + 20.0:
        return False
    if luosha_red < sea_red + 18.0:
        return False
    if luosha_green < sea_green + 8.0:
        return False
    return True


def _looks_like_forest_overview_anchor_signature(
    screenshot_path: Path,
    bbox: tuple[int, int, int, int],
) -> bool:
    """Validate that the matched template region is really '天使之境 + 罗刹之境'.

    The raw pixel-diff matcher can occasionally produce false positives (notably on year-beast
    detail pages). We sample two patches (top row and bottom row) and verify the expected
    yellow/purple color signature.
    """

    if Image is None or ImageStat is None:
        return True

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    left, top, right, bottom = bbox
    if right <= left or bottom <= top:
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            # In a stable forest overview, the Angel/Luosha rows sit around the middle of the panel.
            # If the matched block is too low, we are likely inside a realm detail screen or the list
            # has drifted, which increases the chance of mis-taps into 3400/3500 year beasts.
            if top / max(1, screenshot.height) > 0.52:
                return False

            width = right - left
            height = bottom - top
            row_height = max(8, height // 2)

            sample_x = left + int(width * 0.62)
            top_y = top + row_height // 2
            bottom_y = top + row_height + row_height // 2

            top_rgb = _sample_patch_mean_rgb(
                screenshot,
                sample_x,
                top_y,
                half_size=26,
            )
            bottom_rgb = _sample_patch_mean_rgb(
                screenshot,
                sample_x,
                bottom_y,
                half_size=26,
            )
    except Exception:  # noqa: BLE001
        return False

    def yellow_score(rgb: tuple[float, float, float]) -> float:
        red, green, blue = rgb
        return (red + green) / 2.0 - blue

    def purple_score(rgb: tuple[float, float, float]) -> float:
        red, green, blue = rgb
        return (red + blue) / 2.0 - green

    def brightness(rgb: tuple[float, float, float]) -> float:
        red, green, blue = rgb
        return (red + green + blue) / 3.0

    top_yellow = yellow_score(top_rgb)
    top_purple = purple_score(top_rgb)
    bottom_yellow = yellow_score(bottom_rgb)
    bottom_purple = purple_score(bottom_rgb)

    color_diff = sum(abs(a - b) for a, b in zip(top_rgb, bottom_rgb))

    # Heuristics tuned for 1080x2400 emulator captures: top is warm yellow-ish,
    # bottom is purple-ish. We keep thresholds loose but require the two rows to differ.
    if min(brightness(top_rgb), brightness(bottom_rgb)) < 80.0:
        return False
    if color_diff < 22.0:
        return False

    # Top row (Angel) should look yellow: strong (R+G)-B, weak purple score.
    if top_yellow < 10.0 or top_purple > 10.0:
        return False
    # Bottom row (Luosha) should look purple: strong (R+B)-G, weak yellow score.
    if bottom_purple < 10.0 or bottom_yellow > 10.0:
        return False

    return True


def _sample_patch_mean_rgb(
    image: "Image.Image",
    center_x: int,
    center_y: int,
    *,
    half_size: int,
) -> tuple[float, float, float]:
    if ImageStat is None:
        return (0.0, 0.0, 0.0)

    left = max(0, center_x - half_size)
    top = max(0, center_y - half_size)
    right = min(image.width, center_x + half_size)
    bottom = min(image.height, center_y + half_size)
    if right <= left or bottom <= top:
        return (0.0, 0.0, 0.0)

    patch = image.crop((left, top, right, bottom))
    mean_red, mean_green, mean_blue = ImageStat.Stat(patch).mean
    return (float(mean_red), float(mean_green), float(mean_blue))


def _return_from_realm_detail_to_overview(
    device: AndroidDeviceClient,
    detail_screenshot: Path,
    *,
    region_config: ForestRegionConfig | None,
    logger: logging.Logger,
    preferred_region_key: str | None = None,
) -> Path | None:
    paths = get_project_paths()
    candidate_keys: list[str] = []

    if preferred_region_key is not None:
        candidate_keys.append(preferred_region_key)
    elif region_config is not None:
        candidate_keys.append(region_config.key)

    for region_key in REALM_WATCH_PRIORITY:
        if region_key not in candidate_keys:
            candidate_keys.append(region_key)

    detector = PageDetector(logger)
    current_screenshot = Path(detail_screenshot)
    inferred_realm = _infer_realm_key_from_banner(current_screenshot)

    if inferred_realm is not None:
        # If we can still recognize the expanded realm banner, do not scroll the list.
        # Scrolling here moves the hunt-beast list away from the 3 realms and is the
        # root cause of the "keeps swiping upward after wake-up" behavior.
        toggle_candidates: list[tuple[str, tuple[int, int]]] = [
            (
                f"{inferred_realm}:banner_center",
                _box_center_from_relative(
                    current_screenshot,
                    REALM_DETAIL_BANNER_BOX,
                ),
            )
        ]
        for toggle_key in [inferred_realm, *candidate_keys]:
            toggle_config = FOREST_REGION_CONFIGS.get(toggle_key)
            if (
                toggle_config is None
                or toggle_config.detail_toggle_ratio is None
            ):
                continue
            toggle_point = _point_from_relative_ratio(
                current_screenshot,
                toggle_config.detail_toggle_ratio,
            )
            if toggle_point not in [point for _, point in toggle_candidates]:
                toggle_candidates.append(
                    (f"{toggle_config.key}:detail_toggle_ratio", toggle_point)
                )

        for toggle_label, toggle_point in toggle_candidates:
            toggle_config = FOREST_REGION_CONFIGS[inferred_realm]

            logger.info(
                "Realm detail banner detected (%s). Trying direct collapse via %s at %s before any scroll recovery.",
                inferred_realm,
                toggle_label,
                toggle_point,
            )
            device.tap(*toggle_point)
            time.sleep(DEFAULT_REALM_DETAIL_RETURN_DELAY_SECONDS)

            after_screenshot = (
                paths.screenshots_dir
                / f"return_overview_direct_{toggle_label.replace(':', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            )
            device.screenshot(after_screenshot)

            content_change = detector.measure_content_change(
                current_screenshot,
                after_screenshot,
                crop_box=CONTENT_CHANGE_BOX,
            )
            after_inferred_realm = _infer_realm_key_from_banner(after_screenshot)
            after_anchor = _locate_forest_overview_anchor(
                after_screenshot,
                max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
            )
            logger.info(
                "Direct collapse validation for %s. content_change=%.2f inferred_after=%s anchor_after=%s screenshot=%s",
                toggle_label,
                content_change,
                after_inferred_realm,
                after_anchor is not None,
                after_screenshot,
            )
            if (
                content_change >= CONTENT_CHANGE_SUCCESS_THRESHOLD
                and after_inferred_realm is None
                and after_anchor is not None
            ):
                return after_screenshot

            current_screenshot = after_screenshot

        logger.warning(
            "Direct realm-detail collapse did not recover a stable overview. Skip swipe recovery to avoid drifting the realm list. screenshot=%s",
            current_screenshot,
        )
        return None

    # On some realm detail pages the list auto-scrolls to the top and the realm rows
    # (anchor template) are not visible. We need to scroll the list back into view
    # before we can tap the realm row again to collapse back to the overview.
    anchor_match = _locate_forest_overview_anchor(
        current_screenshot,
        max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
    )
    for swipe_attempt in range(1, 5):
        if anchor_match is not None:
            break

        try:
            before_swipe_screenshot = current_screenshot
            start_x, start_y = _point_from_relative_ratio(
                current_screenshot,
                (0.50, 0.42),
            )
            end_x, end_y = _point_from_relative_ratio(
                current_screenshot,
                (0.50, 0.64),
            )
            logger.info(
                "Realm anchor not visible. Scrolling list to reveal realm rows (%s/4). swipe=(%s,%s)->(%s,%s)",
                swipe_attempt,
                start_x,
                start_y,
                end_x,
                end_y,
            )
            device.swipe(start_x, start_y, end_x, end_y, duration_ms=250)
            time.sleep(0.9)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to swipe while recovering realm list: %s", exc)

        current_screenshot = (
            paths.screenshots_dir
            / f"return_overview_scroll_{swipe_attempt}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(current_screenshot)
        # If the swipe did not change anything visually, bail out early. This usually
        # means we are not on a scrollable hunt-beast list screen (avoid wasting time).
        content_change = detector.measure_content_change(
            before_swipe_screenshot,
            current_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        if content_change < 0.6:
            logger.info(
                "Swipe attempt %s did not change the screen enough (content_change=%.2f). Stop trying to return.",
                swipe_attempt,
                content_change,
            )
            return None

        anchor_match = _locate_forest_overview_anchor(
            current_screenshot,
            max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
        )

    if anchor_match is None:
        logger.warning(
            "Could not locate forest overview anchor while trying to return from realm detail. screenshot=%s",
            current_screenshot,
        )
        return None

    realm_centers = _derive_realm_row_centers(anchor_match["bbox"])
    for region_key in candidate_keys:
        if region_key not in realm_centers:
            continue

        candidate_config = FOREST_REGION_CONFIGS[region_key]
        center = realm_centers[region_key]
        logger.info(
            "Trying to return from detail by tapping %s row at (%s, %s)",
            candidate_config.display_name,
            center[0],
            center[1],
        )
        device.tap(*center)
        time.sleep(DEFAULT_REALM_DETAIL_RETURN_DELAY_SECONDS)

        after_screenshot = (
            paths.screenshots_dir
            / f"return_overview_{candidate_config.key}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(after_screenshot)

        content_change = detector.measure_content_change(
            current_screenshot,
            after_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        logger.info(
            "Return-overview validation for %s. content_change=%.2f screenshot=%s",
            candidate_config.display_name,
            content_change,
            after_screenshot,
        )
        if (
            content_change >= CONTENT_CHANGE_SUCCESS_THRESHOLD
            and _locate_forest_overview_anchor(
                after_screenshot,
                max_score=REALM_ANCHOR_RETURN_MAX_SCORE,
            )
            is not None
        ):
            return after_screenshot

    return None


def _derive_realm_row_centers(
    anchor_bbox: tuple[int, int, int, int],
) -> dict[str, tuple[int, int]]:
    left, top, right, bottom = anchor_bbox
    # NOTE: The anchor template `tap_hunt_beast_1.png` currently covers 2 realm rows:
    # 天使之境 + 罗刹之境. 海神之境 is directly below the template, so we extrapolate
    # one more row by using the same row height.
    row_height = (bottom - top) // 2
    center_x = left + (right - left) // 2
    # Tap slightly above the vertical center to reduce the chance of hitting the next row
    # (e.g. sea-god realm vs. 3400/3500 year beasts) when the list is scrolled.
    tap_offset_y = max(8, int(row_height * 0.35))
    return {
        "angel_realm": (center_x, top + tap_offset_y),
        "luosha_realm": (center_x, top + row_height + tap_offset_y),
        "sea_god_realm": (center_x, bottom + tap_offset_y),
    }


def _locate_active_challenge_button(
    screenshot_path: Path,
    *,
    search_box: tuple[float, float, float, float] = ACTIVE_CHALLENGE_BUTTON_SEARCH_BOX,
) -> dict[str, object] | None:
    return _locate_yellow_button_component(
        screenshot_path,
        search_box,
        min_width=ACTIVE_BUTTON_MIN_WIDTH,
        min_height=ACTIVE_BUTTON_MIN_HEIGHT,
    )


def _locate_victory_confirm_button(
    screenshot_path: Path,
) -> dict[str, object] | None:
    candidate = _locate_yellow_button_component(
        screenshot_path,
        VICTORY_CONFIRM_BUTTON_SEARCH_BOX,
        min_width=VICTORY_CONFIRM_MIN_WIDTH,
        min_height=VICTORY_CONFIRM_MIN_HEIGHT,
    )
    if candidate is None or not _looks_like_victory_dialog(screenshot_path):
        return None
    return candidate


def _looks_like_victory_dialog(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    with Image.open(screenshot_path) as screenshot_image:
        screenshot = screenshot_image.convert("RGB")
        dialog_panel = _crop_relative(screenshot, VICTORY_DIALOG_PANEL_BOX)
        mean_red, mean_green, mean_blue = ImageStat.Stat(dialog_panel).mean

    return mean_red <= 140 and mean_green <= 115 and mean_blue <= 115


def _looks_like_realm_detail_banner(screenshot_path: Path) -> bool:
    """Realm detail pages (海神/罗刹/天使) have a colorful header strip.

    Year-beast pages (3400/3500...) usually have a gray header row. We use this to
    detect mis-taps into locked/unrelated year beasts and recover early.
    """

    if Image is None or ImageStat is None:
        return True

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            banner = _crop_relative(screenshot, REALM_DETAIL_BANNER_BOX)
            mean_red, mean_green, mean_blue = ImageStat.Stat(banner).mean
    except Exception:  # noqa: BLE001
        return False

    spread = max(mean_red, mean_green, mean_blue) - min(mean_red, mean_green, mean_blue)
    brightness = (mean_red + mean_green + mean_blue) / 3.0
    return brightness >= 70.0 and spread >= 10.0


def _locate_yellow_button_component(
    screenshot_path: Path,
    search_box: tuple[float, float, float, float],
    *,
    min_width: int,
    min_height: int,
) -> dict[str, object] | None:
    if Image is None:
        return None

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return None

    with Image.open(screenshot_path) as screenshot_image:
        screenshot = screenshot_image.convert("RGB")
        search_region, search_origin = _crop_relative_with_offset(
            screenshot,
            search_box,
        )

        mask: set[tuple[int, int]] = set()
        for y in range(search_region.height):
            for x in range(search_region.width):
                red, green, blue = search_region.getpixel((x, y))
                if red >= 180 and green >= 150 and blue <= 180:
                    mask.add((x, y))

    if not mask:
        return None

    visited: set[tuple[int, int]] = set()
    best_component: dict[str, object] | None = None

    for point in tuple(mask):
        if point in visited:
            continue

        stack = [point]
        visited.add(point)
        points: list[tuple[int, int]] = []
        while stack:
            current_x, current_y = stack.pop()
            points.append((current_x, current_y))
            for next_point in (
                (current_x + 1, current_y),
                (current_x - 1, current_y),
                (current_x, current_y + 1),
                (current_x, current_y - 1),
            ):
                if next_point in mask and next_point not in visited:
                    visited.add(next_point)
                    stack.append(next_point)

        xs = [value[0] for value in points]
        ys = [value[1] for value in points]
        width = max(xs) - min(xs) + 1
        height = max(ys) - min(ys) + 1
        if width < min_width or height < min_height:
            continue
        area = width * height
        if area <= 0:
            continue

        # Disabled gray buttons can still contain a few yellow-ish pixels (borders/icons).
        # Require the component to be reasonably "filled" to avoid false positives.
        fill_ratio = len(points) / area
        if fill_ratio < 0.20:
            continue

        aspect_ratio = width / max(1, height)
        if aspect_ratio < 1.6 or aspect_ratio > 6.0:
            continue

        bbox = (
            search_origin[0] + min(xs),
            search_origin[1] + min(ys),
            search_origin[0] + max(xs),
            search_origin[1] + max(ys),
        )
        candidate = {
            "bbox": bbox,
            "center": ((bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2),
            "pixel_count": len(points),
            "fill_ratio": round(fill_ratio, 3),
        }
        if (
            best_component is None
            or candidate["pixel_count"] > best_component["pixel_count"]
        ):
            best_component = candidate

    return best_component


def _try_dismiss_battle_interruptions(
    device: AndroidDeviceClient,
    before_screenshot: Path,
    paths,
    *,
    label: str,
    poll_index: int,
    logger: logging.Logger,
) -> Path | None:
    """Best-effort dismiss of canvas popups that can block the victory dialog.

    Some random in-game popups (e.g. item "使用" prompt) can pause the fight or cover
    the victory confirm button. We cannot rely on the UI tree, so we use lightweight
    screenshot heuristics and a conservative close-tap near the popup's top-right.

    Returns the post-dismiss screenshot when a dismiss tap likely succeeded.
    """

    if Image is None:
        return None

    before_screenshot = Path(before_screenshot)
    if not before_screenshot.exists():
        return None

    # If we are already on a victory dialog we should not try any dismiss taps here.
    if _looks_like_victory_dialog(before_screenshot):
        return None

    # Heuristic: "使用" / other bottom-center prompts contain a wide yellow button in
    # the same area as the victory confirm. Those prompts usually sit lower than the
    # victory dialog confirm button.
    interrupt_button = _locate_yellow_button_component(
        before_screenshot,
        VICTORY_CONFIRM_BUTTON_SEARCH_BOX,
        min_width=ACTIVE_BUTTON_MIN_WIDTH,
        min_height=ACTIVE_BUTTON_MIN_HEIGHT,
    )
    if interrupt_button is None:
        return None

    center = interrupt_button.get("center")
    bbox = interrupt_button.get("bbox")
    if (
        not isinstance(center, tuple)
        or len(center) != 2
        or not isinstance(bbox, tuple)
        or len(bbox) != 4
    ):
        return None

    with Image.open(before_screenshot) as screenshot_image:
        width, height = screenshot_image.size

    # Only attempt dismiss when the prompt sits very low; this avoids interfering
    # with regular victory dialogs (confirm is higher) and normal combat UI.
    if center[1] < int(height * 0.67):
        return None

    candidate_offsets = (
        (0.06, 0.08),
        (0.05, 0.07),
        (0.07, 0.09),
    )
    for offset_index, (dx_ratio, dy_ratio) in enumerate(candidate_offsets, start=1):
        close_x = min(width - 1, int(bbox[2] + width * dx_ratio))
        close_y = max(0, int(bbox[1] - height * dy_ratio))
        tap_point = (close_x, close_y)
        logger.info(
            "Trying to dismiss battle interruption via close candidate %s/%s at %s (button_center=%s bbox=%s)",
            offset_index,
            len(candidate_offsets),
            tap_point,
            center,
            bbox,
        )
        try:
            device.tap(*tap_point)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Dismiss battle interruption tap failed at %s: %s", tap_point, exc)
            continue

        time.sleep(0.8)
        after_screenshot = (
            paths.screenshots_dir
            / f"{label}_battle_interrupt_dismiss_{poll_index}_{offset_index}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(after_screenshot)

        # If the interrupt button disappears or moves up, assume the popup is gone.
        after_button = _locate_yellow_button_component(
            after_screenshot,
            VICTORY_CONFIRM_BUTTON_SEARCH_BOX,
            min_width=ACTIVE_BUTTON_MIN_WIDTH,
            min_height=ACTIVE_BUTTON_MIN_HEIGHT,
        )
        if after_button is None:
            logger.info("Battle interruption dismissed (button disappeared). after=%s", after_screenshot)
            return after_screenshot

        after_center = after_button.get("center")
        if (
            isinstance(after_center, tuple)
            and len(after_center) == 2
            and after_center[1] < int(height * 0.67)
        ):
            logger.info(
                "Battle interruption likely dismissed (button moved up). after=%s after_center=%s",
                after_screenshot,
                after_center,
            )
            return after_screenshot

    return None


def _wait_for_victory_dialog(
    device: AndroidDeviceClient,
    paths,
    *,
    label: str,
    logger: logging.Logger,
    initial_screenshot: Path,
    poll_interval_seconds: float,
    timeout_seconds: float,
) -> tuple[Path | None, Path | None, dict[str, object] | None]:
    initial_confirm_button = _locate_victory_confirm_button(initial_screenshot)
    if initial_confirm_button is not None:
        return None, initial_screenshot, initial_confirm_button

    battle_screenshot: Path | None = None
    poll_count = max(1, int((timeout_seconds + poll_interval_seconds - 1) // poll_interval_seconds))
    for poll_index in range(1, poll_count + 1):
        time.sleep(poll_interval_seconds)
        screenshot_path = (
            paths.screenshots_dir
            / f"{label}_battle_followup_{poll_index}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(screenshot_path)
        confirm_button = _locate_victory_confirm_button(screenshot_path)
        logger.info(
            "Victory follow-up poll %s/%s for %s. screenshot=%s confirm_found=%s",
            poll_index,
            poll_count,
            label,
            screenshot_path,
            confirm_button is not None,
        )
        if confirm_button is not None:
            return battle_screenshot, screenshot_path, confirm_button

        dismissed_screenshot = _try_dismiss_battle_interruptions(
            device,
            screenshot_path,
            paths,
            label=label,
            poll_index=poll_index,
            logger=logger,
        )
        if dismissed_screenshot is not None:
            confirm_button = _locate_victory_confirm_button(dismissed_screenshot)
            logger.info(
                "Re-check after dismiss attempt for %s. screenshot=%s confirm_found=%s",
                label,
                dismissed_screenshot,
                confirm_button is not None,
            )
            if confirm_button is not None:
                return battle_screenshot, dismissed_screenshot, confirm_button

        if battle_screenshot is None:
            battle_screenshot = screenshot_path

    return battle_screenshot, None, None


def _save_victory_reward_crop(
    victory_screenshot: Path,
    paths,
    *,
    label: str,
) -> Path:
    if Image is None:
        raise RuntimeError("Pillow is required to crop the victory reward panel.")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destination = paths.screenshots_dir / f"{label}_reward_crop_{timestamp}.png"
    with Image.open(victory_screenshot) as victory_image:
        reward_panel = _crop_relative(victory_image.convert("RGB"), VICTORY_REWARD_CROP_BOX)
        reward_panel.save(destination)
    return destination


def _looks_like_white_loading_screen(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    with Image.open(screenshot_path) as screenshot_image:
        mean_red, mean_green, mean_blue = ImageStat.Stat(
            screenshot_image.convert("RGB")
        ).mean
    return mean_red >= 240 and mean_green >= 240 and mean_blue >= 240


def _looks_like_account_loading_ui(ui_dump_path: Path | None) -> bool:
    if ui_dump_path is None or not ui_dump_path.exists():
        return False

    xml = ui_dump_path.read_text(encoding="utf-8", errors="replace")
    return (
        'resource-id="com.qcfx.dldljshjb:id/brAccount"' in xml
        and 'resource-id="com.qcfx.dldljshjb:id/brSwitch"' in xml
    )


def _locate_exact_template(
    screenshot_path: Path,
    template_path: Path,
    search_box: tuple[float, float, float, float],
    max_score: float | None = None,
    *,
    ignore_right_fraction: float | None = None,
) -> dict[str, object] | None:
    if Image is None or ImageChops is None or ImageStat is None:
        return None

    screenshot_path = Path(screenshot_path)
    template_path = Path(template_path)
    if not screenshot_path.exists() or not template_path.exists():
        return None

    with (
        Image.open(screenshot_path) as screenshot_image,
        Image.open(template_path) as template_image,
    ):
        screenshot = screenshot_image.convert("RGB")
        template = template_image.convert("RGB")
        template_cmp = template
        compare_width = template.width
        if ignore_right_fraction is not None:
            compare_width = max(8, int(template.width * ignore_right_fraction))
            template_cmp = template.crop((0, 0, compare_width, template.height))
        search_region, search_origin = _crop_relative_with_offset(
            screenshot,
            search_box,
        )
        if (
            template.width > search_region.width
            or template.height > search_region.height
        ):
            return None

        best_score: float | None = None
        best_left = 0
        best_top = 0
        for top in range(0, search_region.height - template.height + 1, 2):
            for left in range(0, search_region.width - template.width + 1, 2):
                candidate = search_region.crop(
                    (
                        left,
                        top,
                        left + compare_width,
                        top + template.height,
                    )
                )
                diff = ImageChops.difference(candidate, template_cmp)
                score = sum(ImageStat.Stat(diff).mean) / 3
                if best_score is None or score < best_score:
                    best_score = score
                    best_left = left
                    best_top = top

        if best_score is None:
            return None

        if max_score is not None and best_score > max_score:
            return None

        left = search_origin[0] + best_left
        top = search_origin[1] + best_top
        bbox = (
            left,
            top,
            left + template.width,
            top + template.height,
        )
        return {
            "score": round(best_score, 2),
            "bbox": bbox,
            "center": (left + template.width // 2, top + template.height // 2),
        }


def _is_challenge_button_active(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    with Image.open(screenshot_path) as screenshot_image:
        screenshot = screenshot_image.convert("RGB")
        button_core = _crop_relative(screenshot, CHALLENGE_BUTTON_CORE_BOX)
        mean_red, mean_green, mean_blue = ImageStat.Stat(button_core).mean
        return mean_red >= 185 and mean_green >= 175 and mean_blue <= 175


def _match_daily_required_row(
    row_signature: "Image.Image",
    reference_templates: list[tuple[str, "Image.Image"]],
) -> tuple[str | None, float]:
    best_key: str | None = None
    best_score = 999.0
    for task_key, template_crop in reference_templates:
        diff = ImageChops.difference(row_signature, template_crop)
        score = sum(ImageStat.Stat(diff).mean) / 3
        if score < best_score:
            best_key = task_key
            best_score = round(score, 2)
    return best_key, best_score


def _classify_daily_required_button(button_crop: "Image.Image") -> str:
    width, height = button_crop.size
    core = button_crop.crop(
        (
            int(width * 0.15),
            int(height * 0.10),
            int(width * 0.85),
            int(height * 0.90),
        )
    )
    pixels = list(core.getdata())
    total_pixels = max(1, len(pixels))
    warm_ratio = sum(
        1
        for red, green, blue in pixels
        if red > 190 and green > 160 and blue < 150
    ) / total_pixels
    cool_ratio = sum(
        1
        for red, green, blue in pixels
        if blue > 200 and green > 180 and red < 185
    ) / total_pixels
    if warm_ratio >= 0.05 and cool_ratio < 0.04:
        return "claim"
    if cool_ratio >= 0.05:
        return "go"
    mean_red, mean_green, mean_blue = ImageStat.Stat(core).mean
    if mean_red >= 180 and mean_green >= 180 and mean_blue >= 180:
        return "inactive"
    return "unknown"


def _extract_daily_required_row_signature(row_crop: "Image.Image") -> "Image.Image":
    return _crop_relative(row_crop, DAILY_REQUIRED_ROW_SIGNATURE_RELATIVE_BOX)


def _daily_required_row_present(row_crop: "Image.Image") -> bool:
    probe = _crop_relative(row_crop, DAILY_REQUIRED_ROW_PRESENCE_RELATIVE_BOX)
    stat = ImageStat.Stat(probe)
    mean_brightness = sum(stat.mean) / 3
    spread = sum(stat.stddev) / 3
    return mean_brightness < 245 and spread >= 12


def _daily_required_row_fingerprint(row_crop: "Image.Image") -> str:
    signature = _extract_daily_required_row_signature(row_crop)
    grayscale = signature.convert("L").resize((8, 8))
    pixels = list(grayscale.getdata())
    if not pixels:
        return "0" * 64
    avg = sum(pixels) / len(pixels)
    return "".join("1" if pixel >= avg else "0" for pixel in pixels)


def _daily_required_task_identity(task: DailyRequiredTaskRow) -> str:
    if not task.task_key.startswith("unknown_slot_"):
        return f"known:{task.task_key}"
    return f"unknown:{task.fingerprint}"


def _scroll_daily_required_list(
    device: AndroidDeviceClient,
    *,
    direction: str,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
    max_steps: int = 1,
) -> bool:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    paths = get_project_paths()
    paths.ensure()

    if direction not in {"up", "down"}:
        raise ValueError("direction must be 'up' or 'down'")

    moved = False
    for attempt in range(1, max_steps + 1):
        before_screenshot, _ = _capture_debug_state(
            device,
            paths,
            label=f"scroll_daily_required_{direction}",
            attempt=attempt,
            stage="before",
            dump_ui=False,
            logger=runtime_logger,
        )
        if direction == "up":
            start_x, start_y = _point_from_relative_ratio(
                before_screenshot,
                DAILY_REQUIRED_SCROLL_UP_START_RATIO,
            )
            end_x, end_y = _point_from_relative_ratio(
                before_screenshot,
                DAILY_REQUIRED_SCROLL_UP_END_RATIO,
            )
        else:
            start_x, start_y = _point_from_relative_ratio(
                before_screenshot,
                DAILY_REQUIRED_SCROLL_DOWN_START_RATIO,
            )
            end_x, end_y = _point_from_relative_ratio(
                before_screenshot,
                DAILY_REQUIRED_SCROLL_DOWN_END_RATIO,
            )
        device.swipe(
            start_x,
            start_y,
            end_x,
            end_y,
            duration_ms=DAILY_REQUIRED_SCROLL_DURATION_MS,
        )
        time.sleep(0.8)
        after_screenshot, _ = _capture_debug_state(
            device,
            paths,
            label=f"scroll_daily_required_{direction}",
            attempt=attempt,
            stage="after",
            dump_ui=False,
            logger=runtime_logger,
        )
        content_change = detector.measure_content_change(
            before_screenshot,
            after_screenshot,
            crop_box=DAILY_REQUIRED_LIST_CONTENT_BOX,
        )
        runtime_logger.info(
            "Daily-required scroll %s attempt %s content_change=%.2f",
            direction,
            attempt,
            content_change,
        )
        if content_change < DAILY_REQUIRED_SCROLL_CHANGE_THRESHOLD:
            break
        moved = True
    return moved


def _try_dismiss_daily_required_dialog_overlay(
    device: AndroidDeviceClient,
    before_screenshot: Path,
    *,
    detector: PageDetector,
    logger: logging.Logger,
    attempt: int,
) -> bool:
    paths = get_project_paths()
    paths.ensure()

    for index, ratio in enumerate(DAILY_REQUIRED_DIALOG_CLOSE_CANDIDATE_RATIOS, start=1):
        tap_point = _point_from_relative_ratio(before_screenshot, ratio)
        logger.info(
            "Trying to dismiss daily-required overlay via candidate %s/%s at %s",
            index,
            len(DAILY_REQUIRED_DIALOG_CLOSE_CANDIDATE_RATIOS),
            tap_point,
        )
        device.tap(*tap_point)
        time.sleep(0.8)
        after_screenshot, after_ui_dump = _capture_debug_state(
            device,
            paths,
            label="ensure_daily_required_page",
            attempt=attempt,
            stage=f"dismiss_daily_required_overlay_{index}",
            dump_ui=False,
            logger=logger,
        )
        content_change = detector.measure_content_change(
            before_screenshot,
            after_screenshot,
            crop_box=CONTENT_CHANGE_BOX,
        )
        after_page = detector.detect(after_screenshot, after_ui_dump).page_name
        logger.info(
            "Daily-required overlay dismiss candidate %s content_change=%.2f page=%s after=%s",
            index,
            content_change,
            after_page,
            after_screenshot,
        )
        if after_page == DAILY_REQUIRED_PAGE and content_change >= GAME_DIALOG_DISMISS_CONTENT_CHANGE_THRESHOLD:
            return True
    return False


def _execute_daily_required_task_row(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector | None = None,
    logger: logging.Logger | None = None,
) -> DailyRequiredTaskExecution:
    runtime_logger = logger or logging.getLogger("android_game_bot.actions")
    detector = page_detector or PageDetector(runtime_logger)
    live_task = _locate_daily_required_task_for_execution(
        device,
        task,
        page_detector=detector,
        logger=runtime_logger,
    )
    if live_task is None:
        return DailyRequiredTaskExecution(
            task_key=task.task_key,
            display_name=task.display_name,
            fingerprint=task.fingerprint,
            action="skip",
            success=False,
            final_page=DAILY_REQUIRED_PAGE,
            last_error="failed to relocate task before execution",
        )
    if task.button_state == "claim":
        return _execute_daily_required_claim_task(
            device,
            live_task,
            page_detector=detector,
            logger=runtime_logger,
        )
    if task.button_state == "go":
        return _execute_daily_required_go_task(
            device,
            live_task,
            page_detector=detector,
            logger=runtime_logger,
        )
    return DailyRequiredTaskExecution(
        task_key=task.task_key,
        display_name=task.display_name,
        fingerprint=task.fingerprint,
        action="skip",
        success=False,
        final_page=DAILY_REQUIRED_PAGE,
        last_error=f"unsupported button_state={task.button_state}",
    )


def _select_daily_required_task_for_phase1(
    tasks: list[DailyRequiredTaskRow],
    *,
    processed_ids: set[str],
    allow_go_execution: bool,
) -> DailyRequiredTaskRow | None:
    known_claim_candidates: list[DailyRequiredTaskRow] = []
    unknown_claim_candidates: list[DailyRequiredTaskRow] = []
    go_candidates: list[DailyRequiredTaskRow] = []

    for task in tasks:
        identity = _daily_required_task_identity(task)
        if identity in processed_ids:
            continue
        if task.button_state == "claim":
            if task.task_key in DAILY_REQUIRED_KNOWN_TASK_KEYS:
                known_claim_candidates.append(task)
            else:
                unknown_claim_candidates.append(task)
        elif task.button_state == "go" and task.task_key in DAILY_REQUIRED_KNOWN_TASK_KEYS:
            go_candidates.append(task)

    if known_claim_candidates:
        return sorted(known_claim_candidates, key=lambda item: item.slot_index)[0]
    if unknown_claim_candidates:
        return sorted(unknown_claim_candidates, key=lambda item: item.slot_index)[0]
    if allow_go_execution and go_candidates:
        return sorted(go_candidates, key=lambda item: item.slot_index)[0]
    return None


def _execute_daily_required_claim_task(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> DailyRequiredTaskExecution:
    paths = get_project_paths()
    paths.ensure()

    before_screenshot, before_ui_dump = _capture_debug_state(
        device,
        paths,
        label=f"daily_required_claim_{task.task_key}",
        attempt=1,
        stage="before",
        dump_ui=False,
        logger=logger,
    )
    before_page = page_detector.detect(before_screenshot, before_ui_dump).page_name
    if before_page != DAILY_REQUIRED_PAGE:
        return DailyRequiredTaskExecution(
            task_key=task.task_key,
            display_name=task.display_name,
            fingerprint=task.fingerprint,
            action="claim",
            success=False,
            final_page=before_page,
            before_screenshot_path=str(before_screenshot),
            last_error=f"claim started outside {DAILY_REQUIRED_PAGE}: {before_page}",
        )

    logger.info(
        "Claiming daily task task_key=%s display_name=%s center=%s",
        task.task_key,
        task.display_name,
        task.button_center,
    )
    device.tap(*task.button_center)
    time.sleep(DAILY_REQUIRED_ACTION_DELAY_SECONDS)

    after_screenshot, after_ui_dump = _capture_debug_state(
        device,
        paths,
        label=f"daily_required_claim_{task.task_key}",
        attempt=1,
        stage="after",
        dump_ui=False,
        logger=logger,
    )
    after_page = page_detector.detect(after_screenshot, after_ui_dump).page_name

    if after_page != DAILY_REQUIRED_PAGE:
        if not ensure_daily_required_page(
            device,
            page_detector=page_detector,
            logger=logger,
        ).success:
            return DailyRequiredTaskExecution(
                task_key=task.task_key,
                display_name=task.display_name,
                fingerprint=task.fingerprint,
                action="claim",
                success=False,
                final_page=after_page,
                before_screenshot_path=str(before_screenshot),
                after_screenshot_path=str(after_screenshot),
                last_error="claim changed page but failed to recover daily_required",
            )

    changed = page_detector.measure_content_change(
        before_screenshot,
        after_screenshot,
        crop_box=CONTENT_CHANGE_BOX,
    ) >= DAILY_REQUIRED_ROW_CHANGE_THRESHOLD
    post_claim_task = None
    for _ in range(3):
        post_claim_task = _locate_daily_required_task_for_execution(
            device,
            task,
            page_detector=page_detector,
            logger=logger,
        )
        if post_claim_task is None or post_claim_task.button_state != "claim":
            changed = True
            break
        time.sleep(0.8)
    return DailyRequiredTaskExecution(
        task_key=task.task_key,
        display_name=task.display_name,
        fingerprint=task.fingerprint,
        action="claim",
        success=changed,
        final_page=after_page,
        before_screenshot_path=str(before_screenshot),
        after_screenshot_path=str(after_screenshot),
        last_error=None if changed else "claim did not change the list state",
    )


def _locate_daily_required_task_for_execution(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> DailyRequiredTaskRow | None:
    ensure_result = ensure_daily_required_page(
        device,
        page_detector=page_detector,
        logger=logger,
    )
    if not ensure_result.success:
        return None

    scroll_daily_required_to_top(
        device,
        page_detector=page_detector,
        logger=logger,
    )

    target_identity = _daily_required_task_identity(task)
    for _ in range(DAILY_REQUIRED_MAX_SCROLL_STEPS):
        visible_result = scan_daily_required_visible_tasks(
            device,
            page_detector=page_detector,
            logger=logger,
        )
        if not visible_result.success:
            return None
        for candidate in visible_result.tasks:
            if _daily_required_task_identity(candidate) == target_identity:
                return candidate
        if not _scroll_daily_required_list(
            device,
            direction="up",
            page_detector=page_detector,
            logger=logger,
            max_steps=1,
        ):
            break
    return None


def _execute_daily_required_go_task(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> DailyRequiredTaskExecution:
    if task.task_key == "hunt_beast_forest_task":
        return _execute_daily_required_go_hunt_beast_forest(
            device,
            task,
            page_detector=page_detector,
            logger=logger,
        )
    if task.task_key == "academy_trial_task":
        return _execute_daily_required_go_generic(
            device,
            task,
            expected_label="academy_trial",
            page_detector=page_detector,
            logger=logger,
        )
    if task.task_key == "slaying_city_task":
        return _execute_daily_required_go_generic(
            device,
            task,
            expected_label="slaying_city",
            page_detector=page_detector,
            logger=logger,
        )
    if task.task_key == "arena_task":
        return _execute_daily_required_go_arena(
            device,
            task,
            page_detector=page_detector,
            logger=logger,
        )
    if task.task_key == "jingyang_mountains_task":
        return _execute_daily_required_go_generic(
            device,
            task,
            expected_label="jingyang_mountains",
            page_detector=page_detector,
            logger=logger,
        )
    return DailyRequiredTaskExecution(
        task_key=task.task_key,
        display_name=task.display_name,
        fingerprint=task.fingerprint,
        action="go",
        success=False,
        final_page=DAILY_REQUIRED_PAGE,
        last_error="no go handler configured for task",
    )


def _execute_daily_required_go_hunt_beast_forest(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> DailyRequiredTaskExecution:
    result = _tap_daily_required_go_and_return(
        device,
        task,
        page_detector=page_detector,
        logger=logger,
    )
    return DailyRequiredTaskExecution(
        task_key=task.task_key,
        display_name=task.display_name,
        fingerprint=task.fingerprint,
        action="go_hunt_beast_forest",
        success=result["success"],
        final_page=result["final_page"],
        before_screenshot_path=result["before"],
        after_screenshot_path=result["after"],
        last_error=result["last_error"],
    )


def _execute_daily_required_go_generic(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    expected_label: str,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> DailyRequiredTaskExecution:
    result = _tap_daily_required_go_and_return(
        device,
        task,
        page_detector=page_detector,
        logger=logger,
    )
    return DailyRequiredTaskExecution(
        task_key=task.task_key,
        display_name=task.display_name,
        fingerprint=task.fingerprint,
        action=f"go_{expected_label}",
        success=result["success"],
        final_page=result["final_page"],
        before_screenshot_path=result["before"],
        after_screenshot_path=result["after"],
        last_error=result["last_error"],
    )


def _execute_daily_required_go_arena(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> DailyRequiredTaskExecution:
    open_result = _open_arena_home_from_task_row(
        device,
        task,
        page_detector=page_detector,
        logger=logger,
    )
    if not open_result["success"]:
        return DailyRequiredTaskExecution(
            task_key=task.task_key,
            display_name=task.display_name,
            fingerprint=task.fingerprint,
            action="go_arena",
            success=False,
            final_page=str(open_result["final_page"]),
            before_screenshot_path=open_result["before"],
            after_screenshot_path=open_result["after"],
            last_error=str(open_result["last_error"]),
        )

    arena_result = run_daily_required_arena_task(
        device,
        max_runs=10,
        page_detector=page_detector,
        logger=logger,
    )
    return DailyRequiredTaskExecution(
        task_key=task.task_key,
        display_name=task.display_name,
        fingerprint=task.fingerprint,
        action="arena_runs",
        success=arena_result.success,
        final_page=arena_result.final_page,
        before_screenshot_path=open_result["before"],
        after_screenshot_path=arena_result.last_screenshot_path,
        last_error=arena_result.last_error,
    )


def _tap_daily_required_go_and_return(
    device: AndroidDeviceClient,
    task: DailyRequiredTaskRow,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
) -> dict[str, object]:
    paths = get_project_paths()
    paths.ensure()

    before_screenshot, before_ui_dump = _capture_debug_state(
        device,
        paths,
        label=f"daily_required_go_{task.task_key}",
        attempt=1,
        stage="before",
        dump_ui=False,
        logger=logger,
    )
    before_page = page_detector.detect(before_screenshot, before_ui_dump).page_name
    if before_page != DAILY_REQUIRED_PAGE:
        return {
            "success": False,
            "final_page": before_page,
            "before": str(before_screenshot),
            "after": None,
            "last_error": f"go started outside {DAILY_REQUIRED_PAGE}: {before_page}",
        }

    logger.info(
        "Entering daily task task_key=%s display_name=%s center=%s",
        task.task_key,
        task.display_name,
        task.button_center,
    )
    device.tap(*task.button_center)
    time.sleep(DAILY_REQUIRED_ACTION_DELAY_SECONDS)

    after_screenshot, after_ui_dump = _capture_debug_state(
        device,
        paths,
        label=f"daily_required_go_{task.task_key}",
        attempt=1,
        stage="after",
        dump_ui=False,
        logger=logger,
    )
    after_page = page_detector.detect(after_screenshot, after_ui_dump).page_name
    content_change = page_detector.measure_content_change(
        before_screenshot,
        after_screenshot,
        crop_box=CONTENT_CHANGE_BOX,
    )
    if after_page == DAILY_REQUIRED_PAGE and content_change < DAILY_REQUIRED_ROW_CHANGE_THRESHOLD:
        return {
            "success": False,
            "final_page": after_page,
            "before": str(before_screenshot),
            "after": str(after_screenshot),
            "last_error": f"go tap did not leave daily_required (content_change={content_change:.2f})",
        }

    return_result = ensure_daily_required_page(
        device,
        page_detector=page_detector,
        logger=logger,
    )
    return {
        "success": return_result.success,
        "final_page": after_page,
        "before": str(before_screenshot),
        "after": str(after_screenshot),
        "last_error": return_result.last_error,
    }


def _wait_for_arena_match_button(
    device: AndroidDeviceClient,
    *,
    page_detector: PageDetector,
    logger: logging.Logger,
    label: str,
) -> tuple[Path | None, bool]:
    paths = get_project_paths()
    paths.ensure()

    poll_count = max(
        1,
        int(
            DAILY_REQUIRED_GO_ARENA_WAIT_TIMEOUT_SECONDS
            / DAILY_REQUIRED_GO_ARENA_POLL_INTERVAL_SECONDS
        ),
    )
    last_screenshot: Path | None = None
    for poll_index in range(1, poll_count + 1):
        screenshot_path, ui_dump_path = _capture_debug_state(
            device,
            paths,
            label=label,
            attempt=1,
            stage=f"arena_wait_{poll_index}",
            dump_ui=False,
            logger=logger,
        )
        last_screenshot = screenshot_path
        current_page = page_detector.detect(screenshot_path, ui_dump_path).page_name
        looks_like_arena = _looks_like_arena_page(screenshot_path)
        logger.info(
            "Arena wait poll %s/%s screenshot=%s page=%s looks_like_arena=%s",
            poll_index,
            poll_count,
            screenshot_path,
            current_page,
            looks_like_arena,
        )
        if current_page != DAILY_REQUIRED_PAGE and looks_like_arena:
            return screenshot_path, True
        time.sleep(DAILY_REQUIRED_GO_ARENA_POLL_INTERVAL_SECONDS)

    return last_screenshot, False


def _looks_like_arena_page(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            title_crop = _crop_relative(screenshot, (0.34, 0.07, 0.66, 0.13))
            center_crop = _crop_relative(screenshot, (0.30, 0.24, 0.70, 0.55))
            button_crop = _crop_relative(screenshot, (0.39, 0.80, 0.61, 0.87))
            left_crop = _crop_relative(screenshot, (0.20, 0.19, 0.44, 0.46))
            right_crop = _crop_relative(screenshot, (0.56, 0.19, 0.80, 0.46))
            title_stat = ImageStat.Stat(title_crop)
            center_stat = ImageStat.Stat(center_crop)
            button_stat = ImageStat.Stat(button_crop)
            left_stat = ImageStat.Stat(left_crop)
            right_stat = ImageStat.Stat(right_crop)
    except Exception:  # noqa: BLE001
        return False

    title_mean = sum(title_stat.mean) / 3
    center_std = sum(center_stat.stddev) / 3
    button_mean_red, button_mean_green, button_mean_blue = button_stat.mean
    left_mean_red, _, left_mean_blue = left_stat.mean
    right_mean_red, _, right_mean_blue = right_stat.mean
    return (
        title_mean <= 90
        and center_std >= 45
        and button_mean_red >= 85
        and button_mean_green >= 80
        and button_mean_blue <= 110
        and (left_mean_red - left_mean_blue) >= 8
        and (right_mean_blue - right_mean_red) >= 8
    )


def _looks_like_arena_reward_page(screenshot_path: Path) -> bool:
    if Image is None or ImageStat is None:
        return False

    screenshot_path = Path(screenshot_path)
    if not screenshot_path.exists():
        return False

    try:
        with Image.open(screenshot_path) as screenshot_image:
            screenshot = screenshot_image.convert("RGB")
            title_crop = _crop_relative(screenshot, (0.34, 0.07, 0.66, 0.13))
            center_crop = _crop_relative(screenshot, (0.20, 0.20, 0.80, 0.72))
            table_crop = _crop_relative(screenshot, (0.10, 0.14, 0.90, 0.74))
            title_stat = ImageStat.Stat(title_crop)
            center_stat = ImageStat.Stat(center_crop)
            table_stat = ImageStat.Stat(table_crop)
    except Exception:  # noqa: BLE001
        return False

    title_mean = sum(title_stat.mean) / 3
    center_mean = sum(center_stat.mean) / 3
    center_std = sum(center_stat.stddev) / 3
    table_mean = sum(table_stat.mean) / 3
    return (
        title_mean <= 90
        and center_mean >= 180
        and center_std <= 42
        and table_mean >= 180
    )


def _box_center_from_relative(
    screenshot_path: Path,
    crop_box: tuple[float, float, float, float],
) -> tuple[int, int]:
    with Image.open(screenshot_path) as screenshot_image:
        width, height = screenshot_image.size
    left, top, right, bottom = _resolve_relative_box((width, height), crop_box)
    return ((left + right) // 2, (top + bottom) // 2)


def _point_from_relative_ratio(
    screenshot_path: Path,
    point_ratio: tuple[float, float],
) -> tuple[int, int]:
    with Image.open(screenshot_path) as screenshot_image:
        width, height = screenshot_image.size
    return (int(width * point_ratio[0]), int(height * point_ratio[1]))


def _crop_relative(
    image: "Image.Image",
    crop_box: tuple[float, float, float, float],
) -> "Image.Image":
    left, top, right, bottom = _resolve_relative_box(image.size, crop_box)
    return image.crop((left, top, right, bottom))


def _crop_relative_with_offset(
    image: "Image.Image",
    crop_box: tuple[float, float, float, float],
) -> tuple["Image.Image", tuple[int, int]]:
    left, top, right, bottom = _resolve_relative_box(image.size, crop_box)
    return image.crop((left, top, right, bottom)), (left, top)


def _resolve_relative_box(
    size: tuple[int, int],
    crop_box: tuple[float, float, float, float],
) -> tuple[int, int, int, int]:
    width, height = size
    left = int(width * crop_box[0])
    top = int(height * crop_box[1])
    right = int(width * crop_box[2])
    bottom = int(height * crop_box[3])
    return left, top, right, bottom
