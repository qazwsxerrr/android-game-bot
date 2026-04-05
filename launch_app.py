from __future__ import annotations

from datetime import datetime

from android_game_bot.apk_utils import parse_apk_metadata
from android_game_bot.config import get_project_paths, load_runtime_config
from android_game_bot.device import AndroidDeviceClient
from android_game_bot.logging_utils import setup_logging
from android_game_bot.popup_handler import PopupHandler


def main() -> int:
    paths = get_project_paths()
    paths.ensure()
    logger, log_path = setup_logging(paths, logger_name="launch_app")
    runtime = load_runtime_config()

    try:
        package_name = runtime.app_package
        activity_name = runtime.app_activity

        if not package_name and runtime.apk_path is not None:
            metadata = parse_apk_metadata(
                runtime.apk_path,
                aapt_path=runtime.aapt_path,
                logger=logger,
            )
            package_name = metadata.package_name
            activity_name = activity_name or metadata.launchable_activity

        if not package_name:
            raise RuntimeError(
                "APP_PACKAGE is not set and package name could not be inferred from APK."
            )

        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        if not device.is_package_installed(package_name):
            raise RuntimeError(
                f"Package is not installed on device: {package_name}. Run install_apk.py first."
            )

        launch_output = device.start_app(
            package_name,
            activity_name,
            stop_first=True,
        )
        dismissed = PopupHandler(device, logger).dismiss_system_popups()

        screenshot_path = (
            paths.screenshots_dir
            / f"launch_app_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        )
        device.screenshot(screenshot_path)

        print("Launch succeeded.")
        print(f"package: {package_name}")
        print(f"activity: {activity_name}")
        print(f"app_running: {device.is_app_running(package_name)}")
        print(f"dismissed_popups: {dismissed}")
        print(f"launch_output: {launch_output}")
        print(f"screenshot: {screenshot_path}")
        print(f"log_file: {log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Launch app failed")
        print("Launch failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
