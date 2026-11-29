"""
Consolidated Voice Service

This is the main voice service that handles all voice functionality:
- Speech-to-Text (STT) for voice input
- Text-to-Speech (TTS) for AI responses
- Voice recording and playback
- Threading integration for non-blocking operations
"""

from pyside_chat.core.shared_imports.pyside_imports import *
from pyside_chat.core.shared_imports.shared_imports import *
from pyside_chat.core.shared_imports.audio_imports import *
from pyside_chat.core.utils.threading_utils import log_thread_info

logger = CustomLogger.get_logger(__name__)


class VoiceService(QObject):
    """Consolidated voice service for handling all voice functionality"""
    
    # Signals
    voice_input_received = Signal(str)
    voice_input_error = Signal(str)
    tts_started = Signal()
    tts_finished = Signal()
    tts_error = Signal(str)
    recording_started = Signal()
    recording_stopped = Signal()
    recording_error = Signal(str)
    voice_processing_started = Signal()
    voice_processing_finished = Signal()
    audio_level_changed = Signal(float)
    eq_bars_changed = Signal(list)
    user_interrupted = Signal()
    request_cancelled = Signal()
    voice_status_changed = Signal(str)
    voice_service_ready = Signal()

    _instance = None

    @staticmethod
    def get_instance():
        """Get the singleton instance"""
        if VoiceService._instance is None:
            VoiceService._instance = VoiceService()
        return VoiceService._instance

    def __init__(self):
        super().__init__()

        # Services
        self.recording_service = None
        self.stt_service = None
        self.tts_service = None  # active TTS backend (Coqui or OpenVoice)
        self.coqui_tts_service = None
        self.openvoice_tts_service = None

        # State tracking
        self.is_recording = False
        self.is_processing_voice = False
        self.is_playing_tts = False
        self.continuous_voice_mode = False
        self._last_processed_audio = None
        self._last_emitted_voice_text = None

        # Settings
        self.voice_settings = {
            "stt_api": "Vosk (Offline)",
            "tts_api": "Coqui TTS",
            "tts_voice": "default",
            "auto_speak": True,
            "voice_speed": 1.0,
            "recording_timeout": 10.0,
            "silence_duration": 2.0,
            "silence_threshold": 0.005,
            "mic_sensitivity": 1.0,
            "coqui_model": "tts_models/en/vctk/vits",
            "coqui_speaker": "ED",
            "openvoice_emotion": "dynamic",
            "openvoice_voice_lock": True,
            "openvoice_voice_gender": "male",
            "eq_visualizer": "None",
            "tts_streaming": True,
            "allow_interruptions": True,
            "interruption_threshold": 0.5
        }
        self.personality_service = None

        
        # Initialize services
        self._initialize_services()

        # Setup connections
        self._setup_connections()

        logger.info("VoiceService initialized successfully")

    def _pump_ui_while_loading(self):
        """Let the voice-loading throbber paint between heavy init steps."""
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.processEvents()
        except Exception:
            pass

    def _initialize_services(self):
        """Initialize voice services"""
        try:
            # Initialize recording service
            logger.info("Initializing recording service...")
            print("[VOICE_INIT] Initializing recording service...")
            self._pump_ui_while_loading()
            from .audio.recording_service import RecordingService
            self.recording_service = RecordingService()
            print(f"[VOICE_INIT] Recording service created: {self.recording_service}")
            print(f"[VOICE_INIT] Recording service available: {self.recording_service.is_available() if self.recording_service else 'None'}")
            
            # Initialize STT service
            logger.info("Initializing STT service...")
            print("[VOICE_INIT] Initializing STT service...")
            self._pump_ui_while_loading()
            from .stt.stt_service import STTService
            self.stt_service = STTService()
            print(f"[VOICE_INIT] STT service created: {self.stt_service}")
            print(f"[VOICE_INIT] STT service available: {self.stt_service.is_available() if self.stt_service else 'None'}")
            
            # Initialize TTS backends (Coqui default; OpenVoice on demand)
            logger.info("Initializing TTS service...")
            print("[VOICE_INIT] Initializing TTS service...")
            self._pump_ui_while_loading()
            from .tts.coqui_tts_service import CoquiTTSService
            self.coqui_tts_service = CoquiTTSService.get_instance()
            self.tts_service = self.coqui_tts_service
            print(f"[VOICE_INIT] Coqui TTS created: {self.coqui_tts_service}")
            print(
                f"[VOICE_INIT] Coqui available: "
                f"{self.coqui_tts_service.is_available() if self.coqui_tts_service else 'None'}"
            )
            # Apply preferred backend from settings (may switch to OpenVoice)
            self._apply_tts_backend(self.voice_settings.get("tts_api", "Coqui TTS"))

            self._apply_recording_settings()

            logger.info("All voice services initialized successfully")
            print("[VOICE_INIT] All voice services initialized successfully")
            self.voice_service_ready.emit()
            
        except Exception as e:
            logger.error(f"Failed to initialize voice services: {e}")
            print(f"[VOICE_INIT] ❌ Failed to initialize voice services: {e}")
            self.voice_input_error.emit(f"Voice service initialization failed: {str(e)}")

    def _setup_connections(self):
        """Setup signal connections"""
        try:
            # Connect STT service signals (queued so nested emits during stop still deliver)
            if self.stt_service:
                queued = Qt.ConnectionType.QueuedConnection
                self.stt_service.text_received.connect(
                    self._on_stt_text_received, queued)
                self.stt_service.error_occurred.connect(
                    self._on_stt_error, queued)

            # Connect TTS backends (active + Coqui fallback)
            if self.coqui_tts_service:
                self._connect_tts_signals(self.coqui_tts_service)
            if self.tts_service and self.tts_service is not self.coqui_tts_service:
                self._connect_tts_signals(self.tts_service)

            # Connect recording service signals (Queued: emits come from a
            # plain threading.Thread, not a QThread).
            if self.recording_service:
                queued = Qt.ConnectionType.QueuedConnection
                self.recording_service.recording_started.connect(
                    self._on_recording_started, queued)
                self.recording_service.recording_stopped.connect(
                    self._on_recording_stopped, queued)
                self.recording_service.recording_error.connect(
                    self._on_recording_error, queued)
                self.recording_service.audio_level_changed.connect(
                    self._on_audio_level_changed, queued)
                self.recording_service.eq_bars_changed.connect(
                    self.eq_bars_changed.emit, queued)
                self.recording_service.recording_auto_stopped.connect(
                    self._on_recording_auto_stopped, queued)
                if hasattr(self.recording_service, "recording_take_ready"):
                    self.recording_service.recording_take_ready.connect(
                        self._on_recording_take_ready, queued)
                
            logger.info("Voice service connections established")
            try:
                print(
                    f"[VOICE] VoiceService thread={self.thread()} "
                    f"recording_service thread="
                    f"{self.recording_service.thread() if self.recording_service else None}"
                )
            except Exception:
                pass

        except Exception as e:
            
            logger.error(f"Failed to setup voice service connections: {e}")

    def is_voice_available(self) -> bool:
        """Check if voice functionality is available"""
        stt_ready = self.stt_service and self.stt_service.is_initialized()
        # Prefer configured backend; fall back to Coqui for readiness checks
        active = self.tts_service or self.coqui_tts_service
        tts_ready = active and active.is_initialized()
        recording_ready = self.recording_service and self.recording_service.is_initialized()
        if stt_ready:
            print((f"\033[32m[VOICE_AVAILABILITY] STT ready: {stt_ready}\033[0m"))
        if tts_ready:
            print((f"\033[32m[VOICE_AVAILABILITY] TTS ready: {tts_ready}\033[0m"))
        if recording_ready:
            print((f"\033[32m[VOICE_AVAILABILITY] Recording ready: {recording_ready}\033[0m"))
        
        if not stt_ready:
            print(f"[VOICE_AVAILABILITY] STT service: {self.stt_service}")
            if self.stt_service:
                print(f"[VOICE_AVAILABILITY] STT initialized: {self.stt_service.is_initialized()}")
        
        if not tts_ready:
            print(f"[VOICE_AVAILABILITY] TTS service: {self.tts_service}")
            if self.tts_service:
                print((f"\033[31m[VOICE_AVAILABILITY] TTS initialized: {self.tts_service.is_initialized()}\033[0m"))
        
        if not recording_ready:
            print(f"[VOICE_AVAILABILITY] Recording service: {self.recording_service}")
            if self.recording_service:
                print(f"[VOICE_AVAILABILITY] Recording initialized: {self.recording_service.is_initialized()}")

        return stt_ready and tts_ready and recording_ready

    def is_voice_input_available(self) -> bool:
        """Check if voice input (STT + Recording) is available"""
        stt_ready = self.stt_service and self.stt_service.is_initialized()
        recording_ready = self.recording_service and self.recording_service.is_initialized()
        return stt_ready and recording_ready

    def is_initializing(self) -> bool:
        """Check if voice service is currently initializing"""
        # Service is initializing if it exists but is not yet fully available
        # This means at least one of the sub-services is not yet initialized
        if not self.is_voice_available():
            # Check if any services exist (initialization has started)
            has_services = (self.stt_service is not None or 
                          self.tts_service is not None or 
                          self.recording_service is not None)
            return has_services
        return False

    def start_voice_input(self):
        """Start voice recording"""
        try:
            if not self.recording_service:
                logger.error("Recording service not available")
                self.voice_input_error.emit("Recording service not available")
                return

            if self.is_recording:
                logger.debug("Already recording, skipping")
                return

            # Ensure latest silence/timeout settings are applied each take
            self._apply_recording_settings()

            print(f"[VOICE SERVICE] 🎤 Starting voice input...")
            logger.debug("Starting voice input")
            self._last_emitted_voice_text = None
            self.recording_service.start_recording()
            self.is_recording = True
            print(f"[VOICE SERVICE] ✅ Voice input started successfully")

        except Exception as e:
            print(f"[VOICE SERVICE] ❌ Error starting voice input: {e}")
            logger.error(f"Error starting voice input: {e}")
            self.voice_input_error.emit(f"Failed to start voice input: {str(e)}")

    def stop_voice_input(self):
        """Stop voice recording and send the take to STT when speech was heard."""
        try:
            if not self.recording_service:
                return

            pending_file = getattr(self.recording_service, "audio_file", None)
            has_frames = bool(getattr(self.recording_service, "frames", None))
            # Allow processing an auto-saved take even if is_recording was cleared
            if (
                not self.is_recording
                and not has_frames
                and (
                    not pending_file
                    or pending_file == self._last_processed_audio
                )
            ):
                return

            logger.debug("Stopping voice input")
            result = self.recording_service.stop_recording()
            self.is_recording = False
            if result and result[0]:
                self._process_recorded_audio(result[0], bool(result[1]))

        except Exception as e:
            logger.error(f"Error stopping voice input: {e}")

    def _process_recorded_audio(self, audio_file_path, speech_detected: bool):
        """Run STT once per saved take (deduped across auto/manual stop)."""
        if not audio_file_path:
            return
        if not speech_detected:
            print(
                f"[VOICE SERVICE] 🔇 Audio saved but no speech detected: "
                f"{audio_file_path}"
            )
            return
        if audio_file_path == self._last_processed_audio:
            print(
                f"[VOICE SERVICE] ⏭️ Already processed: {audio_file_path}"
            )
            return
        if not self.stt_service:
            print("[VOICE SERVICE] ⚠️ STT service not available")
            logger.warning("STT service not available")
            return
        try:
            self._last_processed_audio = audio_file_path
            self.is_processing_voice = True
            self.voice_processing_started.emit()
            print(
                f"[VOICE SERVICE] 🎤 Processing recording with STT: "
                f"{audio_file_path}"
            )
            logger.info(
                f"Processing recorded audio with STT: {audio_file_path}",
                print_to_terminal=True,
            )
            text = self.stt_service.process_audio_file(audio_file_path)
            # Drive the pipeline from the return value — do not rely only on
            # text_received (that signal was not reaching the handler).
            if text and str(text).strip():
                self._on_stt_text_received(str(text).strip())
            else:
                self.is_processing_voice = False
                self.voice_processing_finished.emit()
                print("[VOICE SERVICE] 🔇 STT returned no usable text")
        except Exception as e:
            self.is_processing_voice = False
            print(f"[VOICE SERVICE] ❌ Error processing recorded audio: {e}")
            logger.error(f"Error processing recorded audio: {e}")
            self.voice_input_error.emit(str(e))

    def _connect_tts_signals(self, service):
        """Connect (or re-bind) TTS backend signals to VoiceService."""
        if service is None:
            return
        try:
            service.tts_started.connect(self._on_tts_started)
            service.tts_finished.connect(self._on_tts_finished)
            service.tts_error.connect(self._on_tts_error)
            if hasattr(service, "audio_level_changed"):
                service.audio_level_changed.connect(self.audio_level_changed.emit)
            if hasattr(service, "eq_bars_changed"):
                service.eq_bars_changed.connect(self.eq_bars_changed.emit)
        except Exception as e:
            logger.debug(f"TTS signal connect note: {e}")

    def _ensure_openvoice(self):
        if self.openvoice_tts_service is None:
            from .tts.openvoice_tts_service import OpenVoiceTTSService
            self.openvoice_tts_service = OpenVoiceTTSService.get_instance()
            self._connect_tts_signals(self.openvoice_tts_service)
        return self.openvoice_tts_service

    def _apply_tts_backend(self, api_name: str):
        """Select active TTS backend from settings."""
        clean = (api_name or "Coqui TTS").replace(" (Offline)", "").strip()
        if clean == "OpenVoice":
            ov = self._ensure_openvoice()
            style = (
                self.voice_settings.get("openvoice_emotion", "dynamic") or "dynamic"
            ).strip().lower()
            # "dynamic" is resolved per utterance in speak_text
            if style != "dynamic" and hasattr(ov, "set_style"):
                ov.set_style(style)
            speed = self.voice_settings.get("voice_speed", 1.0)
            if hasattr(ov, "set_speed"):
                ov.set_speed(speed)
            self.tts_service = ov
            logger.info("Active TTS backend: OpenVoice", print_to_terminal=True)
        else:
            self.tts_service = self.coqui_tts_service
            logger.info("Active TTS backend: Coqui TTS", print_to_terminal=True)

    def speak_text(self, text: str):
        """Speak text using TTS"""
        try:
            if not text or not text.strip():
                logger.warning("Empty text provided to speak_text")
                return

            self._apply_tts_backend(self.voice_settings.get("tts_api", "Coqui TTS"))

            if not self.tts_service:
                logger.error("TTS service not available")
                self.tts_error.emit("TTS service not available")
                return

            # OpenVoice: fixed style or dynamic per-sentence emotion
            if self.voice_settings.get("tts_api") == "OpenVoice":
                style_setting = (
                    self.voice_settings.get("openvoice_emotion", "dynamic") or "dynamic"
                ).strip().lower()
                # Keep one speaker identity across emotion styles
                if hasattr(self.tts_service, "set_voice_lock"):
                    self.tts_service.set_voice_lock(
                        bool(self.voice_settings.get("openvoice_voice_lock", True))
                    )
                if hasattr(self.tts_service, "set_voice_gender"):
                    self.tts_service.set_voice_gender(
                        self.voice_settings.get("openvoice_voice_gender", "male")
                    )
                if style_setting == "dynamic":
                    from .tts.emotion_style import plan_styles

                    tone, p_style = self._personality_tone_hint()
                    segments = plan_styles(
                        text,
                        fallback="default",
                        personality_tone=tone,
                        personality_style=p_style,
                    )
                    styles_used = " → ".join(s for s, _ in segments)
                    logger.info(
                        f"[OpenVoice] Dynamic emotion plan "
                        f"({len(segments)} segments): {styles_used}",
                        print_to_terminal=True,
                    )
                    self.tts_service.speak_text(
                        text, use_streaming=False, segments=segments
                    )
                    return

                if hasattr(self.tts_service, "set_style"):
                    self.tts_service.set_style(style_setting)

            logger.debug(f"Speaking text: {text[:50]}...")
            # Use non-streaming mode for better compatibility
            self.tts_service.speak_text(text, use_streaming=False)

        except Exception as e:
            logger.error(f"Error in speak_text: {e}")
            self.tts_error.emit(f"TTS failed: {str(e)}")

    def _personality_tone_hint(self):
        """Best-effort tone/style from the active personality (for TTS bias)."""
        tone = self.voice_settings.get("personality_tone")
        style = self.voice_settings.get("personality_style")
        if tone or style:
            return tone, style
        try:
            ps = getattr(self, "personality_service", None)
            if ps is None:
                return None, None
            data = (
                ps.get_current_personality()
                if hasattr(ps, "get_current_personality")
                else None
            )
            if not data:
                return None, None
            traits = data.get("traits") or {}
            return traits.get("tone"), traits.get("style")
        except Exception:
            return None, None

    def set_personality_service(self, personality_service):
        """Optional hook so TTS can bias emotion from the active personality."""
        self.personality_service = personality_service

    def stop_tts(self):
        """Stop TTS playback"""
        try:
            if self.tts_service:
                self.tts_service.stop_playback()
        except Exception as e:
            logger.error(f"Error stopping TTS: {e}")

    def set_continuous_voice_mode(self, enabled: bool):
        """Set continuous voice mode"""
        self.continuous_voice_mode = enabled
        logger.debug(f"Continuous voice mode: {'enabled' if enabled else 'disabled'}")

    def update_settings(self, settings: dict):
        """Update voice settings"""
        self.voice_settings.update(settings)
        self._apply_tts_backend(self.voice_settings.get("tts_api", "Coqui TTS"))
        self._apply_recording_settings()
        logger.debug(f"Updated voice settings: {settings}")

    def _apply_recording_settings(self):
        """Push silence / timeout settings into RecordingService."""
        if not self.recording_service:
            return
        try:
            self.recording_service.set_speech_detection_parameters(
                silence_duration=float(
                    self.voice_settings.get("silence_duration", 2.0)
                ),
                silence_threshold=float(
                    self.voice_settings.get("silence_threshold", 0.005)
                ),
                min_speech_duration=0.5,
                recording_timeout=float(
                    self.voice_settings.get("recording_timeout", 30.0)
                ),
                mic_sensitivity=float(
                    self.voice_settings.get("mic_sensitivity", 1.0)
                ),
            )
        except Exception as e:
            logger.error(f"Failed to apply recording settings: {e}")

    def get_settings(self) -> dict:
        """Get current voice settings"""
        return self.voice_settings.copy()

    def get_silence_threshold(self) -> float:
        """Get silence threshold for audio level detection"""
        return self.voice_settings.get("silence_threshold", 0.005)

    def is_continuous_voice_mode(self) -> bool:
        """Check if continuous voice mode is enabled"""
        return self.continuous_voice_mode

    def cleanup(self):
        """Cleanup resources"""
        try:
            if self.recording_service:
                self.recording_service.cleanup()
            if self.tts_service:
                self.tts_service.cleanup()
            logger.info("Voice service cleanup completed")
        except Exception as e:
            logger.error(f"Error during voice service cleanup: {e}")

    # Signal handlers
    def _on_recording_started(self):
        """Handle recording started"""
        self.is_recording = True
        self.recording_started.emit()

    def _on_recording_stopped(self):
        """Handle recording stopped (manual or auto)."""
        self.is_recording = False
        # Backup STT path if auto-stop handler missed the take
        if self.recording_service:
            self._process_recorded_audio(
                getattr(self.recording_service, "audio_file", None),
                bool(getattr(self.recording_service, "speech_detected", False)),
            )
        self.recording_stopped.emit()

    def _on_recording_error(self, error: str):
        """Handle recording error"""
        self.is_recording = False
        self.recording_error.emit(error)

    def _on_recording_take_ready(self, audio_file_path: str, speech_detected: bool):
        """Preferred auto-stop handoff: path + speech flag from recording thread."""
        print(
            f"[VOICE SERVICE] 📦 Take ready: path={audio_file_path!r} "
            f"speech={speech_detected}"
        )
        self.is_recording = False
        if audio_file_path:
            self._process_recorded_audio(audio_file_path, bool(speech_detected))

    def _on_recording_auto_stopped(self):
        """Handle automatic recording stop (silence / timeout) — backup path."""
        print("[VOICE SERVICE] 🔇 Recording auto-stopped signal received")
        logger.debug("Recording auto-stopped signal received")
        self.is_recording = False

        if not self.recording_service:
            print("[VOICE SERVICE] ⚠️ Recording service not available")
            return

        audio_file_path = getattr(self.recording_service, "audio_file", None)
        speech_detected = bool(
            getattr(self.recording_service, "speech_detected", False)
        )
        print(f"[VOICE SERVICE] 📁 Audio file path: {audio_file_path}")
        print(f"[VOICE SERVICE] 🎤 Speech detected: {speech_detected}")
        self._process_recorded_audio(audio_file_path, speech_detected)

    def _on_stt_text_received(self, text: str):
        """Handle STT text received (return path and/or text_received signal)."""
        try:
            cleaned_text = (text or "").strip()
            # Dedup: return-value path + queued signal can both arrive
            if (
                cleaned_text
                and cleaned_text == self._last_emitted_voice_text
                and self.is_processing_voice is False
            ):
                print(
                    f"[VOICE SERVICE] ⏭️ Duplicate STT text ignored: '{cleaned_text}'"
                )
                return

            print(f"\n🎤 VOICE SERVICE: STT result received: '{cleaned_text}'\n")
            logger.info(
                f"STT result received in voice service: '{cleaned_text}'",
                print_to_terminal=True,
            )
            self.is_processing_voice = False
            self.voice_processing_finished.emit()

            if cleaned_text and len(cleaned_text) >= 2:
                self._last_emitted_voice_text = cleaned_text
                print(f"\n✅ VOICE INPUT PROCESSED: '{cleaned_text}'\n")
                logger.info(
                    f"Voice input received: '{cleaned_text}'",
                    print_to_terminal=True,
                )
                self.voice_input_received.emit(cleaned_text)
            else:
                print(
                    f"[VOICE INFO] STT result was empty or too short: '{text}'"
                )
                logger.info(
                    "STT result was empty or too short", print_to_terminal=True
                )

        except Exception as e:
            print(f"[VOICE ERROR] Error in _on_stt_text_received: {e}")
            logger.error(f"Error in _on_stt_text_received: {e}")

    def _on_stt_error(self, error: str):
        """Handle STT error"""
        self.is_processing_voice = False
        self.voice_processing_finished.emit()
        self.voice_input_error.emit(error)

    def _on_tts_started(self):
        """Handle TTS started"""
        self.is_playing_tts = True
        self.tts_started.emit()

    def _on_tts_finished(self):
        """Handle TTS finished"""
        self.is_playing_tts = False
        self.tts_finished.emit()

    def _on_tts_error(self, error: str):
        """Handle TTS error"""
        self.is_playing_tts = False
        self.tts_error.emit(error)

    def _on_audio_level_changed(self, audio_level: float):
        """Handle audio level changes"""
        self.audio_level_changed.emit(audio_level) 