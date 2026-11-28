"""Permission requests for out-of-sandbox filesystem tool calls."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ToolPermissionRequest:
    """Cross-thread request: worker waits; UI resolves on the main thread."""

    tool_name: str
    path: str
    suggested_root: str
    event: threading.Event = field(default_factory=threading.Event)
    allowed: bool = False
    remember: bool = False  # persist suggested_root into config
    decided: bool = False
    resolution: str = ""  # "once" | "folder" | "deny" | "timeout"

    def resolve(self, allowed: bool, remember: bool = False, resolution: str = "") -> None:
        self.allowed = allowed
        self.remember = remember
        self.resolution = resolution or ("folder" if remember else ("once" if allowed else "deny"))
        self.decided = True
        self.event.set()

    def wait(self, timeout: Optional[float] = 120.0) -> bool:
        ok = self.event.wait(timeout=timeout)
        if not ok:
            self.allowed = False
            self.remember = False
            self.resolution = "timeout"
            self.decided = True
        return self.allowed
