from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:  # pragma: no cover - optional at import time
    Image = None
    ImageChops = None
    ImageStat = None

from .config import get_project_paths

GAME_MAIN_ENTRY_PAGE = "game_main_entry"
HUNT_BEAST_FOREST_PAGE = "hunt_beast_forest"
DAILY_REQUIRED_PAGE = "daily_required"
EQUIPMENT_OVERLAY_PAGE = "equipment_overlay"
SPEED_SETTINGS_DIALOG_PAGE = "speed_settings_dialog"
LAUNCH_HOME_PAGE = "launch_home"
LAUNCH_NOTICE_DIALOG_PAGE = "launch_notice_dialog"
SERVER_SELECTION_PAGE = "server_selection"

GAME_MAIN_ENTRY_ANCHOR_BOXES: dict[str, tuple[float, float, float, float]] = {
    "top_bar": (0.0, 0.0, 1.0, 0.12),
    "bottom_nav": (0.0, 0.88, 1.0, 1.0),
    "left_rail": (0.0, 0.14, 0.18, 0.62),
    "right_rail": (0.66, 0.18, 1.0, 0.64),
}

GAME_MAIN_ENTRY_BASELINE_HASHES = {
    "top_bar": "1110000011100111111101110001111100000111100001111000001100000001",
    "bottom_nav": "1000000010000000001000001100001111111011111110111111101111000011",
    "left_rail": "0001101100000111111100000110000000100110011000000010111111111111",
    "right_rail": "1100000011000010100100101101001011111010111111101111111111111100",
}

GAME_MAIN_ENTRY_DISTANCE_LIMITS = {
    "top_bar": 18,
    "bottom_nav": 10,
    "left_rail": 26,
    # Right rail icons may slightly change across versions/skins (red dots, event icons).
    "right_rail": 20,
}

GAME_MAIN_ENTRY_REQUIRED_UI_IDS = {
    "com.qcfx.dldljshjb:id/main_linearlayout",
    "gameFrame",
    "gameWrapper",
    "layaCanvas",
    "layaContainer",
}

GAME_MAIN_ENTRY_UI_TEXTS = {
    "游戏页",
    "斗罗大陆H5",
}

OVERLAY_ANCHOR_BOXES: dict[str, tuple[float, float, float, float]] = {
    "dialog_center": (0.16, 0.18, 0.86, 0.78),
    "mid_focus": (0.24, 0.28, 0.76, 0.72),
}

LAUNCH_NOTICE_ANCHOR_BOXES: dict[str, tuple[float, float, float, float]] = {
    "banner": (0.0, 0.0, 1.0, 0.30),
    "dialog": (0.03, 0.30, 0.97, 0.84),
    "dialog_body": (0.04, 0.40, 0.94, 0.78),
}

LAUNCH_NOTICE_BASELINE_HASHES = {
    "banner": "0000000000000000100000101111100001111111111111101111111111111111",
    "dialog": "0000000000000000111111111111111111111111111111111111111111111111",
    "dialog_body": "0000111111111111111111111111111111111111111111111111111111111111",
}

LAUNCH_NOTICE_DISTANCE_LIMITS = {
    "banner": 8,
    "dialog": 4,
    "dialog_body": 4,
}

LAUNCH_HOME_ANCHOR_BOXES: dict[str, tuple[float, float, float, float]] = {
    "banner": (0.0, 0.0, 1.0, 0.34),
    "enter_button": (0.25, 0.58, 0.75, 0.72),
    "lower_text": (0.02, 0.73, 0.98, 0.96),
}

LAUNCH_HOME_BASELINE_HASHES = {
    "banner": "0000000000000000110000000110100000111110111011101111111111111111",
    "enter_button": "0001111000011111000000000000000000000000000011100111111001111110",
    "lower_text": "1011111000101110001111100111011000110010001100000000000000000100",
}

LAUNCH_HOME_DISTANCE_LIMITS = {
    "banner": 10,
    "enter_button": 8,
    "lower_text": 10,
}

SERVER_SELECTION_ANCHOR_BOXES: dict[str, tuple[float, float, float, float]] = {
    "dialog": (0.02, 0.16, 0.98, 0.80),
    "server_row": (0.35, 0.20, 0.96, 0.36),
    "left_tabs": (0.02, 0.20, 0.31, 0.46),
}

SERVER_SELECTION_BASELINE_HASHES = {
    "dialog": "0000000001111111111111111111111111111111111111111111111111111111",
    "server_row": "0000000010011111011111110111111111111111111111110000000011111111",
    "left_tabs": "0000000010011111000000000000000011111111111111111111111111111111",
}

SERVER_SELECTION_DISTANCE_LIMITS = {
    "dialog": 4,
    "server_row": 8,
    "left_tabs": 4,
}

HUNT_BEAST_FOREST_ANCHOR_BOXES: dict[str, tuple[float, float, float, float]] = {
    "panel": (0.08, 0.09, 0.92, 0.93),
    "list": (0.14, 0.18, 0.87, 0.74),
}

HUNT_BEAST_FOREST_BASELINE_HASHES = {
    "panel": "0000000011111111111111111111111100011111000000000000000000000000",
    "list": "0111111111111111111111110111111100111111000000010000000000000000",
}

HUNT_BEAST_FOREST_DISTANCE_LIMITS = {
    "panel": 8,
    "list": 10,
}

DAILY_REQUIRED_ANCHOR_BOXES: dict[str, tuple[float, float, float, float]] = {
    "title_bar": (0.10, 0.10, 0.92, 0.20),
    "progress_strip": (0.08, 0.16, 0.92, 0.33),
    "bottom_tabs": (0.12, 0.84, 0.91, 0.99),
}

DAILY_REQUIRED_DISTANCE_LIMITS = {
    # The in-game capture is slightly blurrier/dimmer than the reference screenshot
    # from the user, especially on the progress strip and bottom tabs.
    "title_bar": 16,
    "progress_strip": 22,
    "bottom_tabs": 18,
}

EQUIPMENT_OVERLAY_BASELINE_HASHES = {
    "dialog_center": "1111111101000000000000000100000001000010011111101111111111111111",
    "mid_focus": "0001001000000000010000011100001111000011111111111111111111111111",
}

EQUIPMENT_OVERLAY_DISTANCE_LIMITS = {
    "dialog_center": 8,
    "mid_focus": 8,
}

SPEED_SETTINGS_DIALOG_BASELINE_HASHES = {
    "dialog_center": "0000000000000000111111111111111111111111111111110000000000000000",
    "mid_focus": "0000000011100111111111111111111100000000111111111111111100000000",
}

SPEED_SETTINGS_DIALOG_DISTANCE_LIMITS = {
    "dialog_center": 8,
    "mid_focus": 8,
}

HUNT_BEAST_SEARCH_BOX = (0.0, 0.23, 0.23, 0.44)
HUNT_BEAST_ENTRY_BOX = (0.0, 0.295, 0.156, 0.3496)
HUNT_BEAST_TEMPLATE_SCALES = (2.4, 2.6, 2.8, 3.0, 3.2)
HUNT_BEAST_MATCH_THRESHOLD = 30.0
HUNT_BEAST_HASH_REGIONS: dict[str, tuple[float, float, float, float]] = {
    "left_top": (0.0, 0.0, 0.58, 0.48),
    "icon_left": (0.0, 0.0, 0.7, 0.6),
}
HUNT_BEAST_HASH_DISTANCE_LIMITS = {
    "left_top": 12,
    "icon_left": 12,
}
CONTENT_CHANGE_BOX = (0.18, 0.18, 0.96, 0.92)

TIMESTAMP_PATTERN = re.compile(r"(\d{8}_\d{6})")
RESOURCE_ID_PATTERN = re.compile(r'resource-id="([^"]+)"')
TEXT_PATTERN = re.compile(r'text="([^"]*)"')


@dataclass(frozen=True)
class PageDetectionResult:
    page_name: str
    confidence: float
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ScreenshotMatch:
    matched: bool
    matched_anchor_count: int
    total_distance: int
    anchor_distances: dict[str, int]
    reason: str = ""


@dataclass(frozen=True)
class UiDumpMatch:
    matched: bool
    id_hits: list[str] = field(default_factory=list)
    text_hits: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass(frozen=True)
class TemplateMatchResult:
    matched: bool
    score: float
    center: tuple[int, int] | None = None
    bbox: tuple[int, int, int, int] | None = None
    scale: float | None = None
    template_path: str = ""
    reason: str = ""


class PageDetector:
    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger("android_game_bot.page_detector")

    def detect(
        self,
        screenshot_path: Path,
        ui_dump_path: Path | None = None,
    ) -> PageDetectionResult:
        screenshot_path = Path(screenshot_path)
        resolved_ui_dump_path = ui_dump_path or self._resolve_related_ui_dump_path(
            screenshot_path
        )

        hunt_beast_forest_match = self._match_reference_screenshot(
            screenshot_path,
            anchor_boxes=HUNT_BEAST_FOREST_ANCHOR_BOXES,
            baseline_hashes=HUNT_BEAST_FOREST_BASELINE_HASHES,
            distance_limits=HUNT_BEAST_FOREST_DISTANCE_LIMITS,
        )
        daily_required_match = self._match_reference_template_screenshot(
            screenshot_path,
            reference_screenshot_path=(
                get_project_paths().artifacts_dir / "task" / "1.png"
            ),
            anchor_boxes=DAILY_REQUIRED_ANCHOR_BOXES,
            distance_limits=DAILY_REQUIRED_DISTANCE_LIMITS,
            max_total_distance=56,
            min_anchor_hits=3,
        )
        launch_notice_match = self._match_reference_screenshot(
            screenshot_path,
            anchor_boxes=LAUNCH_NOTICE_ANCHOR_BOXES,
            baseline_hashes=LAUNCH_NOTICE_BASELINE_HASHES,
            distance_limits=LAUNCH_NOTICE_DISTANCE_LIMITS,
            max_total_distance=16,
            min_anchor_hits=3,
        )
        launch_home_match = self._match_reference_screenshot(
            screenshot_path,
            anchor_boxes=LAUNCH_HOME_ANCHOR_BOXES,
            baseline_hashes=LAUNCH_HOME_BASELINE_HASHES,
            distance_limits=LAUNCH_HOME_DISTANCE_LIMITS,
            max_total_distance=24,
            min_anchor_hits=3,
        )
        server_selection_match = self._match_reference_screenshot(
            screenshot_path,
            anchor_boxes=SERVER_SELECTION_ANCHOR_BOXES,
            baseline_hashes=SERVER_SELECTION_BASELINE_HASHES,
            distance_limits=SERVER_SELECTION_DISTANCE_LIMITS,
            max_total_distance=16,
            min_anchor_hits=3,
        )
        speed_dialog_match = self._match_reference_screenshot(
            screenshot_path,
            anchor_boxes=OVERLAY_ANCHOR_BOXES,
            baseline_hashes=SPEED_SETTINGS_DIALOG_BASELINE_HASHES,
            distance_limits=SPEED_SETTINGS_DIALOG_DISTANCE_LIMITS,
        )
        equipment_overlay_match = self._match_reference_screenshot(
            screenshot_path,
            anchor_boxes=OVERLAY_ANCHOR_BOXES,
            baseline_hashes=EQUIPMENT_OVERLAY_BASELINE_HASHES,
            distance_limits=EQUIPMENT_OVERLAY_DISTANCE_LIMITS,
        )
        screenshot_match = self._match_game_main_entry_screenshot(screenshot_path)
        ui_dump_match = self._match_game_main_entry_ui_dump(resolved_ui_dump_path)

        metadata = {
            "screenshot_path": str(screenshot_path),
            "ui_dump_path": str(resolved_ui_dump_path) if resolved_ui_dump_path else "",
            "matched_anchor_count": str(screenshot_match.matched_anchor_count),
            "total_anchor_distance": str(screenshot_match.total_distance),
            "anchor_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in screenshot_match.anchor_distances.items()
            ),
            "hunt_beast_forest_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in hunt_beast_forest_match.anchor_distances.items()
            ),
            "daily_required_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in daily_required_match.anchor_distances.items()
            ),
            "launch_notice_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in launch_notice_match.anchor_distances.items()
            ),
            "launch_home_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in launch_home_match.anchor_distances.items()
            ),
            "server_selection_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in server_selection_match.anchor_distances.items()
            ),
            "equipment_overlay_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in equipment_overlay_match.anchor_distances.items()
            ),
            "speed_settings_dialog_distances": ",".join(
                f"{name}:{distance}"
                for name, distance in speed_dialog_match.anchor_distances.items()
            ),
            "ui_id_hits": ",".join(ui_dump_match.id_hits),
            "ui_text_hits": ",".join(ui_dump_match.text_hits),
        }

        if screenshot_match.reason:
            metadata["screenshot_reason"] = screenshot_match.reason
        if ui_dump_match.reason:
            metadata["ui_reason"] = ui_dump_match.reason

        if hunt_beast_forest_match.matched:
            confidence = 0.96
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                HUNT_BEAST_FOREST_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=HUNT_BEAST_FOREST_PAGE,
                confidence=confidence,
                metadata=metadata,
            )

        if daily_required_match.matched:
            confidence = 0.95
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                DAILY_REQUIRED_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=DAILY_REQUIRED_PAGE,
                confidence=confidence,
                metadata=metadata,
            )

        if launch_notice_match.matched:
            confidence = 0.97
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                LAUNCH_NOTICE_DIALOG_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=LAUNCH_NOTICE_DIALOG_PAGE,
                confidence=confidence,
                metadata=metadata,
            )

        if server_selection_match.matched:
            confidence = 0.97
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                SERVER_SELECTION_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=SERVER_SELECTION_PAGE,
                confidence=confidence,
                metadata=metadata,
            )

        if launch_home_match.matched:
            confidence = 0.96
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                LAUNCH_HOME_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=LAUNCH_HOME_PAGE,
                confidence=confidence,
                metadata=metadata,
            )

        if speed_dialog_match.matched:
            confidence = 0.95
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                SPEED_SETTINGS_DIALOG_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=SPEED_SETTINGS_DIALOG_PAGE,
                confidence=confidence,
                metadata=metadata,
            )

        if equipment_overlay_match.matched:
            confidence = 0.95
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                EQUIPMENT_OVERLAY_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=EQUIPMENT_OVERLAY_PAGE,
                confidence=confidence,
                metadata=metadata,
            )

        if screenshot_match.matched:
            confidence = 0.72 + min(0.18, 0.03 * len(ui_dump_match.id_hits))
            if ui_dump_match.matched:
                confidence = min(0.96, confidence + 0.08)
            self.logger.info(
                "Detected %s with confidence %.2f for screenshot=%s",
                GAME_MAIN_ENTRY_PAGE,
                confidence,
                screenshot_path,
            )
            return PageDetectionResult(
                page_name=GAME_MAIN_ENTRY_PAGE,
                confidence=round(confidence, 2),
                metadata=metadata,
            )

        self.logger.info(
            "Detected unknown page for screenshot=%s anchor_distances=%s",
            screenshot_path,
            screenshot_match.anchor_distances,
        )
        return PageDetectionResult(
            page_name="unknown",
            confidence=0.0,
            metadata=metadata,
        )

    def is_expected_page(self, screenshot_path: Path, expected_page: str) -> bool:
        result = self.detect(screenshot_path)
        return result.page_name == expected_page

    def locate_hunt_beast_entry(
        self,
        screenshot_path: Path,
        template_path: Path | str | None = None,
    ) -> TemplateMatchResult:
        if Image is None or ImageChops is None or ImageStat is None:
            return TemplateMatchResult(
                matched=False,
                score=999.0,
                reason="Pillow is unavailable.",
            )

        screenshot_path = Path(screenshot_path)
        if not screenshot_path.exists():
            return TemplateMatchResult(
                matched=False,
                score=999.0,
                reason=f"Screenshot not found: {screenshot_path}",
            )

        resolved_template_path = self._resolve_hunt_beast_template_path(template_path)
        if not resolved_template_path.exists():
            return TemplateMatchResult(
                matched=False,
                score=999.0,
                template_path=str(resolved_template_path),
                reason=f"Template not found: {resolved_template_path}",
            )

        with (
            Image.open(screenshot_path) as screenshot_image,
            Image.open(resolved_template_path) as template_image,
        ):
            screenshot = screenshot_image.convert("RGB")
            template = template_image.convert("RGB")
            slot_match = self._match_hunt_beast_entry_box(
                screenshot,
                template,
                str(resolved_template_path),
            )
            if slot_match.matched:
                return slot_match

            search_image, search_origin = self._crop_relative_with_offset(
                screenshot,
                HUNT_BEAST_SEARCH_BOX,
            )

            best_match: TemplateMatchResult | None = None

            for scale in HUNT_BEAST_TEMPLATE_SCALES:
                scaled_size = (
                    max(8, int(template.width * scale)),
                    max(8, int(template.height * scale)),
                )
                if (
                    scaled_size[0] >= search_image.width
                    or scaled_size[1] >= search_image.height
                ):
                    continue

                scaled_template = self._resize_image(template, scaled_size)
                candidate = self._find_best_template_match(
                    search_image,
                    scaled_template,
                    search_origin,
                    scale,
                    str(resolved_template_path),
                )

                if best_match is None or candidate.score < best_match.score:
                    best_match = candidate

            if best_match is None:
                return TemplateMatchResult(
                    matched=False,
                    score=999.0,
                    template_path=str(resolved_template_path),
                    reason=(
                        "Template is larger than the configured search region. "
                        f"{slot_match.reason}"
                    ).strip(),
                )

        matched = best_match.score <= HUNT_BEAST_MATCH_THRESHOLD
        reason = slot_match.reason
        if not matched:
            pixel_reason = (
                f"Best score {best_match.score:.2f} exceeded "
                f"threshold {HUNT_BEAST_MATCH_THRESHOLD:.2f}."
            )
            reason = " ".join(part for part in (slot_match.reason, pixel_reason) if part)
        return TemplateMatchResult(
            matched=matched,
            score=best_match.score,
            center=best_match.center,
            bbox=best_match.bbox,
            scale=best_match.scale,
            template_path=best_match.template_path,
            reason=reason,
        )

    def measure_content_change(
        self,
        before_screenshot_path: Path,
        after_screenshot_path: Path,
        crop_box: tuple[float, float, float, float] = CONTENT_CHANGE_BOX,
    ) -> float:
        if Image is None or ImageChops is None or ImageStat is None:
            return 0.0

        before_screenshot_path = Path(before_screenshot_path)
        after_screenshot_path = Path(after_screenshot_path)
        if not before_screenshot_path.exists() or not after_screenshot_path.exists():
            return 0.0

        with (
            Image.open(before_screenshot_path) as before_image,
            Image.open(after_screenshot_path) as after_image,
        ):
            before_crop = self._crop_relative(before_image.convert("RGB"), crop_box)
            after_crop = self._crop_relative(after_image.convert("RGB"), crop_box)
            diff = ImageChops.difference(before_crop, after_crop)
        score = sum(ImageStat.Stat(diff).mean) / 3
        return round(score, 2)

    def _match_hunt_beast_entry_box(
        self,
        screenshot: "Image.Image",
        template: "Image.Image",
        template_path: str,
    ) -> TemplateMatchResult:
        slot_image, slot_origin = self._crop_relative_with_offset(
            screenshot,
            HUNT_BEAST_ENTRY_BOX,
        )
        slot_width, slot_height = slot_image.size
        if slot_width <= 0 or slot_height <= 0:
            return TemplateMatchResult(
                matched=False,
                score=999.0,
                template_path=template_path,
                reason="Configured hunt beast entry box is invalid.",
            )

        resized_template = self._resize_image(template, slot_image.size)
        distances: dict[str, int] = {}
        for region_name, region_box in HUNT_BEAST_HASH_REGIONS.items():
            screenshot_region = self._crop_relative(slot_image, region_box)
            template_region = self._crop_relative(resized_template, region_box)
            distances[region_name] = self._hamming_distance(
                self._average_hash(screenshot_region),
                self._average_hash(template_region),
            )

        matched = all(
            distances[region_name] <= distance_limit
            for region_name, distance_limit in HUNT_BEAST_HASH_DISTANCE_LIMITS.items()
        )
        score = round(
            sum(distances.values()) / max(1, len(distances)),
            2,
        )
        reason = "slot_hash_distances=" + ",".join(
            f"{name}:{distance}" for name, distance in distances.items()
        )
        bbox = (
            slot_origin[0],
            slot_origin[1],
            slot_origin[0] + slot_width,
            slot_origin[1] + slot_height,
        )
        center = (
            slot_origin[0] + slot_width // 2,
            slot_origin[1] + slot_height // 2,
        )
        return TemplateMatchResult(
            matched=matched,
            score=score,
            center=center,
            bbox=bbox,
            scale=round(slot_width / max(1, template.width), 2),
            template_path=template_path,
            reason=reason,
        )

    def _match_game_main_entry_screenshot(self, screenshot_path: Path) -> ScreenshotMatch:
        return self._match_reference_screenshot(
            screenshot_path,
            anchor_boxes=GAME_MAIN_ENTRY_ANCHOR_BOXES,
            baseline_hashes=GAME_MAIN_ENTRY_BASELINE_HASHES,
            distance_limits=GAME_MAIN_ENTRY_DISTANCE_LIMITS,
            # NOTE: Left/right rails may change with skins/events. We mainly rely on
            # top+bottom anchors plus one rail, so allow a larger total distance.
            max_total_distance=120,
            min_anchor_hits=3,
        )

    def _match_reference_screenshot(
        self,
        screenshot_path: Path,
        *,
        anchor_boxes: dict[str, tuple[float, float, float, float]],
        baseline_hashes: dict[str, str],
        distance_limits: dict[str, int],
        max_total_distance: int | None = None,
        min_anchor_hits: int | None = None,
    ) -> ScreenshotMatch:
        if Image is None:
            return ScreenshotMatch(
                matched=False,
                matched_anchor_count=0,
                total_distance=999,
                anchor_distances={},
                reason="Pillow is unavailable.",
            )

        if not screenshot_path.exists():
            return ScreenshotMatch(
                matched=False,
                matched_anchor_count=0,
                total_distance=999,
                anchor_distances={},
                reason=f"Screenshot not found: {screenshot_path}",
            )

        with Image.open(screenshot_path) as image:
            anchor_distances: dict[str, int] = {}
            matched_anchor_count = 0

            for anchor_name, crop_box in anchor_boxes.items():
                cropped = self._crop_relative(image, crop_box)
                anchor_hash = self._average_hash(cropped)
                distance = self._hamming_distance(
                    anchor_hash,
                    baseline_hashes[anchor_name],
                )
                anchor_distances[anchor_name] = distance
                if distance <= distance_limits[anchor_name]:
                    matched_anchor_count += 1

            total_distance = sum(anchor_distances.values())
            matched = True
            if min_anchor_hits is not None:
                matched = matched and matched_anchor_count >= min_anchor_hits
            if max_total_distance is not None:
                matched = matched and total_distance <= max_total_distance
            # If we require a minimum number of anchor hits, do not force every anchor
            # to be within its distance limit. This allows optional anchors (e.g. a
            # skinned left rail) to drift while still recognizing the page.
            if min_anchor_hits is None:
                for anchor_name, distance_limit in distance_limits.items():
                    if anchor_distances[anchor_name] > distance_limit:
                        matched = False
                        break
            return ScreenshotMatch(
                matched=matched,
                matched_anchor_count=matched_anchor_count,
                total_distance=total_distance,
                anchor_distances=anchor_distances,
            )

    def _match_game_main_entry_ui_dump(
        self,
        ui_dump_path: Path | None,
    ) -> UiDumpMatch:
        if ui_dump_path is None:
            return UiDumpMatch(
                matched=False,
                reason="No related UI dump was found.",
            )

        if not ui_dump_path.exists():
            return UiDumpMatch(
                matched=False,
                reason=f"UI dump not found: {ui_dump_path}",
            )

        xml = ui_dump_path.read_text(encoding="utf-8", errors="replace")
        resource_ids = set(RESOURCE_ID_PATTERN.findall(xml))
        texts = {text for text in TEXT_PATTERN.findall(xml) if text}

        id_hits = sorted(GAME_MAIN_ENTRY_REQUIRED_UI_IDS & resource_ids)
        text_hits = sorted(GAME_MAIN_ENTRY_UI_TEXTS & texts)
        matched = len(id_hits) >= 4 and len(text_hits) >= 1
        return UiDumpMatch(
            matched=matched,
            id_hits=id_hits,
            text_hits=text_hits,
        )

    def _match_reference_template_screenshot(
        self,
        screenshot_path: Path,
        *,
        reference_screenshot_path: Path,
        anchor_boxes: dict[str, tuple[float, float, float, float]],
        distance_limits: dict[str, int],
        max_total_distance: int | None = None,
        min_anchor_hits: int | None = None,
    ) -> ScreenshotMatch:
        if Image is None:
            return ScreenshotMatch(
                matched=False,
                matched_anchor_count=0,
                total_distance=999,
                anchor_distances={},
                reason="Pillow is unavailable.",
            )

        if not screenshot_path.exists():
            return ScreenshotMatch(
                matched=False,
                matched_anchor_count=0,
                total_distance=999,
                anchor_distances={},
                reason=f"Screenshot not found: {screenshot_path}",
            )

        if not reference_screenshot_path.exists():
            return ScreenshotMatch(
                matched=False,
                matched_anchor_count=0,
                total_distance=999,
                anchor_distances={},
                reason=f"Reference screenshot not found: {reference_screenshot_path}",
            )

        with (
            Image.open(screenshot_path) as screenshot_image,
            Image.open(reference_screenshot_path) as reference_image,
        ):
            anchor_distances: dict[str, int] = {}
            matched_anchor_count = 0

            for anchor_name, crop_box in anchor_boxes.items():
                screenshot_crop = self._crop_relative(screenshot_image, crop_box)
                reference_crop = self._crop_relative(reference_image, crop_box)
                distance = self._hamming_distance(
                    self._average_hash(screenshot_crop),
                    self._average_hash(reference_crop),
                )
                anchor_distances[anchor_name] = distance
                if distance <= distance_limits[anchor_name]:
                    matched_anchor_count += 1

            total_distance = sum(anchor_distances.values())
            matched = True
            if min_anchor_hits is not None:
                matched = matched and matched_anchor_count >= min_anchor_hits
            if max_total_distance is not None:
                matched = matched and total_distance <= max_total_distance
            if min_anchor_hits is None:
                for anchor_name, distance_limit in distance_limits.items():
                    if anchor_distances[anchor_name] > distance_limit:
                        matched = False
                        break
            return ScreenshotMatch(
                matched=matched,
                matched_anchor_count=matched_anchor_count,
                total_distance=total_distance,
                anchor_distances=anchor_distances,
            )

    def _resolve_related_ui_dump_path(self, screenshot_path: Path) -> Path | None:
        timestamp_match = TIMESTAMP_PATTERN.search(screenshot_path.stem)
        if not timestamp_match:
            return None

        timestamp_token = timestamp_match.group(1)
        artifacts_dir = screenshot_path.parent.parent
        matches = sorted(artifacts_dir.glob(f"*{timestamp_token}.xml"))
        if not matches:
            return None
        return matches[-1]

    def _resolve_hunt_beast_template_path(
        self,
        template_path: Path | str | None,
    ) -> Path:
        if template_path is not None:
            return Path(template_path)
        return get_project_paths().artifacts_dir / "task" / "tap_hunt_beast_1.png"

    def _crop_relative(
        self,
        image: "Image.Image",
        crop_box: tuple[float, float, float, float],
    ) -> "Image.Image":
        cropped, _ = self._crop_relative_with_offset(image, crop_box)
        return cropped

    def _crop_relative_with_offset(
        self,
        image: "Image.Image",
        crop_box: tuple[float, float, float, float],
    ) -> tuple["Image.Image", tuple[int, int]]:
        width, height = image.size
        x1, y1, x2, y2 = crop_box
        left = int(width * x1)
        top = int(height * y1)
        right = int(width * x2)
        bottom = int(height * y2)
        return (
            image.crop((left, top, right, bottom)),
            (left, top),
        )

    def _average_hash(self, image: "Image.Image", size: int = 8) -> str:
        grayscale = image.convert("L").resize((size, size), self._get_resample_filter())
        pixels = list(grayscale.getdata())
        average = sum(pixels) / len(pixels)
        return "".join("1" if pixel >= average else "0" for pixel in pixels)

    def _find_best_template_match(
        self,
        search_image: "Image.Image",
        template_image: "Image.Image",
        search_origin: tuple[int, int],
        scale: float,
        template_path: str,
    ) -> TemplateMatchResult:
        best_score = 999.0
        best_left = 0
        best_top = 0

        max_top = search_image.height - template_image.height
        max_left = search_image.width - template_image.width

        for top in range(0, max_top + 1, 2):
            for left in range(0, max_left + 1, 2):
                candidate = search_image.crop(
                    (
                        left,
                        top,
                        left + template_image.width,
                        top + template_image.height,
                    )
                )
                diff = ImageChops.difference(candidate, template_image)
                score = sum(ImageStat.Stat(diff).mean) / 3
                if score < best_score:
                    best_score = score
                    best_left = left
                    best_top = top

        absolute_left = search_origin[0] + best_left
        absolute_top = search_origin[1] + best_top
        bbox = (
            absolute_left,
            absolute_top,
            absolute_left + template_image.width,
            absolute_top + template_image.height,
        )
        center = (
            absolute_left + template_image.width // 2,
            absolute_top + template_image.height // 2,
        )
        return TemplateMatchResult(
            matched=False,
            score=round(best_score, 2),
            center=center,
            bbox=bbox,
            scale=scale,
            template_path=template_path,
        )

    def _resize_image(
        self,
        image: "Image.Image",
        size: tuple[int, int],
    ) -> "Image.Image":
        return image.resize(size, self._get_resample_filter())

    def _get_resample_filter(self):
        if hasattr(Image, "Resampling"):
            return Image.Resampling.LANCZOS
        return Image.LANCZOS

    def _hamming_distance(self, left: str, right: str) -> int:
        return sum(left_bit != right_bit for left_bit, right_bit in zip(left, right))
