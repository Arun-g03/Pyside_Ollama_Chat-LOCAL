from pyside_chat.core.shared_imports.pyside_imports import *
import threading
import time
import wave
from typing import Optional

# Shared imports
from pyside_chat.core.shared_imports.shared_imports import *

from pyside_chat.core.shared_imports.audio_imports import *
from pyside_chat.core.utils import log_thread_info
logger = CustomLogger.get_logger(__name__)


class RecordingService(QObject):
    """Audio recording service for capturing voice input"""
    # Signals
    recording_started = Signal()
    recording_stopped = Signal()
    recording_error = Signal(str)
    audio_level_changed = Signal(float)  # Emitted when audio level changes
    # Emitted when recording stops due to silence detection
    recording_auto_stopped = Signal()
    # Emitted with (audio_path, speech_detected) after auto-save — preferred
    # handoff so STT does not depend on shared mutable state timing.
    recording_take_ready = Signal(str, bool)
    eq_bars_changed = Signal(list)  # NEW: Emit EQ bar array for visualization

    def __init__(self):
        super().__init__()
        self.is_recording = False
        self.recording_thread = None
        self.audio_file = None
        self.audio = None
        self.frames = []
        self.stream = None
        self.speech_detected = False  # Track if speech was detected
        self.silence_threshold = 0.005  # Below this = silence after speech starts
        self.silence_duration = 2.0
        self.recording_timeout = 30.0  # Hard max recording length (seconds)
        self.silence_timer = None
        self.last_audio_level = 0.0
        # Gain applied to RMS level for speech / silence detection (UI "Mic Sensitivity")
        self.mic_sensitivity = 1.0

        # Speech must exceed this to count as "started"
        # Keep this at/above silence_threshold so ambient hiss cannot
        # cancel an in-progress silence window (was 0.001 vs 0.005).
        self.speech_detection_threshold = 0.005
        # Minimum speech duration before considering it valid
        self.min_speech_duration = 0.5
        self.speech_start_time = None
        self.last_speech_time = None
        self.consecutive_silence_frames = 0
        # ~0.6s at 16kHz / 1024 (~64 frames/sec) — used with silence_duration
        self.max_consecutive_silence_frames = 40
        self._recording_started_at = None

        try:
            self.audio = pyaudio.PyAudio()
            self.available = self._check_availability()
        except Exception as e:
            logger.error(f"Failed to initialize PyAudio: {e}")
            self.available = False

    def __del__(self):
        try:
            self.cleanup()
        except:
            pass

    def _check_availability(self) -> bool:
        try:
            test_stream = self.audio.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=16000,
                input=True,
                frames_per_buffer=1024
            )
            test_stream.close()
            return True
        except Exception as e:
            logger.error(f"Recording service not available: {e}")
            return False

    def is_available(self) -> bool:
        return self.available

    def is_initialized(self) -> bool:
        """Check if Recording service is properly initialized"""
        return self.available and self.audio is not None

    def start_recording(self):
        log_thread_info("Starting recording service", logger)
        if self.is_recording:
            logger.warning("Recording already in progress")
            return
        try:
            print(f"[RECORDING] 🎤 Starting recording...")
            self.is_recording = True
            self.frames = []
            self.speech_detected = False  # Reset at start
            self.audio_file = None
            self.speech_start_time = None
            self.last_speech_time = None
            self.consecutive_silence_frames = 0
            now = time.time()
            self._recording_started_at = now
            # Idle / hard-timeout clock — reset whenever we hear speech
            self._last_activity_at = now
            self.recording_thread = threading.Thread(
                target=self._record_audio, name="RecordingThread")
            print(f"[RECORDING] 🧵 Starting recording thread...")
            self.recording_thread.start()
            print(f"[RECORDING] ✅ Recording thread started successfully")
            self.recording_started.emit()
            logger.debug("Audio recording started")
        except Exception as e:
            self.is_recording = False
            print(f"[RECORDING] ❌ Failed to start recording: {e}")
            logger.error(f"Failed to start recording: {e}")
            self.recording_error.emit(f"Failed to start recording: {str(e)}")

    def _record_audio(self):
        log_thread_info("Recording audio thread started", logger)
        try:
            print(f"[RECORDING] 🎙️ Opening audio stream...")
            self.stream = self.audio.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=16000,
                input=True,
                frames_per_buffer=1024
            )
            print(f"[RECORDING] ✅ Audio stream opened successfully")
            logger.debug("Recording audio with improved speech detection...")

            speech_started = False
            silence_start_time = None
            frame_count = 0

            print(f"[RECORDING] 🎤 Starting audio capture loop...")
            while self.is_recording:
                try:
                    data = self.stream.read(1024, exception_on_overflow=False)
                    self.frames.append(data)
                    audio_level = self._calculate_audio_level(data)
                    self.last_audio_level = audio_level
                    frame_count += 1
                    
                    # Debug first few frames to see if audio is being captured
                    if frame_count <= 5:
                        print(f"[RECORDING] 📊 Frame {frame_count}: audio_level={audio_level:.6f}, data_length={len(data)}")
                    elif frame_count == 10:
                        print(f"[RECORDING] 📊 Frame {frame_count}: audio_level={audio_level:.6f} (continuing...)")

                    # --- FFT-based EQ bar calculation ---
                    def calculate_eq_bars_pcm(audio_bytes, num_bars=24, sample_rate=16000):
                        import struct
                        samples = np.array(struct.unpack(
                            f'{len(audio_bytes)//2}h', audio_bytes), dtype=np.float32)
                        if len(samples) < 256:
                            return [0.0]*num_bars
                        # Normalize
                        samples = samples / 32768.0
                        fft = np.fft.rfft(samples, n=2048)
                        mag = np.abs(fft)
                        freqs = np.fft.rfftfreq(2048, 1/sample_rate)
                        band_edges = np.logspace(
                            np.log10(20), np.log10(sample_rate/2), num_bars+1)
                        bar_vals = []
                        for i in range(num_bars):
                            idx = np.where((freqs >= band_edges[i]) & (
                                freqs < band_edges[i+1]))[0]
                            if len(idx) > 0:
                                energy = float(np.sqrt(np.mean(mag[idx]**2)))
                                bar_vals.append(energy)
                            else:
                                bar_vals.append(0.0)
                        max_val = max(bar_vals) or 1.0
                        bar_vals = [0.1 + 0.9 * (v / max_val)
                                    for v in bar_vals]
                        return bar_vals
                    eq_bars = calculate_eq_bars_pcm(
                        data, num_bars=24, sample_rate=16000)
                    try:
                        self.eq_bars_changed.emit(eq_bars)
                    except Exception:
                        pass
                    # --- End FFT-based EQ bar calculation ---
                    try:
                        self.audio_level_changed.emit(audio_level)
                    except Exception:
                        pass

                    now = time.time()

                    # Speech / silence state machine
                    if not speech_started:
                        if audio_level >= self.speech_detection_threshold:
                            speech_started = True
                            self.speech_detected = True
                            self.speech_start_time = now
                            self.last_speech_time = now
                            self._last_activity_at = now
                            silence_start_time = None
                            self.consecutive_silence_frames = 0
                            print(
                                f"[RECORDING] 🎤 Speech detected "
                                f"(level={audio_level:.4f})"
                            )
                            logger.debug("Speech detected, starting recording")
                        elif frame_count % 100 == 0:
                            print(
                                f"[RECORDING] 🔍 Audio level: {audio_level:.6f} "
                                f"(need >= {self.speech_detection_threshold:.6f})"
                            )
                    else:
                        # Treat anything above silence floor as "still talking"
                        # so brief dips between words don't start the stop clock
                        if audio_level >= self.silence_threshold:
                            self.last_speech_time = now
                            self._last_activity_at = now
                            silence_start_time = None
                            self.consecutive_silence_frames = 0
                        else:
                            self.consecutive_silence_frames += 1
                            if silence_start_time is None:
                                silence_start_time = now

                            silence_duration = now - silence_start_time
                            speech_duration = now - self.speech_start_time

                            if frame_count % 100 == 0:
                                print(
                                    f"[RECORDING] 🔇 Silence "
                                    f"frames={self.consecutive_silence_frames}, "
                                    f"duration={silence_duration:.1f}s / "
                                    f"need {self.silence_duration:.1f}s"
                                )

                            if (
                                speech_duration >= self.min_speech_duration
                                and silence_duration >= self.silence_duration
                            ):
                                print(
                                    f"[RECORDING] 🔇 Auto-stop: "
                                    f"speech={speech_duration:.1f}s, "
                                    f"silence={silence_duration:.1f}s"
                                )
                                self._finalize_auto_stop(reason="silence")
                                break

                    # Idle timeout: clock resets on every speech frame so we
                    # never cut off mid-sentence. Absolute ceiling prevents hangs.
                    idle_for = now - getattr(
                        self, "_last_activity_at", self._recording_started_at or now
                    )
                    absolute_max = max(120.0, float(self.recording_timeout) * 4.0)
                    total_for = now - (self._recording_started_at or now)

                    if speech_started and idle_for >= self.recording_timeout:
                        # Only fires after sustained quiet (same idea as silence
                        # stop, but uses the Recording Timeout setting as a
                        # backstop if silence_duration is very long).
                        print(
                            f"[RECORDING] ⏱️ Idle timeout "
                            f"({idle_for:.1f}s since last speech, "
                            f"limit={self.recording_timeout:.0f}s) — stopping"
                        )
                        self._finalize_auto_stop(reason="idle_timeout")
                        break
                    if not speech_started and idle_for >= self.recording_timeout:
                        print(
                            f"[RECORDING] ⏱️ No speech within "
                            f"{self.recording_timeout:.0f}s — stopping"
                        )
                        self._finalize_auto_stop(reason="listen_timeout")
                        break
                    if total_for >= absolute_max:
                        print(
                            f"[RECORDING] ⏱️ Absolute max "
                            f"({absolute_max:.0f}s) — stopping"
                        )
                        self._finalize_auto_stop(reason="absolute_timeout")
                        break

                except Exception as e:
                    logger.error(f"Error reading audio data: {e}")
                    break
        except Exception as e:
            logger.error(f"Recording thread error: {e}")
            self.recording_error.emit(f"Recording error: {str(e)}")
        finally:
            if self.stream:
                try:
                    self.stream.stop_stream()
                    self.stream.close()
                except Exception:
                    pass
                self.stream = None

    def _finalize_auto_stop(self, reason: str = "silence"):
        """Save audio (if any) and notify listeners from the recording thread."""
        self.is_recording = False
        if self.frames and self.speech_detected:
            try:
                audio_folder = os.path.join(os.getcwd(), "User_history", "audio")
                os.makedirs(audio_folder, exist_ok=True)
                import datetime

                timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"voice_input_{timestamp}.wav"
                audio_file_path = os.path.join(audio_folder, filename)
                with wave.open(audio_file_path, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(self.audio.get_sample_size(pyaudio.paInt16))
                    wf.setframerate(16000)
                    wf.writeframes(b"".join(self.frames))
                self.audio_file = audio_file_path
                # Prevent stop_recording() from writing a duplicate WAV
                self.frames = []
                print(f"[RECORDING] 💾 Audio saved ({reason}): {self.audio_file}")
            except Exception as e:
                print(f"[RECORDING] ❌ Error saving audio file: {e}")
                logger.error(f"Error saving audio file: {e}")
        try:
            path = self.audio_file or ""
            speech = bool(self.speech_detected and path)
            print(
                f"[RECORDING] 📣 take_ready path={path!r} speech={speech}"
            )
            self.recording_take_ready.emit(path, speech)
            self.recording_auto_stopped.emit()
            # Keep UI state in sync (voice controls listen to recording_stopped)
            self.recording_stopped.emit()
        except Exception as e:
            print(f"[RECORDING] ❌ Error emitting stop signals: {e}")
            logger.error(f"Error emitting stop signals: {e}")

    def _calculate_audio_level(self, audio_data: bytes) -> float:
        try:
            import struct
            import math
            samples = struct.unpack(f'{len(audio_data)//2}h', audio_data)
            if samples:
                rms = math.sqrt(
                    sum(sample * sample for sample in samples) / len(samples))
                normalized_rms = rms / 32768.0
                # Apply mic sensitivity gain (clamped so UI meters stay 0..1)
                gain = float(getattr(self, "mic_sensitivity", 1.0) or 1.0)
                return min(1.0, max(0.0, normalized_rms * gain))
            return 0.0
        except Exception as e:
            logger.error(f"Error calculating audio level: {e}")
            return 0.0

    def audio_level_to_db(self, audio_level: float) -> float:
        try:
            import math
            if audio_level > 0:
                db = 20 * math.log10(audio_level)
                return max(-60, db)
            return -60.0
        except Exception as e:
            logger.error(f"Error converting to dB: {e}")
            return -60.0

    def get_current_audio_level(self) -> float:
        return self.last_audio_level

    def set_audio_gate_enabled(self, enabled: bool):
        if enabled:
            self.silence_threshold = 0.005
        else:
            self.silence_threshold = 0.0
        logger.debug(f"Audio gate {'enabled' if enabled else 'disabled'}")

    def set_speech_detection_parameters(
        self,
        silence_duration: float = 2.0,
        silence_threshold: float = 0.005,
        min_speech_duration: float = 0.5,
        recording_timeout: float = 30.0,
        speech_detection_threshold: float = None,
        mic_sensitivity: float = 1.0,
    ):
        """Configure speech detection parameters for better user experience"""
        self.silence_duration = max(0.5, float(silence_duration))
        self.silence_threshold = max(0.001, float(silence_threshold))
        # Speech start must be at least as high as silence floor, otherwise
        # ambient noise can cancel silence forever.
        if speech_detection_threshold is None:
            self.speech_detection_threshold = self.silence_threshold
        else:
            self.speech_detection_threshold = max(
                self.silence_threshold, float(speech_detection_threshold)
            )
        self.min_speech_duration = max(0.2, float(min_speech_duration))
        self.recording_timeout = max(3.0, float(recording_timeout))
        self.mic_sensitivity = max(0.5, min(3.0, float(mic_sensitivity)))
        # Derive frame count from duration (~64 frames/sec at 16k/1024)
        self.max_consecutive_silence_frames = max(
            20, int(self.silence_duration * 64 * 0.5)
        )
        logger.debug(
            f"Speech detection parameters updated: "
            f"silence_duration={self.silence_duration}s, "
            f"silence_threshold={self.silence_threshold}, "
            f"speech_detection_threshold={self.speech_detection_threshold}, "
            f"min_speech_duration={self.min_speech_duration}s, "
            f"recording_timeout={self.recording_timeout}s, "
            f"mic_sensitivity={self.mic_sensitivity}"
        )

    def get_speech_detection_parameters(self) -> dict:
        """Get current speech detection parameters"""
        return {
            'silence_duration': self.silence_duration,
            'silence_threshold': self.silence_threshold,
            'min_speech_duration': self.min_speech_duration,
            'speech_detection_threshold': self.speech_detection_threshold,
            'mic_sensitivity': self.mic_sensitivity,
            'recording_timeout': self.recording_timeout,
        }

    def cleanup(self):
        try:
            if self.audio:
                self.audio.terminate()
                self.audio = None
            logger.debug("PyAudio resources cleaned up")
        except Exception as e:
            logger.error(f"Error cleaning up PyAudio: {e}")

    def stop_recording(self) -> Optional[tuple]:
        # Already finalized by auto-stop — return that take
        if not self.is_recording and self.audio_file:
            print(
                f"[RECORDING] 📁 Returning auto-saved take: {self.audio_file}"
            )
            return (self.audio_file, bool(self.speech_detected))
        if not self.is_recording and not self.frames:
            logger.warning("No recording in progress")
            return None
        try:
            print(f"[RECORDING] 🔇 Stopping recording...")
            if self.is_recording:
                self.is_recording = False
                if self.recording_thread and self.recording_thread.is_alive():
                    self.recording_thread.join(timeout=2.0)
            if not self.frames:
                # Auto-stop may have saved and cleared frames while we joined
                if self.audio_file:
                    self.recording_stopped.emit()
                    return (self.audio_file, bool(self.speech_detected))
                print(f"[RECORDING] ⚠️ No audio frames recorded")
                logger.warning("No audio frames recorded")
                self.recording_stopped.emit()
                return None
            if not self.speech_detected:
                print(f"[RECORDING] 🔇 No speech detected, not saving audio file")
                logger.info("No speech detected, not saving audio file.")
                self.frames = []
                self.recording_stopped.emit()
                return (None, False)
            audio_folder = os.path.join(os.getcwd(), "User_history", "audio")
            os.makedirs(audio_folder, exist_ok=True)
            import datetime
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"voice_input_{timestamp}.wav"
            audio_file_path = os.path.join(audio_folder, filename)
            with wave.open(audio_file_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(self.audio.get_sample_size(pyaudio.paInt16))
                wf.setframerate(16000)
                wf.writeframes(b''.join(self.frames))
            self.audio_file = audio_file_path
            self.frames = []
            print(f"[RECORDING] 💾 Audio saved to: {self.audio_file}")
            print(f"[RECORDING] 🎤 Speech detected: {self.speech_detected}")
            logger.debug(f"Audio saved to: {self.audio_file}")
            self.recording_stopped.emit()
            return (self.audio_file, self.speech_detected)
        except Exception as e:
            if self.is_recording:
                self.is_recording = False
            print(f"[RECORDING] ❌ Error stopping recording: {e}")
            logger.error(f"Failed to stop recording: {e}")
            self.recording_error.emit(f"Failed to stop recording: {str(e)}")
            return None
