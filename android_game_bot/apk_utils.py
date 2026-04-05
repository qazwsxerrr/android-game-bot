from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .exceptions import ProjectError

PACKAGE_PATTERN = re.compile(r"^package: name='([^']+)'", re.MULTILINE)
ACTIVITY_PATTERN = re.compile(r"^launchable-activity: name='([^']+)'", re.MULTILINE)
LABEL_PATTERN = re.compile(r"^application-label:'([^']*)'", re.MULTILINE)


@dataclass(frozen=True)
class ApkMetadata:
    source_path: Path
    package_name: str
    launchable_activity: str | None
    application_label: str | None


class ApkMetadataError(ProjectError):
    """Raised when APK metadata cannot be parsed."""


def parse_apk_metadata(
    apk_path: Path | str,
    aapt_path: str | None = None,
    logger: logging.Logger | None = None,
) -> ApkMetadata:
    runtime_logger = logger or logging.getLogger("android_game_bot.apk_utils")
    normalized_apk_path = _normalize_path_input(apk_path)
    if not normalized_apk_path.exists():
        raise ApkMetadataError(f"APK file not found: {normalized_apk_path}")

    resolved_aapt = _resolve_aapt_path(aapt_path)
    badging_output = _run_aapt_badging(resolved_aapt, normalized_apk_path, runtime_logger)

    package_match = PACKAGE_PATTERN.search(badging_output)
    if not package_match:
        raise ApkMetadataError(
            f"Failed to parse package name from aapt output for: {normalized_apk_path}"
        )

    activity_match = ACTIVITY_PATTERN.search(badging_output)
    label_match = LABEL_PATTERN.search(badging_output)

    return ApkMetadata(
        source_path=normalized_apk_path,
        package_name=package_match.group(1),
        launchable_activity=activity_match.group(1) if activity_match else None,
        application_label=label_match.group(1) if label_match else None,
    )


def _run_aapt_badging(aapt_path: Path, apk_path: Path, logger: logging.Logger) -> str:
    temp_apk_path: Path | None = None

    try:
        target_path = apk_path
        if _needs_ascii_copy_for_aapt(apk_path):
            temp_dir = Path(tempfile.mkdtemp(prefix="agb_apk_"))
            temp_apk_path = temp_dir / "target.apk"
            shutil.copy2(apk_path, temp_apk_path)
            logger.info(
                "Copied APK to ASCII-safe temp path for aapt: %s -> %s",
                apk_path,
                temp_apk_path,
            )
            target_path = temp_apk_path

        command = [str(aapt_path), "dump", "badging", str(target_path)]
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if completed.returncode != 0:
            stderr = completed.stderr.strip()
            stdout = completed.stdout.strip()
            raise ApkMetadataError(
                f"aapt dump badging failed for {apk_path}\nstdout: {stdout}\nstderr: {stderr}"
            )
        return completed.stdout
    finally:
        if temp_apk_path is not None:
            try:
                temp_apk_path.unlink(missing_ok=True)
                temp_apk_path.parent.rmdir()
            except OSError:
                logger.warning("Failed to clean temp APK path: %s", temp_apk_path)


def _resolve_aapt_path(custom_path: str | None) -> Path:
    if custom_path:
        candidate = _normalize_path_input(custom_path)
        if candidate.exists():
            return candidate
        raise ApkMetadataError(f"AAPT_PATH does not exist: {candidate}")

    candidates: list[Path] = []
    sdk_root = os.getenv("ANDROID_SDK_ROOT") or os.getenv("ANDROID_HOME")
    if sdk_root:
        sdk_path = _normalize_path_input(sdk_root)
        candidates.extend(_glob_build_tools_aapt(sdk_path))

    if os.name == "nt":
        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            candidates.extend(
                _glob_build_tools_aapt(Path(local_app_data) / "Android" / "Sdk")
            )
        candidates.extend(_glob_build_tools_aapt(Path.home() / "AppData" / "Local" / "Android" / "Sdk"))
    else:
        candidates.extend(
            _glob_build_tools_aapt(Path("/mnt/c/Users/admin/AppData/Local/Android/Sdk"))
        )
        candidates.extend(
            Path("/mnt/c/Users").glob("*/AppData/Local/Android/Sdk/build-tools/*/aapt.exe")
        )

    unique_candidates = []
    seen = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        unique_candidates.append(candidate)

    for candidate in sorted(unique_candidates, reverse=True):
        if candidate.exists():
            return candidate

    raise ApkMetadataError(
        "aapt was not found. Set AAPT_PATH or install Android SDK build-tools."
    )


def _glob_build_tools_aapt(sdk_root: Path) -> list[Path]:
    if os.name == "nt":
        return list((sdk_root / "build-tools").glob("*/aapt.exe"))
    return list((sdk_root / "build-tools").glob("*/aapt.exe"))


def _normalize_path_input(raw_path: Path | str) -> Path:
    if isinstance(raw_path, Path):
        return raw_path

    if os.name == "nt" and raw_path.startswith("/mnt/"):
        parts = Path(raw_path).parts
        if len(parts) >= 3:
            drive = parts[2].upper()
            suffix = Path(*parts[3:])
            return Path(f"{drive}:") / suffix

    if os.name != "nt" and len(raw_path) >= 3 and raw_path[1] == ":":
        drive = raw_path[0].lower()
        suffix = raw_path[2:].replace("\\", "/").lstrip("/")
        return Path(f"/mnt/{drive}/{suffix}")

    return Path(raw_path)


def _needs_ascii_copy_for_aapt(apk_path: Path) -> bool:
    try:
        str(apk_path).encode("ascii")
        return False
    except UnicodeEncodeError:
        return True
