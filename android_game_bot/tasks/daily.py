from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from ..actions import REALM_WATCH_PRIORITY, enter_game_main_page, watch_realm_refresh_and_fight
from ..config import get_project_paths
from ..config import load_runtime_config
from ..device import AndroidDeviceClient
from ..logging_utils import setup_logging
from ..page_detector import PageDetector
from ..popup_handler import PopupHandler


@dataclass(frozen=True)
class DailyRunResult:
    success: bool
    steps: list[str] = field(default_factory=list)
    note: str = ""
    screenshot_path: str | None = None


class DailyTask:
    def __init__(
        self,
        device: AndroidDeviceClient,
        page_detector: PageDetector | None = None,
        popup_handler: PopupHandler | None = None,
        app_package: str | None = None,
        app_activity: str | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.device = device
        self.logger = logger or logging.getLogger("android_game_bot.tasks.daily")
        self.page_detector = page_detector or PageDetector(self.logger)
        self.popup_handler = popup_handler or PopupHandler(device, self.logger)
        self.app_package = app_package
        self.app_activity = app_activity

    def run(
        self,
        *,
        poll_interval_seconds: float = 5.0,
        region_keys: tuple[str, ...] = REALM_WATCH_PRIORITY,
        top_priority_grace_seconds: float = 10.0,
        top_priority_grace_poll_seconds: float = 2.0,
        recheck_top_priority_before_lower_fight: bool = True,
        recheck_top_min_interval_seconds: float = 30.0,
        recheck_top_skip_if_remaining_seconds_gt: float = 60.0,
        prewake_seconds: float = 120.0,
        cooldown_seconds: float = 3600.0,
        timeout_seconds: float | None = None,
    ) -> DailyRunResult:
        self.logger.info("Starting realm watch daily run.")
        paths = get_project_paths()
        paths.ensure()

        steps = ["connect_device"]
        note_parts: list[str] = []
        note_parts.append(f"Watching regions: {', '.join(region_keys)}")

        if self.app_package:
            self.device.start_app(
                self.app_package,
                self.app_activity,
                stop_first=True,
            )
            steps.append("launch_app")
            note_parts.append(f"Launched app: {self.app_package}")

        dismissed = self.popup_handler.dismiss_system_popups()
        steps.append("dismiss_system_popups")

        if self.app_package:
            enter_result = enter_game_main_page(
                self.device,
                page_detector=self.page_detector,
                logger=self.logger,
            )
            steps.append("enter_game_main_page")
            if not enter_result.success:
                note_parts.append(
                    f"Enter game failed: {enter_result.last_error or 'unknown error'}"
                )
                screenshot_path = (
                    paths.screenshots_dir
                    / f"daily_run_enter_game_failed_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                )
                self.device.screenshot(screenshot_path)
                steps.append("capture_daily_screenshot")
                return DailyRunResult(
                    success=False,
                    steps=steps,
                    note=" ".join(note_parts),
                    screenshot_path=str(screenshot_path),
                )

        watch_result = watch_realm_refresh_and_fight(
            self.device,
            region_keys=region_keys,
            page_detector=self.page_detector,
            popup_handler=self.popup_handler,
            poll_interval_seconds=poll_interval_seconds,
            top_priority_grace_seconds=top_priority_grace_seconds,
            top_priority_grace_poll_seconds=top_priority_grace_poll_seconds,
            recheck_top_priority_before_lower_fight=recheck_top_priority_before_lower_fight,
            recheck_top_min_interval_seconds=recheck_top_min_interval_seconds,
            recheck_top_skip_if_remaining_seconds_gt=recheck_top_skip_if_remaining_seconds_gt,
            prewake_seconds=prewake_seconds,
            cooldown_seconds=cooldown_seconds,
            timeout_seconds=timeout_seconds,
            logger=self.logger,
        )
        steps.append("watch_realm_refresh_and_fight")

        screenshot_path = (
            paths.screenshots_dir
            / f"daily_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        self.device.screenshot(screenshot_path)
        steps.append("capture_daily_screenshot")

        if dismissed:
            note_parts.append(f"Dismissed popups: {dismissed}")
        note_parts.append(
            "Completed regions: "
            + (", ".join(watch_result.completed_regions) if watch_result.completed_regions else "none")
        )
        if watch_result.last_error:
            note_parts.append(f"Last error: {watch_result.last_error}")
        note_parts.append(f"Screenshot: {screenshot_path}")
        note = " ".join(note_parts)
        return DailyRunResult(
            success=watch_result.success,
            steps=steps,
            note=note,
            screenshot_path=str(screenshot_path),
        )


def run(
    device: AndroidDeviceClient,
    logger: logging.Logger | None = None,
    app_package: str | None = None,
    app_activity: str | None = None,
    poll_interval_seconds: float = 5.0,
    region_keys: tuple[str, ...] = REALM_WATCH_PRIORITY,
    top_priority_grace_seconds: float = 10.0,
    top_priority_grace_poll_seconds: float = 2.0,
    recheck_top_priority_before_lower_fight: bool = True,
    recheck_top_min_interval_seconds: float = 30.0,
    recheck_top_skip_if_remaining_seconds_gt: float = 60.0,
    prewake_seconds: float = 120.0,
    cooldown_seconds: float = 3600.0,
    timeout_seconds: float | None = None,
) -> DailyRunResult:
    return DailyTask(
        device=device,
        logger=logger,
        app_package=app_package,
        app_activity=app_activity,
    ).run(
        poll_interval_seconds=poll_interval_seconds,
        region_keys=region_keys,
        top_priority_grace_seconds=top_priority_grace_seconds,
        top_priority_grace_poll_seconds=top_priority_grace_poll_seconds,
        recheck_top_priority_before_lower_fight=recheck_top_priority_before_lower_fight,
        recheck_top_min_interval_seconds=recheck_top_min_interval_seconds,
        recheck_top_skip_if_remaining_seconds_gt=recheck_top_skip_if_remaining_seconds_gt,
        prewake_seconds=prewake_seconds,
        cooldown_seconds=cooldown_seconds,
        timeout_seconds=timeout_seconds,
    )


def main() -> int:
    paths = get_project_paths()
    paths.ensure()
    logger, log_path = setup_logging(paths, logger_name="daily_realm_watch")
    runtime = load_runtime_config()

    try:
        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        result = run(
            device,
            logger=logger,
            app_package=runtime.app_package,
            app_activity=runtime.app_activity,
            poll_interval_seconds=runtime.realm_watch_poll_seconds,
            region_keys=runtime.realm_watch_region_keys,
            top_priority_grace_seconds=runtime.realm_watch_top_grace_seconds,
            top_priority_grace_poll_seconds=runtime.realm_watch_top_grace_poll_seconds,
            recheck_top_priority_before_lower_fight=runtime.realm_watch_recheck_top_priority_before_lower_fight,
            recheck_top_min_interval_seconds=runtime.realm_watch_recheck_top_min_interval_seconds,
            recheck_top_skip_if_remaining_seconds_gt=runtime.realm_watch_recheck_top_skip_if_remaining_seconds_gt,
            prewake_seconds=runtime.realm_watch_prewake_seconds,
            cooldown_seconds=runtime.realm_watch_cooldown_seconds,
            timeout_seconds=runtime.realm_watch_timeout_seconds,
        )

        print("Daily realm watch finished.")
        print(f"success: {result.success}")
        print(f"steps: {result.steps}")
        print(f"note: {result.note}")
        print(f"screenshot: {result.screenshot_path}")
        print(f"log_file: {log_path}")
        return 0 if result.success else 1
    except Exception as exc:  # noqa: BLE001
        logger.exception("Daily realm watch failed")
        print("Daily realm watch failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
