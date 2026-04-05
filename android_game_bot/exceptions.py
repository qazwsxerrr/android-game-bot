class ProjectError(Exception):
    """Base exception for the project."""


class AdbNotFoundError(ProjectError):
    """Raised when adb cannot be resolved."""


class DeviceConnectionError(ProjectError):
    """Raised when the target device is unavailable."""


class Uiautomator2UnavailableError(ProjectError):
    """Raised when uiautomator2 is unavailable or cannot connect."""


class ScreenshotError(ProjectError):
    """Raised when screenshot capture fails."""
