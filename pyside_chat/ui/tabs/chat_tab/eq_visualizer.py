"""
EQ Visualizer bridge — hosts pyside_chat.ui.visualizers widgets in voice mode.
"""

from __future__ import annotations

import random
from typing import List, Optional

from pyside_chat.core.shared_imports.pyside_imports import *
from pyside_chat.core.logging.logger import CustomLogger

logger = CustomLogger.get_logger(__name__)

EQ_MODES = (
    "None",
    "Circle EQ",
    "Bar EQ",
    "Waveform EQ",
    "Waveform Gradient",
    "Waveform Blue Gradient",
)


class EQVisualizer(QObject):
    """Switches the chat scroll area between messages and visualizer widgets."""

    eq_mode_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.eq_widgets = {}
        self._eq_widgets_ready = False
        self.current_eq_widget = None
        self.eq_visualizer_mode = "None"
        self.stored_chat_display = None
        self._active_scroll_area: Optional[QScrollArea] = None

    def setup_eq_visualizers(self):
        """Lazily create visualizer widgets from pyside_chat.ui.visualizers."""
        if self._eq_widgets_ready:
            return

        from pyside_chat.ui.visualizers.widgets.circle_eq_widget import CircleEQWidget
        from pyside_chat.ui.visualizers.widgets.bar_eq_widget import BarEQWidget
        from pyside_chat.ui.visualizers.waveform_stack import (
            build_waveform_net_stack,
            build_waveform_gradient_stack,
            build_waveform_blue_gradient_stack,
        )

        self.eq_widgets = {
            "Circle EQ": CircleEQWidget(),
            "Bar EQ": BarEQWidget(),
            "Waveform EQ": build_waveform_net_stack(),
            "Waveform Gradient": build_waveform_gradient_stack(),
            "Waveform Blue Gradient": build_waveform_blue_gradient_stack(),
        }
        self._eq_widgets_ready = True
        logger.debug("[EQ] Visualizer widgets created from ui.visualizers")

    def _resolve_scroll_area(self, widget_or_scroll) -> Optional[QScrollArea]:
        if isinstance(widget_or_scroll, QScrollArea):
            return widget_or_scroll
        current = widget_or_scroll
        while current is not None:
            if isinstance(current, QScrollArea):
                return current
            parent = current.parent()
            # Parent of scroll-area contents is often the viewport
            if isinstance(parent, QWidget) and isinstance(parent.parent(), QScrollArea):
                return parent.parent()
            current = parent
        return None

    def switch_to_eq_visualizer(self, chat_display_or_scroll, voice_mode: bool):
        """Replace the chat scroll contents with the selected visualizer."""
        try:
            if not voice_mode or self.eq_visualizer_mode == "None":
                return

            self.setup_eq_visualizers()
            widget = self.eq_widgets.get(self.eq_visualizer_mode)
            if widget is None:
                logger.error(
                    f"[EQ] Unknown mode '{self.eq_visualizer_mode}'. "
                    f"Available: {list(self.eq_widgets.keys())}"
                )
                return

            scroll_area = (
                self._active_scroll_area
                or self._resolve_scroll_area(chat_display_or_scroll)
            )
            if scroll_area is None:
                logger.error("[EQ] Could not resolve QScrollArea for visualizer")
                return

            current_widget = scroll_area.widget()
            if current_widget is widget:
                self.current_eq_widget = widget
                widget.show()
                widget.start_animation()
                return

            # Swap away from a different EQ widget (mode change) or chat contents
            if current_widget is not None:
                if (
                    self.current_eq_widget is not None
                    and current_widget is self.current_eq_widget
                ):
                    try:
                        current_widget.stop_animation()
                        if hasattr(current_widget, "set_idle"):
                            current_widget.set_idle()
                    except Exception:
                        pass
                    current_widget.hide()
                    scroll_area.takeWidget()
                    # Keep stored chat display from the original swap
                else:
                    scroll_area.takeWidget()
                    if self.stored_chat_display is None:
                        self.stored_chat_display = current_widget

            scroll_area.setWidget(widget)
            self._active_scroll_area = scroll_area
            self.current_eq_widget = widget

            widget.show()
            if self.stored_chat_display is not None:
                self.stored_chat_display.hide()

            try:
                widget.start_animation()
            except Exception as e:
                logger.error(f"[EQ] Failed to start animation: {e}")

            logger.info(
                f"[EQ] Switched to visualizer: {self.eq_visualizer_mode}",
                print_to_terminal=True,
            )
        except Exception as e:
            logger.error(f"[EQ] switch_to_eq_visualizer failed: {e}")

    def switch_to_chat_display(self, chat_display_or_scroll):
        """Restore chat messages in the scroll area."""
        try:
            if self.current_eq_widget is None and self.stored_chat_display is None:
                return

            if self.current_eq_widget is not None:
                try:
                    self.current_eq_widget.stop_animation()
                    if hasattr(self.current_eq_widget, "set_idle"):
                        self.current_eq_widget.set_idle()
                except Exception as e:
                    logger.error(f"[EQ] Failed to stop animation: {e}")

            scroll_area = self._active_scroll_area or self._resolve_scroll_area(
                chat_display_or_scroll
            )
            if scroll_area is None and self.current_eq_widget is not None:
                scroll_area = self._resolve_scroll_area(self.current_eq_widget)

            if scroll_area is None:
                logger.error("[EQ] Could not resolve QScrollArea to restore chat")
                return

            if scroll_area.widget() is self.current_eq_widget:
                scroll_area.takeWidget()
                if self.current_eq_widget is not None:
                    self.current_eq_widget.hide()

            restore = self.stored_chat_display
            if restore is None and isinstance(chat_display_or_scroll, QWidget):
                # Fall back: if caller passed messages widget / scroll contents
                if not isinstance(chat_display_or_scroll, QScrollArea):
                    restore = chat_display_or_scroll

            if restore is not None:
                scroll_area.setWidget(restore)
                restore.show()
                restore.setEnabled(True)

            self.stored_chat_display = None
            self.current_eq_widget = None
            self._active_scroll_area = None
            logger.info("[EQ] Restored chat display", print_to_terminal=True)
        except Exception as e:
            logger.error(f"[EQ] switch_to_chat_display failed: {e}")

    def update_eq_visualizer(self, audio_level: float, tts_playing: bool = False):
        """Drive the active visualizer from a scalar audio level."""
        if not self.current_eq_widget or self.eq_visualizer_mode == "None":
            return

        try:
            if tts_playing:
                base_level = audio_level * 8.0
                if audio_level > 0.1:
                    base_level *= 1.5
                elif audio_level > 0.05:
                    base_level *= 1.2
            else:
                base_level = audio_level * 25.0

            bar_values = self._synthesize_bars(base_level, audio_level, tts_playing)
            QTimer.singleShot(0, lambda: self._update_eq_widget_safe(bar_values))
        except Exception as e:
            logger.error(f"[EQ] update_eq_visualizer failed: {e}")

    def _synthesize_bars(
        self, base_level: float, audio_level: float, tts_playing: bool, num_bars: int = 24
    ) -> List[float]:
        values = []
        for i in range(num_bars):
            if i < 6:
                freq_multiplier = 1.8 + (i * 0.15)
            elif i < 12:
                freq_multiplier = 1.2 + ((i - 6) * 0.08)
            elif i < 18:
                freq_multiplier = 1.0 + ((i - 12) * 0.12)
            else:
                freq_multiplier = 1.4 + ((i - 18) * 0.18)

            if tts_playing:
                if audio_level > 0.15:
                    if i < 6:
                        freq_multiplier *= 1.4
                    elif i > 18:
                        freq_multiplier *= 1.6
                elif audio_level > 0.08 and 6 <= i < 18:
                    freq_multiplier *= 1.3
            else:
                if audio_level > 0.1:
                    if i < 6:
                        freq_multiplier *= 1.3
                    elif i > 18:
                        freq_multiplier *= 1.4
                elif audio_level > 0.05 and 6 <= i < 18:
                    freq_multiplier *= 1.2

            value = base_level * freq_multiplier
            variation_factor = 0.6 + (audio_level * 0.8)
            value *= 0.7 + variation_factor * random.random()
            values.append(max(0.1, min(1.0, value)))
        return values

    def _split_bands(self, values: List[float], n_points: int = 64):
        """Map a flat bar array into bass/mid/treble radius lists."""
        if not values:
            idle = [0.1] * n_points
            return idle, idle, idle

        n = len(values)
        bass_src = values[: max(1, n // 3)]
        mid_src = values[n // 3: (2 * n) // 3] or values
        treb_src = values[(2 * n) // 3:] or values

        def expand(src):
            if len(src) == n_points:
                return list(src)
            out = []
            for i in range(n_points):
                idx = int(i * len(src) / n_points)
                out.append(float(src[min(idx, len(src) - 1)]))
            return out

        return expand(bass_src), expand(mid_src), expand(treb_src)

    def _update_eq_widget_safe(self, bar_values):
        """Dispatch bar values to the active visualizer API."""
        try:
            widget = self.current_eq_widget
            if widget is None:
                return

            mode = self.eq_visualizer_mode
            if mode == "Bar EQ" and hasattr(widget, "set_eq_bars"):
                widget.set_eq_bars(bar_values)
            elif mode == "Circle EQ" and hasattr(widget, "set_eq_sections"):
                # Circle expects section count; pad/trim to match
                sections = getattr(widget, "num_sections", len(bar_values))
                vals = list(bar_values)
                if len(vals) < sections:
                    vals.extend([0.1] * (sections - len(vals)))
                elif len(vals) > sections:
                    vals = vals[:sections]
                widget.set_eq_sections(vals)
            elif mode.startswith("Waveform") and hasattr(widget, "set_band_radii"):
                bass, mid, treb = self._split_bands(bar_values, n_points=64)
                widget.set_band_radii(bass, mid, treb)
            elif hasattr(widget, "set_eq_bars"):
                widget.set_eq_bars(bar_values)
        except Exception as e:
            logger.error(f"[EQ] _update_eq_widget_safe failed: {e}")

    def is_eq_visualizer_active(self, voice_mode: bool, tts_playing: bool = False):
        return (
            (voice_mode or tts_playing)
            and self.eq_visualizer_mode != "None"
            and self.current_eq_widget is not None
        )

    def update_eq_visualizer_mode(self, mode: str):
        if mode not in EQ_MODES:
            logger.warning(f"[EQ] Ignoring unknown mode: {mode}")
            return
        self.eq_visualizer_mode = mode
        self.eq_mode_changed.emit(mode)
        logger.debug(f"[EQ] Mode updated to: {mode}")

    def get_eq_mode(self) -> str:
        return self.eq_visualizer_mode

    def get_available_eq_modes(self) -> list:
        return [m for m in EQ_MODES if m != "None"]
