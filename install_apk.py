from __future__ import annotations

from android_game_bot.apk_utils import parse_apk_metadata
from android_game_bot.config import get_project_paths, load_runtime_config
from android_game_bot.device import AndroidDeviceClient
from android_game_bot.logging_utils import setup_logging


def main() -> int:
    paths = get_project_paths()
    paths.ensure()
    logger, log_path = setup_logging(paths, logger_name="install_apk")
    runtime = load_runtime_config()

    if runtime.apk_path is None:
        print("Install failed.")
        print("error: APK_PATH is not set and no default APK was found in project root.")
        print(f"log_file: {log_path}")
        return 1

    try:
        apk_metadata = parse_apk_metadata(
            runtime.apk_path,
            aapt_path=runtime.aapt_path,
            logger=logger,
        )

        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        device.install_apk(runtime.apk_path)
        installed = device.is_package_installed(apk_metadata.package_name)
        if not installed:
            raise RuntimeError(
                f"Package was not reported by pm list packages after install: {apk_metadata.package_name}"
            )

        print("Install succeeded.")
        print(f"apk: {runtime.apk_path}")
        print(f"package: {apk_metadata.package_name}")
        print(f"app_label: {apk_metadata.application_label}")
        print(f"launch_activity: {apk_metadata.launchable_activity}")
        print(f"log_file: {log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Install APK failed")
        print("Install failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
