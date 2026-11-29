"""
Audio visualizers for voice mode.

Widgets live under ``widgets/``. Voice-mode hosting uses ``waveform_stack``
and the chat-tab ``EQVisualizer`` bridge.
"""

from .widgets import (
    BarEQWidget,
    CircleEQWidget,
    CircularNetEQWidget,
    CircularGradientEQWidget,
)
from .waveform_stack import (
    WaveformStackWidget,
    build_waveform_net_stack,
    build_waveform_gradient_stack,
    build_waveform_blue_gradient_stack,
)

__all__ = [
    "BarEQWidget",
    "CircleEQWidget",
    "CircularNetEQWidget",
    "CircularGradientEQWidget",
    "WaveformStackWidget",
    "build_waveform_net_stack",
    "build_waveform_gradient_stack",
    "build_waveform_blue_gradient_stack",
]
