"""Layered bass/mid/treble waveform containers for voice-mode EQ."""

from pyside_chat.core.shared_imports.pyside_imports import *


class WaveformStackWidget(QWidget):
    """Host that stacks three translucent net/gradient layers over a black bg."""

    def __init__(self, layer_factory, parent=None):
        """
        Args:
            layer_factory: callable(parent) -> (bass, mid, treble) widgets
                           each exposing start_animation/stop_animation/
                           set_net_radii/set_idle.
        """
        super().__init__(parent)
        self.setMinimumSize(500, 500)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("background: #000000;")

        self._bg = QWidget(self)
        self._bg.setStyleSheet("background: #000000;")
        self._bg.lower()

        self.bass, self.mid, self.treble = layer_factory(self)
        for layer in (self.bass, self.mid, self.treble):
            layer.setParent(self)
            layer.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._layers = (self.bass, self.mid, self.treble)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self.rect()
        self._bg.setGeometry(rect)
        for layer in self._layers:
            layer.setGeometry(rect)

    def start_animation(self):
        for layer in self._layers:
            layer.start_animation()
            layer.show()

    def stop_animation(self):
        for layer in self._layers:
            layer.stop_animation()

    def set_idle(self):
        for layer in self._layers:
            if hasattr(layer, "set_idle"):
                layer.set_idle()

    def set_band_radii(self, bass_vals, mid_vals, treble_vals):
        self.bass.set_net_radii(bass_vals)
        self.mid.set_net_radii(mid_vals)
        self.treble.set_net_radii(treble_vals)


def build_waveform_net_stack(parent=None) -> WaveformStackWidget:
    from pyside_chat.ui.visualizers.widgets.circular_net_eq_widget import (
        CircularNetEQWidget,
    )

    def factory(host):
        return (
            CircularNetEQWidget(host, num_points=64, color=(80, 180, 255)),
            CircularNetEQWidget(host, num_points=64, color=(255, 80, 180)),
            CircularNetEQWidget(host, num_points=64, color=(220, 255, 120)),
        )

    return WaveformStackWidget(factory, parent)


def build_waveform_gradient_stack(parent=None) -> WaveformStackWidget:
    from pyside_chat.ui.visualizers.widgets.circular_gradient_eq_widget import (
        CircularGradientEQWidget,
    )

    def factory(host):
        return (
            CircularGradientEQWidget(host, num_points=64, color=(80, 180, 255)),
            CircularGradientEQWidget(host, num_points=64, color=(255, 80, 180)),
            CircularGradientEQWidget(
                host, num_points=64, color=(220, 255, 120)),
        )

    return WaveformStackWidget(factory, parent)


def build_waveform_blue_gradient_stack(parent=None) -> WaveformStackWidget:
    from pyside_chat.ui.visualizers.widgets.circular_gradient_eq_widget import (
        CircularGradientEQWidget,
    )

    def factory(host):
        return (
            CircularGradientEQWidget(
                host, num_points=64, color=(80, 180, 255),
                alpha=255, radius_scale=1.0, radius_ratio=0.30, energy_mult=1.5,
            ),
            CircularGradientEQWidget(
                host, num_points=64, color=(100, 140, 255),
                alpha=255, radius_scale=0.9, radius_ratio=0.30, energy_mult=1.5,
            ),
            CircularGradientEQWidget(
                host, num_points=64, color=(120, 220, 255),
                alpha=255, radius_scale=0.81, radius_ratio=0.30, energy_mult=1.5,
            ),
        )

    return WaveformStackWidget(factory, parent)
