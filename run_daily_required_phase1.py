from __future__ import annotations

from datetime import datetime

from android_game_bot.actions import (
    run_daily_required_phase1,
    scan_daily_required_all_tasks,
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

    logger, log_path = setup_logging(paths, logger_name="run_daily_required_phase1")
    runtime = load_runtime_config()

    try:
        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        detector = PageDetector(logger)
        dismissed = PopupHandler(device, logger).dismiss_system_popups()
        entry_result = tap_daily_required_entry(
            device,
            page_detector=detector,
            logger=logger,
        )
        if not entry_result.success:
            raise RuntimeError(entry_result.last_error or "failed to open daily required")

        initial_scan = scan_daily_required_all_tasks(
            device,
            page_detector=detector,
            logger=logger,
        )
        if not initial_scan.success:
            raise RuntimeError(initial_scan.last_error or "failed to scan daily tasks")

        phase1_result = run_daily_required_phase1(
            device,
            page_detector=detector,
            logger=logger,
            execute_go_tasks=False,
        )
        if not phase1_result.success:
            raise RuntimeError(phase1_result.last_error or "daily phase1 failed")

        screenshot_path = (
            paths.screenshots_dir
            / f"run_daily_required_phase1_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(screenshot_path)
        final_page = detector.detect(screenshot_path).page_name
        if final_page != DAILY_REQUIRED_PAGE:
            raise RuntimeError(f"phase1 ended on unexpected page: {final_page}")

        print("Run daily required phase1 succeeded.")
        print(f"dismissed_popups: {dismissed}")
        print(f"initial_scan_screenshot: {initial_scan.screenshot_path}")
        for task in initial_scan.tasks:
            print(
                "initial_task: "
                f"task_key={task.task_key} "
                f"display_name={task.display_name} "
                f"button_state={task.button_state} "
                f"fingerprint={task.fingerprint}"
            )
        for execution in phase1_result.executions:
            print(
                "execution: "
                f"task_key={execution.task_key} "
                f"display_name={execution.display_name} "
                f"action={execution.action} "
                f"success={execution.success} "
                f"final_page={execution.final_page} "
                f"before={execution.before_screenshot_path} "
                f"after={execution.after_screenshot_path} "
                f"error={execution.last_error}"
            )
        for task in phase1_result.pending_go_tasks:
            print(
                "pending_go_task: "
                f"task_key={task.task_key} "
                f"display_name={task.display_name} "
                f"button_state={task.button_state} "
                f"fingerprint={task.fingerprint}"
            )
        print(f"screenshot: {screenshot_path}")
        print(f"log_file: {log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Run daily required phase1 failed")
        print("Run daily required phase1 failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
