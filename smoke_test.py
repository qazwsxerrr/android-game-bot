from __future__ import annotations

from datetime import datetime

from android_game_bot.config import get_project_paths, load_runtime_config
from android_game_bot.device import AndroidDeviceClient
from android_game_bot.logging_utils import setup_logging


def main() -> int:
    paths = get_project_paths()
    paths.ensure()

    logger, log_path = setup_logging(paths, logger_name="smoke_test")
    runtime = load_runtime_config()

    logger.info("Starting smoke test for serial=%s", runtime.device_serial)

    try:
        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        device_info = device.get_device_info()
        screenshot_path = (
            paths.screenshots_dir
            / f"smoke_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(screenshot_path)

        print("Smoke test succeeded.")
        print(f"serial: {device_info.serial}")
        print(f"state: {device_info.state}")
        print(f"brand: {device_info.brand}")
        print(f"model: {device_info.model}")
        print(f"device: {device_info.device_name}")
        print(f"android_version: {device_info.android_version}")
        print(f"sdk: {device_info.sdk}")
        print(f"screen_size: {device_info.screen_size}")
        print(f"uiautomator2_connected: {device_info.uiautomator2_connected}")
        print(f"screenshot: {screenshot_path}")
        print(f"log_file: {log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Smoke test failed")
        print("Smoke test failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
