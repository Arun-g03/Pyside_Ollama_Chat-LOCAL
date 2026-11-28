"""
In-chat tool permission prompt.

Looks like a system strip in the message list, not a user/AI bubble.
"""

from __future__ import annotations

from pyside_chat.core.shared_imports.pyside_imports import *
from pyside_chat.core.logging.logger import CustomLogger

logger = CustomLogger.get_logger(__name__)


class ToolPermissionBanner(QFrame):
    """Compact prompt row for approving filesystem tool access."""

    decided = Signal(object)  # ToolPermissionRequest

    def __init__(self, request, parent=None):
        super().__init__(parent)
        self.request = request
        self.setObjectName("toolPermissionBanner")
        self._build_ui()

    def _build_ui(self):
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet("""
            QFrame#toolPermissionBanner {
                background-color: #2a2f36;
                border: 1px solid #3d4654;
                border-left: 3px solid #c9a227;
                border-radius: 6px;
            }
            QLabel#toolPromptTitle {
                color: #e8e8e8;
                font-size: 12px;
                font-weight: 600;
            }
            QLabel#toolPromptDetail {
                color: #a8b0bc;
                font-size: 11px;
            }
            QLabel#toolPromptPath {
                color: #d7dee8;
                font-family: Consolas, 'Courier New', monospace;
                font-size: 11px;
                background-color: #1e2228;
                border-radius: 4px;
                padding: 6px 8px;
            }
            QPushButton#toolAllowOnce, QPushButton#toolAllowFolder, QPushButton#toolDeny {
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 11px;
                font-weight: 600;
                min-width: 88px;
            }
            QPushButton#toolAllowOnce {
                background-color: #2f6fed;
                color: #ffffff;
            }
            QPushButton#toolAllowOnce:hover { background-color: #3b7cff; }
            QPushButton#toolAllowFolder {
                background-color: #2d6a4f;
                color: #ffffff;
            }
            QPushButton#toolAllowFolder:hover { background-color: #40916c; }
            QPushButton#toolDeny {
                background-color: #4a5560;
                color: #e8e8e8;
            }
            QPushButton#toolDeny:hover { background-color: #5c6770; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        title = QLabel("Tool wants access outside allowed folders")
        title.setObjectName("toolPromptTitle")
        layout.addWidget(title)

        detail = QLabel(
            f"<b>{self.request.tool_name}</b> requested a path outside the sandbox. "
            "Allow this once, remember the folder, or deny."
        )
        detail.setObjectName("toolPromptDetail")
        detail.setWordWrap(True)
        detail.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(detail)

        path_label = QLabel(self.request.path)
        path_label.setObjectName("toolPromptPath")
        path_label.setWordWrap(True)
        path_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(path_label)

        if self.request.suggested_root and self.request.suggested_root != self.request.path:
            folder_hint = QLabel(f"Folder to remember: {self.request.suggested_root}")
            folder_hint.setObjectName("toolPromptDetail")
            folder_hint.setWordWrap(True)
            layout.addWidget(folder_hint)

        buttons = QHBoxLayout()
        buttons.addStretch()

        allow_once = QPushButton("Allow once")
        allow_once.setObjectName("toolAllowOnce")
        allow_once.clicked.connect(self._on_allow_once)
        buttons.addWidget(allow_once)

        allow_folder = QPushButton("Allow folder")
        allow_folder.setObjectName("toolAllowFolder")
        allow_folder.clicked.connect(self._on_allow_folder)
        buttons.addWidget(allow_folder)

        deny = QPushButton("Deny")
        deny.setObjectName("toolDeny")
        deny.clicked.connect(self._on_deny)
        buttons.addWidget(deny)

        layout.addLayout(buttons)

    def _disable_buttons(self):
        for btn in self.findChildren(QPushButton):
            btn.setEnabled(False)

    def _show_result(self, text: str):
        self._disable_buttons()
        # Replace interactive content with a quiet status strip
        while self.layout().count():
            item = self.layout().takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        status = QLabel(text)
        status.setObjectName("toolPromptDetail")
        status.setWordWrap(True)
        self.layout().addWidget(status)
        self.setStyleSheet("""
            QFrame#toolPermissionBanner {
                background-color: #252a30;
                border: 1px solid #333941;
                border-left: 3px solid #6c757d;
                border-radius: 6px;
            }
            QLabel#toolPromptDetail {
                color: #9aa3ad;
                font-size: 11px;
            }
        """)

    def _on_allow_once(self):
        self.request.resolve(True, remember=False, resolution="once")
        self._show_result(f"Allowed once: {self.request.path}")
        self.decided.emit(self.request)

    def _on_allow_folder(self):
        self.request.resolve(True, remember=True, resolution="folder")
        self._show_result(f"Allowed folder: {self.request.suggested_root}")
        self.decided.emit(self.request)

    def _on_deny(self):
        self.request.resolve(False, remember=False, resolution="deny")
        self._show_result(f"Denied: {self.request.path}")
        self.decided.emit(self.request)

    def mark_timeout(self):
        if not self.request.decided:
            self.request.resolve(False, remember=False, resolution="timeout")
        self._show_result(f"Timed out — denied: {self.request.path}")
