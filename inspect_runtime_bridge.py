from __future__ import annotations

import json
from dataclasses import dataclass, field

from android_game_bot.config import get_project_paths, load_runtime_config
from android_game_bot.device import AndroidDeviceClient
from android_game_bot.logging_utils import setup_logging

ROLE_INFO_PREFIXES = (
    "channelReportRoleInfo:",
    "reportRoleInfo:",
)

BRIDGE_KEYWORDS = (
    "webViewJS:",
    "熊猫游:",
    "channelInit",
    "channelLogin",
    "getOtherParams",
    "channelReportRoleInfo",
    "reportRoleInfo",
)


@dataclass(frozen=True)
class RuntimeBridgeSnapshot:
    current_app: dict[str, object]
    recent_bridge_lines: list[str] = field(default_factory=list)
    latest_role_info: dict[str, object] | None = None


def _extract_role_info(lines: list[str]) -> dict[str, object] | None:
    for line in reversed(lines):
        for prefix in ROLE_INFO_PREFIXES:
            marker = f"{prefix}"
            if marker not in line:
                continue
            payload = line.split(marker, maxsplit=1)[1].strip()
            try:
                return json.loads(payload)
            except json.JSONDecodeError:
                continue
    return None


def _filter_bridge_lines(logcat_dump: str) -> list[str]:
    return [
        line
        for line in logcat_dump.splitlines()
        if any(keyword in line for keyword in BRIDGE_KEYWORDS)
    ]


def main() -> int:
    paths = get_project_paths()
    paths.ensure()

    logger, log_path = setup_logging(paths, logger_name="inspect_runtime_bridge")
    runtime = load_runtime_config()

    try:
        device = AndroidDeviceClient(
            serial=runtime.device_serial,
            adb_path=runtime.adb_path,
            logger=logger,
        ).connect(require_uiautomator2=False)

        current_app = device.get_current_app() if device.u2_device is not None else {}
        logcat_dump = device.dump_logcat(max_lines=1200)
        bridge_lines = _filter_bridge_lines(logcat_dump)
        latest_role_info = _extract_role_info(bridge_lines)

        snapshot = RuntimeBridgeSnapshot(
            current_app=current_app,
            recent_bridge_lines=bridge_lines[-20:],
            latest_role_info=latest_role_info,
        )

        print("Runtime bridge inspection succeeded.")
        print(f"current_app: {snapshot.current_app}")
        print(f"recent_bridge_line_count: {len(bridge_lines)}")
        for line in snapshot.recent_bridge_lines:
            print(f"bridge_line: {line}")
        print(f"latest_role_info: {snapshot.latest_role_info}")
        print(f"log_file: {log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Runtime bridge inspection failed")
        print("Runtime bridge inspection failed.")
        print(f"error: {exc}")
        print(f"log_file: {log_path}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
