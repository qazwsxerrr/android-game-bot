from __future__ import annotations

from datetime import datetime

from android_game_bot.actions import (
    scan_daily_required_visible_tasks,
    tap_daily_required_entry,
)
from android_game_bot.config import get_project_paths, load_runtime_config
from android_game_bot.device import AndroidDeviceClient
from android_game_bot.logging_utils import setup_logging
from android_game_bot.page_detector import DAILY_REQUIRED_PAGE, PageDetector
from android_game_bot.popup_handler import PopupHandler


def main() -> int:
    paths = get_project_paths()
    paths.ensure()

    logger, log_path = setup_logging(paths, logger_name="open_daily_required")
    runtime = load_runtime_config()

    try:
        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        detector = PageDetector(logger)
        dismissed = PopupHandler(device, logger).dismiss_system_popups()
        result = tap_daily_required_entry(
            device,
            page_detector=detector,
            logger=logger,
        )

        screenshot_path = (
            paths.screenshots_dir
            / f"open_daily_required_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(screenshot_path)
        final_page = detector.detect(screenshot_path).page_name

        if not result.success or final_page != DAILY_REQUIRED_PAGE:
            raise RuntimeError(
                result.last_error
                or f"failed to open daily required page, final_page={final_page}"
            )

        scan_result = scan_daily_required_visible_tasks(
            device,
            page_detector=detector,
            logger=logger,
        )
        if not scan_result.success:
            raise RuntimeError(
                scan_result.last_error or "failed to scan daily required visible tasks"
            )

        print("Open daily required succeeded.")
        print(f"dismissed_popups: {dismissed}")
        print(f"attempts: {result.attempts}")
        print(f"final_page: {final_page}")
        print(f"screenshot: {screenshot_path}")
        print(f"scan_screenshot: {scan_result.screenshot_path}")
        for task in scan_result.tasks:
            print(
                "visible_task: "
                f"slot={task.slot_index} "
                f"task_key={task.task_key} "
                f"display_name={task.display_name} "
                f"button_state={task.button_state} "
                f"button_center={task.button_center} "
                f"match_score={task.match_score}"
            )
        print(f"log_file: {log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Open daily required failed")
        print("Open daily required failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
