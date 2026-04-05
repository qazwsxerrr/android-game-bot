from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from PIL import Image
except ImportError:  # pragma: no cover - optional at import time
    Image = None

from .exceptions import (
    AdbNotFoundError,
    DeviceConnectionError,
    ScreenshotError,
    Uiautomator2UnavailableError,
)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class DeviceInfo:
    serial: str
    state: str
    brand: str
    model: str
    device_name: str
    manufacturer: str
    android_version: str
    sdk: str
    screen_size: str
    uiautomator2_connected: bool


class AndroidDeviceClient:
    def __init__(
        self,
        serial: str,
        adb_path: str | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.serial = serial
        self.adb_path = adb_path
        self.logger = logger or logging.getLogger("android_game_bot.device")
        self._resolved_adb: str | None = None
        self._u2_device: Any | None = None

    @property
    def u2_device(self) -> Any | None:
        return self._u2_device

    def connect(self, require_uiautomator2: bool = False) -> "AndroidDeviceClient":
        self._resolved_adb = self._resolve_adb_path()
        self.ensure_device_online()

        try:
            self._connect_uiautomator2()
        except Uiautomator2UnavailableError:
            if require_uiautomator2:
                raise
            self.logger.warning(
                "uiautomator2 is not ready. Falling back to adb-only mode for now."
            )

        return self

    def ensure_device_online(self) -> None:
        state_result = self._adb(["get-state"], check=False)
        state = state_result.stdout.strip()
        state_stderr = state_result.stderr.strip()

        if state_result.returncode != 0 or state != "device":
            devices_result = self._adb_global(["devices"], check=False)
            devices_output = devices_result.stdout.strip()
            devices_stderr = devices_result.stderr.strip()

            extra_details: list[str] = []
            if state_stderr:
                extra_details.append(f"stderr(get-state):\n{state_stderr}")
            if devices_output:
                extra_details.append(f"`adb devices` output:\n{devices_output}")
            if devices_stderr:
                extra_details.append(f"stderr(devices):\n{devices_stderr}")

            if "UtilBindVsockAnyPort" in f"{state_stderr}\n{devices_stderr}":
                extra_details.append(
                    "Current environment cannot launch Windows adb correctly from WSL. "
                    "Run `python smoke_test.py` from Windows Python / PowerShell, "
                    "or install a Linux adb inside WSL."
                )

            raise DeviceConnectionError(
                f"Device '{self.serial}' is not online. "
                f"`adb -s {self.serial} get-state` returned '{state or 'unknown'}'.\n"
                + "\n".join(extra_details)
            )

    def get_device_info(self) -> DeviceInfo:
        return DeviceInfo(
            serial=self.serial,
            state=self._adb(["get-state"]).stdout.strip(),
            brand=self._getprop("ro.product.brand"),
            model=self._getprop("ro.product.model"),
            device_name=self._getprop("ro.product.device"),
            manufacturer=self._getprop("ro.product.manufacturer"),
            android_version=self._getprop("ro.build.version.release"),
            sdk=self._getprop("ro.build.version.sdk"),
            screen_size=self._get_screen_size(),
            uiautomator2_connected=self._u2_device is not None,
        )

    def screenshot(self, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)

        backend = os.getenv("SCREENSHOT_BACKEND", "auto").strip().lower()

        def _try_u2() -> Path | None:
            if self._u2_device is None:
                return None
            try:
                self._u2_device.screenshot(str(destination))
                if not _is_readable_image_file(destination):
                    raise ScreenshotError(
                        f"uiautomator2 produced an unreadable screenshot: {destination}"
                    )
                self.logger.info("Saved screenshot via uiautomator2: %s", destination)
                return destination
            except Exception as exc:  # noqa: BLE001
                self.logger.warning("uiautomator2 screenshot failed: %s", exc)
                return None

        def _try_adb() -> Path | None:
            try:
                result = self._adb(["exec-out", "screencap", "-p"], binary=True)
            except Exception as exc:  # noqa: BLE001
                self.logger.warning("adb screencap failed: %s", exc)
                return None

            png_bytes = result.stdout
            if not png_bytes:
                self.logger.warning("adb screencap returned empty output.")
                return None

            if not png_bytes.startswith(PNG_SIGNATURE):
                png_bytes = png_bytes.replace(b"\r\n", b"\n")

            if not png_bytes.startswith(PNG_SIGNATURE):
                self.logger.warning("adb screencap did not return a valid PNG stream.")
                return None

            destination.write_bytes(png_bytes)
            self.logger.info("Saved screenshot via adb: %s", destination)
            return destination

        if backend in {"u2", "uiautomator2"}:
            saved = _try_u2()
            if saved is not None:
                return saved
            saved = _try_adb()
            if saved is not None:
                return saved
            raise ScreenshotError("Both uiautomator2 and adb screenshots failed.")

        if backend == "adb":
            saved = _try_adb()
            if saved is not None:
                return saved
            saved = _try_u2()
            if saved is not None:
                return saved
            raise ScreenshotError("Both adb and uiautomator2 screenshots failed.")

        # backend == "auto": On emulators, adb screencap is usually much faster than
        # uiautomator2 screenshots. Prefer adb on `emulator-*` devices to reduce
        # polling latency and avoid missing short refresh windows.
        prefer_adb = self.serial.startswith("emulator-")
        if prefer_adb:
            saved = _try_adb()
            if saved is not None:
                return saved
            saved = _try_u2()
            if saved is not None:
                return saved
            raise ScreenshotError("Both adb and uiautomator2 screenshots failed.")

        saved = _try_u2()
        if saved is not None:
            return saved
        saved = _try_adb()
        if saved is not None:
            return saved
        raise ScreenshotError("Both uiautomator2 and adb screenshots failed.")

    def tap(self, x: int, y: int) -> None:
        if self._u2_device is not None:
            self._u2_device.click(x, y)
            return

        self._adb(["shell", "input", "tap", str(x), str(y)])

    def swipe(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        *,
        duration_ms: int = 150,
    ) -> None:
        if self._u2_device is not None:
            self._u2_device.swipe(
                start_x,
                start_y,
                end_x,
                end_y,
                duration_ms / 1000,
            )
            return

        self._adb(
            [
                "shell",
                "input",
                "swipe",
                str(start_x),
                str(start_y),
                str(end_x),
                str(end_y),
                str(duration_ms),
            ]
        )

    def press_back(self) -> None:
        if self._u2_device is not None:
            self._u2_device.press("back")
            return

        self._adb(["shell", "input", "keyevent", "4"])

    def save_failure_screenshot(self, destination: Path) -> Path:
        return self.screenshot(destination)

    def install_apk(self, apk_path: Path | str, replace_existing: bool = True) -> None:
        normalized_path = self._normalize_path_input(apk_path)
        if not normalized_path.exists():
            raise FileNotFoundError(f"APK file not found: {normalized_path}")

        args = ["install"]
        if replace_existing:
            args.append("-r")
        args.append(str(normalized_path))

        result = self._adb_global(args, check=False)
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        combined = "\n".join(part for part in (stdout, stderr) if part)

        if result.returncode != 0 or "Success" not in combined:
            raise DeviceConnectionError(
                f"Failed to install APK: {normalized_path}\n{combined or 'unknown adb error'}"
            )

        self.logger.info("Installed APK: %s", normalized_path)

    def is_package_installed(self, package_name: str) -> bool:
        output = self._adb(
            ["shell", "pm", "list", "packages", package_name],
            check=False,
        ).stdout
        return f"package:{package_name}" in output

    def stop_app(self, package_name: str) -> None:
        self._adb(["shell", "am", "force-stop", package_name], check=False)
        self.logger.info("Stopped app: %s", package_name)

    def start_app(
        self,
        package_name: str,
        activity_name: str | None = None,
        *,
        stop_first: bool = False,
    ) -> str:
        if stop_first:
            self.stop_app(package_name)

        if activity_name:
            component = self._build_component_name(package_name, activity_name)
            result = self._adb(
                ["shell", "am", "start", "-W", "-n", component],
                check=False,
            )
            output = "\n".join(
                part.strip() for part in (result.stdout, result.stderr) if part.strip()
            )
            if result.returncode != 0 or "Error" in output:
                raise DeviceConnectionError(
                    f"Failed to start activity {component}\n{output or 'unknown adb error'}"
                )
            self.logger.info("Started app via activity: %s", component)
            return output

        result = self._adb(
            [
                "shell",
                "monkey",
                "-p",
                package_name,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            ],
            check=False,
        )
        output = "\n".join(
            part.strip() for part in (result.stdout, result.stderr) if part.strip()
        )
        if result.returncode != 0 or "No activities found" in output:
            raise DeviceConnectionError(
                f"Failed to start package {package_name}\n{output or 'unknown adb error'}"
            )
        self.logger.info("Started app via monkey launcher: %s", package_name)
        return output

    def is_app_running(self, package_name: str) -> bool:
        output = self._adb(["shell", "pidof", package_name], check=False).stdout.strip()
        return bool(output)

    def get_current_app(self) -> dict[str, Any]:
        if self._u2_device is None:
            raise Uiautomator2UnavailableError(
                "uiautomator2 is unavailable, cannot query current app."
            )
        return self._u2_device.app_current()

    def dump_hierarchy(self, destination: Path | None = None) -> str:
        if self._u2_device is None:
            raise Uiautomator2UnavailableError(
                "uiautomator2 is unavailable, cannot dump UI hierarchy."
            )

        xml = self._u2_device.dump_hierarchy()
        if destination is not None:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(xml, encoding="utf-8")
            self.logger.info("Saved UI hierarchy dump: %s", destination)
        return xml

    def clear_logcat(self) -> None:
        self._adb(["shell", "logcat", "-c"], check=False)
        self.logger.info("Cleared device logcat buffer.")

    def dump_logcat(
        self,
        *,
        max_lines: int | None = None,
        grep_pattern: str | None = None,
    ) -> str:
        output = self._adb(["shell", "logcat", "-d"], check=False).stdout
        lines = output.splitlines()

        if grep_pattern:
            lines = [line for line in lines if grep_pattern.lower() in line.lower()]

        if max_lines is not None and max_lines > 0:
            lines = lines[-max_lines:]

        return "\n".join(lines)

    def _connect_uiautomator2(self) -> None:
        try:
            import uiautomator2 as u2
        except ImportError as exc:
            raise Uiautomator2UnavailableError(
                "uiautomator2 is not installed. Run `python -m pip install -r requirements.txt`."
            ) from exc

        try:
            self._u2_device = u2.connect(self.serial)
            _ = self._u2_device.info
            self.logger.info("Connected to device via uiautomator2: %s", self.serial)
        except Exception as exc:  # noqa: BLE001
            raise Uiautomator2UnavailableError(
                f"Failed to connect via uiautomator2 for device '{self.serial}': {exc}"
            ) from exc

    def _getprop(self, key: str) -> str:
        return self._adb(["shell", "getprop", key]).stdout.strip()

    def _get_screen_size(self) -> str:
        output = self._adb(["shell", "wm", "size"], check=False).stdout.strip()
        if not output:
            return "unknown"
        first_line = output.splitlines()[0]
        if ":" in first_line:
            return first_line.split(":", maxsplit=1)[1].strip()
        return first_line

    def _resolve_adb_path(self) -> str:
        if self.adb_path:
            candidate = self._normalize_path_input(self.adb_path)
            if candidate.exists():
                return str(candidate)
            raise AdbNotFoundError(f"ADB_PATH does not exist: {candidate}")

        adb_name = "adb.exe" if os.name == "nt" else "adb"
        resolved = shutil.which(adb_name) or shutil.which("adb")
        if resolved:
            return resolved

        for candidate in self._build_adb_candidates():
            if candidate.exists():
                return str(candidate)

        raise AdbNotFoundError(
            "adb was not found. Put adb on PATH or set ADB_PATH to your platform-tools/adb.exe."
        )

    def _build_adb_candidates(self) -> list[Path]:
        candidates: list[Path] = []

        sdk_root = os.getenv("ANDROID_SDK_ROOT") or os.getenv("ANDROID_HOME")
        if sdk_root:
            candidates.append(
                self._normalize_path_input(sdk_root) / "platform-tools" / "adb.exe"
            )
            candidates.append(self._normalize_path_input(sdk_root) / "platform-tools" / "adb")

        if os.name == "nt":
            local_app_data = os.getenv("LOCALAPPDATA")
            if local_app_data:
                candidates.append(
                    Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe"
                )
            candidates.extend(
                [
                    Path.home() / "AppData" / "Local" / "Android" / "Sdk" / "platform-tools" / "adb.exe",
                    Path(r"D:\cherry_ai\android_studio\platform-tools\adb.exe"),
                    Path(r"D:\cherry_ai\android_studio\sdk\platform-tools\adb.exe"),
                ]
            )
            return candidates

        candidates.extend(
            [
                Path("/mnt/d/cherry_ai/android_studio/platform-tools/adb.exe"),
                Path("/mnt/d/cherry_ai/android_studio/sdk/platform-tools/adb.exe"),
                Path("/mnt/c/Users/Public/AppData/Local/Android/Sdk/platform-tools/adb.exe"),
            ]
        )
        candidates.extend(
            Path("/mnt/c/Users").glob("*/AppData/Local/Android/Sdk/platform-tools/adb.exe")
        )
        return candidates

    def _normalize_path_input(self, raw_path: Path | str) -> Path:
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

    def _build_component_name(self, package_name: str, activity_name: str) -> str:
        if activity_name.startswith("."):
            return f"{package_name}/{package_name}{activity_name}"
        if "/" in activity_name:
            return activity_name
        if activity_name.startswith(package_name):
            return f"{package_name}/{activity_name}"
        return f"{package_name}/{activity_name}"

    def _adb_global(
        self,
        args: list[str],
        *,
        check: bool = True,
        binary: bool = False,
        timeout: int = 30,
    ) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        adb_executable = self._resolved_adb or self._resolve_adb_path()
        command = [adb_executable, *args]
        return self._run_adb_command(
            command,
            check=check,
            binary=binary,
            timeout=timeout,
        )

    def _adb(
        self,
        args: list[str],
        *,
        check: bool = True,
        binary: bool = False,
        timeout: int = 30,
    ) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        adb_executable = self._resolved_adb or self._resolve_adb_path()
        command = [adb_executable, "-s", self.serial, *args]
        return self._run_adb_command(
            command,
            check=check,
            binary=binary,
            timeout=timeout,
        )

    def _run_adb_command(
        self,
        command: list[str],
        *,
        check: bool,
        binary: bool,
        timeout: int,
    ) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=not binary,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise AdbNotFoundError(
                f"adb executable could not be launched: {command[0]}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise DeviceConnectionError(
                f"adb command timed out after {timeout}s: {' '.join(command)}"
            ) from exc
        except OSError as exc:
            raise DeviceConnectionError(
                "Failed to launch adb. If you are running inside WSL, "
                "use a Linux adb binary or run the script with Windows Python."
            ) from exc

        if check and completed.returncode != 0:
            stderr = (
                completed.stderr.decode("utf-8", errors="replace")
                if binary
                else completed.stderr
            ).strip()
            stdout = (
                completed.stdout.decode("utf-8", errors="replace")
                if binary
                else completed.stdout
            ).strip()
            raise DeviceConnectionError(
                f"adb command failed ({completed.returncode}): {' '.join(command)}\n"
                f"stdout: {stdout}\nstderr: {stderr}"
            )

        return completed


def _is_readable_image_file(
    path: Path,
    *,
    retries: int = 3,
    delay_seconds: float = 0.15,
    min_size_bytes: int = 10_000,
) -> bool:
    """Best-effort validation for screenshot files.

    We have seen rare cases where `uiautomator2` returns before the screenshot file is
    fully flushed, leading to transient PIL decode errors. We retry briefly so callers
    can safely open the file right after `screenshot()`.
    """

    path = Path(path)
    for _ in range(max(1, retries)):
        try:
            if not path.exists():
                time.sleep(delay_seconds)
                continue
            if path.stat().st_size < min_size_bytes:
                time.sleep(delay_seconds)
                continue
            if Image is None:
                # Fallback: we can only do a signature check without Pillow.
                head = path.read_bytes()[:8]
                return head == PNG_SIGNATURE
            with Image.open(path) as image:
                image.load()
            return True
        except Exception:  # noqa: BLE001
            time.sleep(delay_seconds)
            continue
    return False
