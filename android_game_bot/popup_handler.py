from __future__ import annotations

import logging
import time

from .device import AndroidDeviceClient

COMMON_POPUP_TEXTS = (
    "允许",
    "仅在使用中允许",
    "始终允许",
    "确定",
    "继续",
    "Continue",
    "知道了",
)

ACCOUNT_HOME_WEBVIEW_TITLE = "账户首页"

EXIT_CONFIRM_PACKAGE = "com.qcfx.dldljshjb"
EXIT_CONFIRM_TITLE_ID = f"{EXIT_CONFIRM_PACKAGE}:id/brTitle"
EXIT_CONFIRM_MESSAGE_ID = f"{EXIT_CONFIRM_PACKAGE}:id/brMessage"
EXIT_CONFIRM_POSITIVE_ID = f"{EXIT_CONFIRM_PACKAGE}:id/brPositive"
EXIT_CONFIRM_NEGATIVE_ID = f"{EXIT_CONFIRM_PACKAGE}:id/brNegative"

EXIT_CONFIRM_TITLE_TEXTS = ("Exit", "退出")
EXIT_CONFIRM_MESSAGE_CONTAINS = ("exit the current game", "退出当前游戏")
EXIT_CONFIRM_POSITIVE_TEXTS = ("Continue", "继续")
EXIT_CONFIRM_NEGATIVE_TEXTS = ("Exit", "退出")


class PopupHandler:
    def __init__(
        self,
        device: AndroidDeviceClient,
        logger: logging.Logger | None = None,
    ) -> None:
        self.device = device
        self.logger = logger or logging.getLogger("android_game_bot.popup_handler")

    def dismiss_account_home_webview_overlay(self) -> bool:
        """Dismiss the account-center WebView overlay (账户首页) by pressing back."""

        if self.device.u2_device is None:
            return False

        u2 = self.device.u2_device
        try:
            webview = u2(className="android.webkit.WebView", text=ACCOUNT_HOME_WEBVIEW_TITLE)
            if webview.exists(timeout=0.2):
                self.logger.info("Account-home WebView overlay detected. Pressing back to dismiss.")
                self.device.press_back()
                time.sleep(0.6)
                return True
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("Failed to inspect/dismiss account WebView overlay: %s", exc)
        return False

    def dismiss_exit_confirmation_dialog(self) -> bool:
        """Dismiss the in-game exit confirmation by clicking 'Continue'.

        Important: Never click the 'Exit' button.
        """

        if self.device.u2_device is None:
            return False

        u2 = self.device.u2_device

        # Guard with multiple signals (title/message + both buttons) to avoid mis-clicking
        # on other dialogs that might reuse generic positive/negative ids.
        has_title = any(
            u2(resourceId=EXIT_CONFIRM_TITLE_ID, text=title).exists(timeout=0.1)
            for title in EXIT_CONFIRM_TITLE_TEXTS
        )
        has_message = any(
            u2(resourceId=EXIT_CONFIRM_MESSAGE_ID, textContains=snippet).exists(timeout=0.1)
            for snippet in EXIT_CONFIRM_MESSAGE_CONTAINS
        )
        has_negative = any(
            u2(resourceId=EXIT_CONFIRM_NEGATIVE_ID, text=text).exists(timeout=0.1)
            for text in EXIT_CONFIRM_NEGATIVE_TEXTS
        )
        positive_widget = None
        for text in EXIT_CONFIRM_POSITIVE_TEXTS:
            widget = u2(resourceId=EXIT_CONFIRM_POSITIVE_ID, text=text)
            if widget.exists(timeout=0.1):
                positive_widget = widget
                break

        if positive_widget is None:
            return False

        if not (has_title or has_message) or not has_negative:
            # We found a positive button but the surrounding dialog does not look like the
            # exit confirmation. Do nothing.
            return False

        try:
            positive_widget.click()
            self.logger.info("Dismissed exit confirmation dialog via 'Continue'.")
            time.sleep(0.5)
            return True
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("Failed to dismiss exit confirmation dialog: %s", exc)
            return False

    def dismiss_system_popups(self, max_rounds: int = 3) -> list[str]:
        if self.device.u2_device is None:
            self.logger.info("uiautomator2 is unavailable, skip popup handling.")
            return []

        clicked_texts: list[str] = []
        for _ in range(max_rounds):
            clicked_in_round = False
            if self.dismiss_account_home_webview_overlay():
                clicked_texts.append("账户首页(back)")
                clicked_in_round = True
            if self.dismiss_exit_confirmation_dialog():
                clicked_texts.append("Exit/Continue")
                clicked_in_round = True
            for text in COMMON_POPUP_TEXTS:
                widget = self.device.u2_device(text=text)
                if widget.exists(timeout=0.3):
                    widget.click()
                    clicked_texts.append(text)
                    clicked_in_round = True
                    self.logger.info("Dismissed popup button: %s", text)
                    time.sleep(0.5)
            if not clicked_in_round:
                break
        return clicked_texts
