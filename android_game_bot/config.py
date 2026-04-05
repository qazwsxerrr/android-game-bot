from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_REALM_WATCH_REGION_KEYS = (
    "sea_god_realm",
    "luosha_realm",
    "angel_realm",
)

REALM_WATCH_REGION_ALIASES = {
    "sea_god_realm": {
        "sea_god_realm",
        "sea_god",
        "haishen",
        "海神",
        "海神之境",
    },
    "luosha_realm": {
        "luosha_realm",
        "luosha",
        "罗刹",
        "罗刹之境",
    },
    "angel_realm": {
        "angel_realm",
        "angel",
        "tianshi",
        "天使",
        "天使之境",
    },
}


@dataclass(frozen=True)
class ProjectPaths:
    root_dir: Path
    artifacts_dir: Path
    logs_dir: Path
    screenshots_dir: Path
    failures_dir: Path

    def ensure(self) -> None:
        for path in (
            self.artifacts_dir,
            self.logs_dir,
            self.screenshots_dir,
            self.failures_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class RuntimeConfig:
    device_serial: str
    adb_path: str | None
    apk_path: Path | None
    app_package: str | None
    app_activity: str | None
    aapt_path: str | None
    realm_watch_poll_seconds: float
    realm_watch_top_grace_seconds: float
    realm_watch_top_grace_poll_seconds: float
    realm_watch_recheck_top_priority_before_lower_fight: bool
    realm_watch_recheck_top_min_interval_seconds: float
    realm_watch_recheck_top_skip_if_remaining_seconds_gt: float
    realm_watch_region_keys: tuple[str, ...]
    realm_watch_prewake_seconds: float
    realm_watch_cooldown_seconds: float
    realm_watch_timeout_seconds: float | None


def get_project_paths() -> ProjectPaths:
    root_dir = Path(__file__).resolve().parent.parent
    artifacts_dir = root_dir / "artifacts"
    return ProjectPaths(
        root_dir=root_dir,
        artifacts_dir=artifacts_dir,
        logs_dir=artifacts_dir / "logs",
        screenshots_dir=artifacts_dir / "screenshots",
        failures_dir=artifacts_dir / "failures",
    )


def _parse_realm_watch_region_keys(raw_value: str | None) -> tuple[str, ...]:
    if raw_value is None or not raw_value.strip():
        return DEFAULT_REALM_WATCH_REGION_KEYS

    tokens = [
        token.strip().lower()
        for token in re.split(r"[\s,，、;/|]+", raw_value)
        if token.strip()
    ]
    if not tokens:
        return DEFAULT_REALM_WATCH_REGION_KEYS

    selected: list[str] = []
    unknown_tokens: list[str] = []
    for token in tokens:
        matched_key = None
        for region_key in DEFAULT_REALM_WATCH_REGION_KEYS:
            aliases = REALM_WATCH_REGION_ALIASES[region_key]
            if token == region_key or token in aliases:
                matched_key = region_key
                break
        if matched_key is None:
            unknown_tokens.append(token)
            continue
        if matched_key not in selected:
            selected.append(matched_key)

    if unknown_tokens:
        supported = ", ".join(DEFAULT_REALM_WATCH_REGION_KEYS)
        raise ValueError(
            "Unsupported REALM_WATCH_REGIONS token(s): "
            f"{', '.join(unknown_tokens)}. Supported aliases map to: {supported}"
        )

    prioritized = tuple(
        region_key for region_key in DEFAULT_REALM_WATCH_REGION_KEYS if region_key in selected
    )
    if not prioritized:
        raise ValueError("REALM_WATCH_REGIONS did not contain any supported realm.")
    return prioritized


def load_runtime_config() -> RuntimeConfig:
    root_dir = Path(__file__).resolve().parent.parent
    default_apk_path = root_dir / "斗罗大陆.apk"
    return RuntimeConfig(
        device_serial=os.getenv("ANDROID_SERIAL", "emulator-5554"),
        adb_path=os.getenv("ADB_PATH") or None,
        apk_path=Path(os.getenv("APK_PATH")) if os.getenv("APK_PATH") else (
            default_apk_path if default_apk_path.exists() else None
        ),
        app_package=os.getenv("APP_PACKAGE") or None,
        app_activity=os.getenv("APP_ACTIVITY") or None,
        aapt_path=os.getenv("AAPT_PATH") or None,
        realm_watch_poll_seconds=float(os.getenv("REALM_WATCH_POLL_SECONDS", "5")),
        realm_watch_top_grace_seconds=float(os.getenv("REALM_WATCH_TOP_GRACE_SECONDS", "10")),
        realm_watch_top_grace_poll_seconds=float(os.getenv("REALM_WATCH_TOP_GRACE_POLL_SECONDS", "2")),
        realm_watch_recheck_top_priority_before_lower_fight=(
            os.getenv("REALM_WATCH_RECHECK_TOP_PRIORITY_BEFORE_LOWER_FIGHT", "1").strip().lower()
            not in {"0", "false", "no", "off"}
        ),
        realm_watch_recheck_top_min_interval_seconds=float(
            os.getenv("REALM_WATCH_RECHECK_TOP_MIN_INTERVAL_SECONDS", "30")
        ),
        realm_watch_recheck_top_skip_if_remaining_seconds_gt=float(
            os.getenv("REALM_WATCH_RECHECK_TOP_SKIP_IF_REMAINING_SECONDS_GT", "60")
        ),
        realm_watch_region_keys=_parse_realm_watch_region_keys(
            os.getenv("REALM_WATCH_REGIONS")
        ),
        realm_watch_prewake_seconds=float(
            os.getenv("REALM_WATCH_PREWAKE_SECONDS", "120")
        ),
        realm_watch_cooldown_seconds=float(os.getenv("REALM_WATCH_COOLDOWN_SECONDS", "3600")),
        realm_watch_timeout_seconds=(
            float(os.getenv("REALM_WATCH_TIMEOUT_SECONDS"))
            if os.getenv("REALM_WATCH_TIMEOUT_SECONDS")
            else None
        ),
    )
