from __future__ import annotations

from datetime import datetime

from android_game_bot.config import get_project_paths, load_runtime_config
from android_game_bot.device import AndroidDeviceClient
from android_game_bot.logging_utils import setup_logging
from android_game_bot.page_detector import PageDetector


def main() -> int:
    paths = get_project_paths()
    paths.ensure()

    logger, log_path = setup_logging(paths, logger_name="detect_current_page")
    runtime = load_runtime_config()

    try:
        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        screenshot_path = paths.screenshots_dir / f"detect_page_{timestamp}.png"
        ui_dump_path = paths.artifacts_dir / f"detect_page_{timestamp}.xml"

        device.screenshot(screenshot_path)
        if device.u2_device is not None:
            device.dump_hierarchy(ui_dump_path)
            current_app = device.get_current_app()
        else:
            current_app = {}

        result = PageDetector(logger).detect(screenshot_path, ui_dump_path)

        print("Page detection succeeded.")
        print(f"page_name: {result.page_name}")
        print(f"confidence: {result.confidence}")
        print(f"current_app: {current_app}")
        print(f"screenshot: {screenshot_path}")
        print(f"ui_dump: {ui_dump_path}")
        for key, value in result.metadata.items():
            print(f"{key}: {value}")
        print(f"log_file: {log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Current page detection failed")
        print("Page detection failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
