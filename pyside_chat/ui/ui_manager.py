from pyside_chat.core.shared_imports.pyside_imports import *
from pyside_chat.core.shared_imports.shared_imports import *


# Import UI components needed for first paint (chat only).
# Model / Personality / Memory tabs are imported on first activation.
from pyside_chat.ui.tabs.chat_tab.chat_tab import ChatTab
from pyside_chat.ui.tabs.tab_styles import TabStyles
from pyside_chat.ui.themes.styles import light_stylesheet, dark_stylesheet
from pyside_chat.core.utils.prompts import PromptFormatter

# Import ConfigManager
from pyside_chat.config.config_manager import ConfigManager


"""
UI Manager - Handles UI setup, menu creation, and styling
"""

logger = CustomLogger.get_logger(__name__)


class UIManager:
    """Manages UI setup, menu creation, and styling"""

    def __init__(self, main_window: QMainWindow, config_manager: ConfigManager):
        self.main_window = main_window
        self.config_manager = config_manager
        self.tabs: Optional[QTabWidget] = None
        self.chat_tab: Optional[ChatTab] = None
        self.model_tab = None
        self.personality_tab = None
        self.memory_tab = None
        self.status_bar: Optional[QStatusBar] = None
        self.status_var: str = ""

        # Deferred tab construction state
        self._memory_enabled = False
        self._conversation_manager = None
        self._memory_service = None
        self._personality_service = None
        self._lazy_tab_indexes = {}  # name -> tab index of placeholder
        self._on_tab_created = None  # optional callback(name, widget)

        # Menu actions for external connections
        self.menu_actions = {}

    def setup_ui(self, conversation_manager, summarization_service, memory_enabled, memory_service=None, personality_service=None):
        """Setup the main UI components (chat eager; other tabs lazy)."""
        try:
            # Set window properties
            self.main_window.setWindowTitle(
                "Ollama Chat - Local LLM Chat Application")
            self.main_window.setGeometry(100, 100, 1200, 800)
            
            # Apply custom title bar styling
            self._setup_custom_title_bar()

            # Create central widget
            central_widget = QWidget()
            self.main_window.setCentralWidget(central_widget)

            # Create main layout
            main_layout = QVBoxLayout(central_widget)

            # Create tab widget with external styling
            self.tabs = QTabWidget()
            self.tabs.setStyleSheet(TabStyles.get_tab_style())
            main_layout.addWidget(self.tabs)

            self._conversation_manager = conversation_manager
            self._memory_enabled = bool(memory_enabled)
            self._memory_service = memory_service
            self._personality_service = personality_service

            # Chat tab is required for first paint
            self.chat_tab = ChatTab(
                parent=self.main_window,
                conversation_manager=conversation_manager,
                summarization_service=summarization_service,
                config_manager=self.config_manager
            )
            self.tabs.addTab(self.chat_tab, "Chat")

            # Placeholders for secondary tabs — built on first click
            self.model_tab = None
            self.personality_tab = None
            self.memory_tab = None
            self._lazy_tab_indexes = {
                "model": self.tabs.addTab(QWidget(), "Model Manager"),
                "personality": self.tabs.addTab(QWidget(), "Personalities"),
            }
            if self._memory_enabled:
                self._lazy_tab_indexes["memory"] = self.tabs.addTab(
                    QWidget(), "Memory")

            self.tabs.currentChanged.connect(self._on_tab_changed)

            # Setup status bar
            self.status_bar = QStatusBar(self.main_window)
            self.main_window.setStatusBar(self.status_bar)
            self.status_var = PromptFormatter.format_status_message("ready")
            self.status_bar.showMessage(self.status_var)

            logger.info(
                "[ID:0106] UI setup completed (chat eager; other tabs lazy)",
                print_to_terminal=True,
            )

        except Exception as e:
            logger.error(f"[ID:0105] Error setting up UI: {e}")
            raise

    def set_tab_created_callback(self, callback):
        """Register callback(name, widget) invoked when a lazy tab is created."""
        self._on_tab_created = callback

    def _on_tab_changed(self, index: int):
        """Materialize a lazy tab the first time it is selected."""
        try:
            for name, placeholder_index in list(self._lazy_tab_indexes.items()):
                if index == placeholder_index:
                    self.ensure_tab(name)
                    break
        except Exception as e:
            logger.error(f"[ID:0106A] Error lazy-loading tab: {e}")

    def ensure_tab(self, name: str):
        """Create a secondary tab on demand. Returns the tab widget or None."""
        if name == "model":
            if self.model_tab is None:
                from pyside_chat.ui.tabs.model_tab import ModelTab
                self.model_tab = ModelTab()
                idx = self._lazy_tab_indexes.get("model", 1)
                self.tabs.removeTab(idx)
                self.tabs.insertTab(idx, self.model_tab, "Model Manager")
                self.tabs.setCurrentIndex(idx)
                self._lazy_tab_indexes.pop("model", None)
                # Recompute remaining placeholder indexes after remove/insert
                self._reindex_lazy_tabs()
                logger.info("[ID:0106B] Model tab created on demand", print_to_terminal=True)
                if self._on_tab_created:
                    self._on_tab_created("model", self.model_tab)
            return self.model_tab

        if name == "personality":
            if self.personality_tab is None:
                from pyside_chat.ui.tabs.personality_tab import PersonalityTab
                self.personality_tab = PersonalityTab(
                    config_manager=self.config_manager,
                    personality_model=self._personality_service,
                )
                idx = self._lazy_tab_indexes.get("personality", 2)
                self.tabs.removeTab(idx)
                self.tabs.insertTab(idx, self.personality_tab, "Personalities")
                self.tabs.setCurrentIndex(idx)
                self._lazy_tab_indexes.pop("personality", None)
                self._reindex_lazy_tabs()
                logger.info(
                    "[ID:0106C] Personality tab created on demand",
                    print_to_terminal=True,
                )
                if self._on_tab_created:
                    self._on_tab_created("personality", self.personality_tab)
            return self.personality_tab

        if name == "memory":
            if not self._memory_enabled:
                return None
            if self.memory_tab is None:
                from pyside_chat.ui.tabs.memory_tab import MemoryTab
                self.memory_tab = MemoryTab(memory_service=self._memory_service)
                if hasattr(self.memory_tab, "set_conversation_service"):
                    self.memory_tab.set_conversation_service(
                        self._conversation_manager)
                idx = self._lazy_tab_indexes.get("memory", 3)
                self.tabs.removeTab(idx)
                self.tabs.insertTab(idx, self.memory_tab, "Memory")
                self.tabs.setCurrentIndex(idx)
                self._lazy_tab_indexes.pop("memory", None)
                self._reindex_lazy_tabs()
                logger.info("[ID:0106D] Memory tab created on demand", print_to_terminal=True)
                if self._on_tab_created:
                    self._on_tab_created("memory", self.memory_tab)
            return self.memory_tab

        return None

    def _reindex_lazy_tabs(self):
        """Refresh placeholder indexes after a tab was replaced."""
        updated = {}
        for i in range(self.tabs.count()):
            title = self.tabs.tabText(i)
            if title == "Model Manager" and self.model_tab is None:
                updated["model"] = i
            elif title == "Personalities" and self.personality_tab is None:
                updated["personality"] = i
            elif title == "Memory" and self.memory_tab is None:
                updated["memory"] = i
        self._lazy_tab_indexes = updated

    def setup_menu_bar(self):
        """Setup the menu bar with all actions"""
        try:
            menubar = self.main_window.menuBar()

            # File menu
            file_menu = menubar.addMenu("&File")

            # New conversation action
            new_conversation_action = QAction(
                "&New Conversation", self.main_window)
            new_conversation_action.setShortcut("Ctrl+N")
            new_conversation_action.setStatusTip("Start a new conversation")
            file_menu.addAction(new_conversation_action)
            self.menu_actions['new_conversation'] = new_conversation_action

            # Clear chat action
            clear_chat_action = QAction("&Clear Chat", self.main_window)
            clear_chat_action.setShortcut("Ctrl+L")
            clear_chat_action.setStatusTip("Clear the current chat display")
            file_menu.addAction(clear_chat_action)
            self.menu_actions['clear_chat'] = clear_chat_action

            file_menu.addSeparator()

            # Save chat action
            save_chat_action = QAction("&Save Chat...", self.main_window)
            save_chat_action.setShortcut("Ctrl+S")
            save_chat_action.setStatusTip("Save current chat to file")
            file_menu.addAction(save_chat_action)
            self.menu_actions['save_chat'] = save_chat_action

            # Load chat action
            load_chat_action = QAction("&Load Chat...", self.main_window)
            load_chat_action.setShortcut("Ctrl+O")
            load_chat_action.setStatusTip("Load chat from file")
            file_menu.addAction(load_chat_action)
            self.menu_actions['load_chat'] = load_chat_action

            file_menu.addSeparator()

            # Exit action
            exit_action = QAction("E&xit", self.main_window)
            exit_action.setShortcut("Ctrl+Q")
            exit_action.setStatusTip("Exit the application")
            file_menu.addAction(exit_action)
            self.menu_actions['exit'] = exit_action

            # Edit menu
            edit_menu = menubar.addMenu("&Edit")

            # Settings action
            settings_action = QAction("&Settings...", self.main_window)
            settings_action.setShortcut("Ctrl+,")
            settings_action.setStatusTip("Open application settings")
            edit_menu.addAction(settings_action)
            self.menu_actions['settings'] = settings_action

            # Tools menu
            tools_menu = menubar.addMenu("&Tools")

            # Refresh models action
            refresh_models_action = QAction(
                "&Refresh Models", self.main_window)
            refresh_models_action.setStatusTip(
                "Refresh available models from Ollama")
            tools_menu.addAction(refresh_models_action)
            self.menu_actions['refresh_models'] = refresh_models_action

            # Help menu
            help_menu = menubar.addMenu("&Help")

            # About action
            about_action = QAction("&About", self.main_window)
            about_action.setStatusTip("About Ollama Chat")
            help_menu.addAction(about_action)
            self.menu_actions['about'] = about_action

            logger.info("[ID:0104] Menu bar setup completed successfully")

        except Exception as e:
            logger.error(f"[ID:0103] Error setting up menu bar: {e}")
            raise

    def apply_theme(self, theme: str = "Dark"):
        """Apply the specified theme"""
        try:
            if theme == "Light":
                self.main_window.setStyleSheet(light_stylesheet)
            else:
                self.main_window.setStyleSheet(dark_stylesheet)

            logger.info(f"[ID:0102] Theme applied: {theme}")

        except Exception as e:
            logger.error(f"[ID:0101] Error applying theme: {e}")

    def update_status(self, message: str):
        """Update status bar message"""
        try:
            self.status_var = message
            if self.status_bar:
                self.status_bar.showMessage(self.status_var)
        except Exception as e:
            logger.error(f"[ID:0100] Error updating status: {e}")

    def get_menu_action(self, action_name: str) -> Optional[QAction]:
        """Get a menu action by name"""
        return self.menu_actions.get(action_name)

    def get_main_window(self) -> Optional[QMainWindow]:
        """Get the main window"""
        return self.main_window

    def get_chat_tab(self) -> Optional[ChatTab]:
        """Get the chat tab"""
        return self.chat_tab

    def get_model_tab(self):
        """Get the model tab (None until first opened)."""
        return self.model_tab

    def get_personality_tab(self):
        """Get the personality tab (None until first opened)."""
        return self.personality_tab

    def get_memory_tab(self):
        """Get the memory tab (None until first opened)."""
        return self.memory_tab

    def get_tabs(self) -> Optional[QTabWidget]:
        """Get the tab widget"""
        return self.tabs

    def _setup_custom_title_bar(self):
        """Setup custom title bar styling"""
        try:
            # Apply custom title bar stylesheet
            # Note: Title bar styling varies by platform and may not work on all systems
            title_bar_style = """
            QMainWindow {
                background-color: #2d2d2d;
            }
            
            /* Title bar styling - may not work on all platforms */
            QMainWindow::title {
                background-color: #1e1e1e;
                color: #ffffff;
                padding: 5px;
                font-weight: bold;
                font-size: 12px;
            }
            
            QMainWindow::title:active {
                background-color: #0078d4;
            }
            
            QMainWindow::title:inactive {
                background-color: #3d3d3d;
            }
            
            /* Alternative approach for Windows */
            QMainWindow QWidget {
                background-color: #2d2d2d;
            }
            """
            
            self.main_window.setStyleSheet(title_bar_style)
            
            # Set window properties for better title bar appearance
            self.main_window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
            self.main_window.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
            
            logger.info("[ID:0107] Custom title bar styling applied successfully")
            
        except Exception as e:
            logger.error(f"[ID:0106] Error setting up custom title bar: {e}")

    def set_title_bar_color(self, color: str):
        """Set the title bar color
        
        Args:
            color: Hex color code (e.g., '#1e1e1e', '#0078d4', '#2d2d2d')
        """
        try:
            # Create stylesheet with custom color
            title_bar_style = f"""
            QMainWindow {{
                background-color: #2d2d2d;
            }}
            
            QMainWindow::title {{
                background-color: {color};
                color: #ffffff;
                padding: 5px;
                font-weight: bold;
                font-size: 12px;
            }}
            
            QMainWindow::title:active {{
                background-color: {color};
            }}
            
            QMainWindow::title:inactive {{
                background-color: {color};
                opacity: 0.7;
            }}
            
            QMainWindow QWidget {{
                background-color: #2d2d2d;
            }}
            """
            
            self.main_window.setStyleSheet(title_bar_style)
            logger.info(f"[ID:0108] Title bar color changed to: {color}")
            
        except Exception as e:
            logger.error(f"[ID:0109] Error setting title bar color: {e}")

    def get_title_bar_preset_colors(self) -> dict:
        """Get preset title bar colors
        
        Returns:
            Dictionary of preset color names and hex codes
        """
        return {
            "Dark Gray": "#1e1e1e",
            "Medium Gray": "#2d2d2d", 
            "Light Gray": "#3d3d3d",
            "Blue": "#0078d4",
            "Dark Blue": "#106ebe",
            "Purple": "#5b2bd9",
            "Green": "#107c10",
            "Orange": "#d83b01",
            "Red": "#d13438",
            "Teal": "#008272"
        }

    def set_title_bar_preset_color(self, preset_name: str):
        """Set title bar color using a preset
        
        Args:
            preset_name: Name of the preset color
        """
        try:
            presets = self.get_title_bar_preset_colors()
            if preset_name in presets:
                self.set_title_bar_color(presets[preset_name])
                logger.info(f"[ID:0110] Applied preset title bar color: {preset_name}")
            else:
                logger.warning(f"[ID:0111] Unknown preset color: {preset_name}")
                
        except Exception as e:
            logger.error(f"[ID:0112] Error setting preset title bar color: {e}")

    def show_about_dialog(self):
        """Show the about dialog"""
        try:
            about_text = PromptFormatter.get_menu_text("about_text")
            QMessageBox.about(self.main_window,
                              "About Ollama Chat", about_text)
        except Exception as e:
            logger.error(f"[ID:0099] Error showing about dialog: {e}")

    def show_clear_chat_dialog(self) -> bool:
        """Show clear chat confirmation dialog"""
        try:
            question_text = PromptFormatter.get_menu_text(
                "clear_chat_question")
            reply = QMessageBox.question(
                self.main_window, "Clear Chat", question_text,
                QMessageBox.Yes | QMessageBox.No
            )
            return reply == QMessageBox.Yes
        except Exception as e:
            logger.error(f"[ID:0098] Error showing clear chat dialog: {e}")
            return False
