"""
OpenVoice V1 TTS — local emotional styles via BaseSpeakerTTS.

Emotion/style is controlled by the `speaker` argument on the EN base model
(default, friendly, cheerful, excited, sad, angry, terrified, shouting,
whispering). Tone-color cloning is optional and not required for styles.
"""

from __future__ import annotations

import os
import tempfile
import traceback
import zipfile
from typing import List, Optional
from urllib.request import urlretrieve

from pyside_chat.core.shared_imports.pyside_imports import *
from pyside_chat.core.shared_imports.shared_imports import *

logger = CustomLogger.get_logger(__name__)

OPENVOICE_STYLES = [
    "default",
    "friendly",
    "cheerful",
    "excited",
    "sad",
    "angry",
    "terrified",
    "shouting",
    "whispering",
]

# V1 checkpoint bundle (EN base speakers + converter).
# Official MyShell S3 often 404s; try mirrors in order.
CHECKPOINT_ZIP_URLS = [
    "https://huggingface.co/camenduru/OpenVoice/resolve/main/checkpoints_1226.zip",
    "https://myshell-public-repo-host.s3.amazonaws.com/openvoice/checkpoints_1226.zip",
]


class OpenVoiceTTSService(QObject):
    """Local OpenVoice V1 TTS with emotion/style control."""

    _instance = None
    _initialized = False

    tts_started = Signal()
    tts_finished = Signal()
    tts_error = Signal(str)
    audio_level_changed = Signal(float)
    eq_bars_changed = Signal(list)
    model_loaded = Signal(str)
    status_changed = Signal(str)

    @staticmethod
    def get_instance():
        if OpenVoiceTTSService._instance is None:
            OpenVoiceTTSService._instance = OpenVoiceTTSService()
        return OpenVoiceTTSService._instance

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        super().__init__()
        self._initialized = True

        self.available = False
        self._models_ready = False
        self._tts_in_progress = False
        self.speech_speed = 1.0
        self.current_style = "cheerful"
        self.language = "English"

        self.base_speaker_tts = None
        self.tone_converter = None
        self._se_default = None  # source SE for style=default
        self._se_style = None    # source SE for emotional styles
        self._se_target = None   # locked identity SE (consistent voice)
        self._se_male = None     # cached male identity SE
        self.voice_lock = True   # convert all styles to one tone color
        self.voice_gender = "male"  # "female" | "male"
        self.device = "cpu"
        self.media_player = None
        self.audio_output = None
        self.current_audio_file = None

        self.checkpoint_root = os.path.join(
            os.getcwd(), "models", "openvoice", "checkpoints"
        )
        self.en_ckpt = os.path.join(self.checkpoint_root, "base_speakers", "EN")
        self.converter_ckpt = os.path.join(self.checkpoint_root, "converter")
        self._voice_dir = os.path.join(os.getcwd(), "models", "openvoice")
        self._male_se_path = os.path.join(self._voice_dir, "male_se.pth")
        self._male_ref_wav = os.path.join(self._voice_dir, "male_reference.wav")

        self._probe_availability()

    def _probe_availability(self):
        try:
            import openvoice  # noqa: F401
            self.available = True
            logger.info("OpenVoice package import OK", print_to_terminal=True)
        except Exception as e:
            self.available = False
            logger.warning(
                f"OpenVoice not installed ({e}). Install with:\n"
                f"  pip install git+https://github.com/myshell-ai/OpenVoice.git --no-deps\n"
                f"  pip install eng_to_ipa inflect unidecode pypinyin cn2an langid wavmark",
                print_to_terminal=True,
            )

    def is_available(self) -> bool:
        return self.available

    def is_initialized(self) -> bool:
        return self.available

    def is_ready(self) -> bool:
        return self.available and self._models_ready and self.base_speaker_tts is not None

    def get_styles(self) -> List[str]:
        return list(OPENVOICE_STYLES)

    def set_style(self, style: str):
        style = (style or "default").strip().lower()
        if style not in OPENVOICE_STYLES:
            logger.warning(f"Unknown OpenVoice style '{style}', using default")
            style = "default"
        self.current_style = style
        logger.info(f"OpenVoice style set to: {style}", print_to_terminal=True)

    def set_speed(self, speed: float):
        self.speech_speed = max(0.5, min(2.0, float(speed)))

    def set_voice_lock(self, enabled: bool):
        """When True, tone-color-convert every style to one consistent voice."""
        self.voice_lock = bool(enabled)
        print(f"[OpenVoice] Voice lock={'ON' if self.voice_lock else 'OFF'}")

    def set_voice_gender(self, gender: str) -> bool:
        """Switch locked identity between female (default SE) and male (cached SE)."""
        gender = (gender or "male").strip().lower()
        if gender not in ("female", "male"):
            gender = "male"
        self.voice_gender = gender
        if not self._models_ready:
            # Applied after ensure_ready / _load_models
            print(f"[OpenVoice] Voice gender queued: {gender}")
            return True
        ok = self._apply_voice_gender()
        print(f"[OpenVoice] Voice gender={self.voice_gender} ok={ok}")
        return ok

    def ensure_ready(self) -> bool:
        """Download checkpoints if needed and load EN base speaker."""
        if self.is_ready():
            return True
        if not self.available:
            self._probe_availability()
            if not self.available:
                self.tts_error.emit(
                    "OpenVoice is not installed. "
                    "Run: pip install git+https://github.com/myshell-ai/OpenVoice.git --no-deps"
                )
                return False
        try:
            self.status_changed.emit("Downloading OpenVoice checkpoints…")
            if not self._ensure_checkpoints():
                return False
            self.status_changed.emit("Loading OpenVoice model…")
            self._load_models()
            self.status_changed.emit("Ready")
            self.model_loaded.emit("OpenVoice EN")
            return True
        except Exception as e:
            logger.error(f"OpenVoice ensure_ready failed: {e}", print_to_terminal=True)
            logger.error(traceback.format_exc())
            self.tts_error.emit(f"OpenVoice failed to load: {e}")
            self.status_changed.emit("Error")
            return False

    def _download_checkpoint_zip(self, zip_path: str) -> None:
        """Download checkpoints zip, trying each mirror until one succeeds."""
        last_err = None
        for url in CHECKPOINT_ZIP_URLS:
            try:
                print(f"[OpenVoice] Downloading checkpoints from {url}")
                logger.info(
                    f"Downloading OpenVoice V1 checkpoints from {url}…",
                    print_to_terminal=True,
                )
                self.status_changed.emit("Downloading OpenVoice checkpoints…")

                def _progress(block_num, block_size, total_size):
                    if total_size <= 0:
                        return
                    downloaded = block_num * block_size
                    pct = min(100, int(downloaded * 100 / total_size))
                    if block_num % 50 == 0 or pct >= 100:
                        mb = downloaded / (1024 * 1024)
                        total_mb = total_size / (1024 * 1024)
                        msg = (
                            f"Downloading OpenVoice… {pct}% "
                            f"({mb:.0f}/{total_mb:.0f} MB)"
                        )
                        print(f"[OpenVoice] {msg}")
                        try:
                            self.status_changed.emit(msg)
                        except Exception:
                            pass

                # Remove partial file from a previous failed attempt
                if os.path.exists(zip_path):
                    try:
                        os.remove(zip_path)
                    except OSError:
                        pass
                urlretrieve(url, zip_path, reporthook=_progress)
                # Basic sanity: zip should be ~400MB
                size = os.path.getsize(zip_path) if os.path.exists(zip_path) else 0
                if size < 1_000_000:
                    raise RuntimeError(
                        f"Downloaded file too small ({size} bytes) from {url}"
                    )
                print(f"[OpenVoice] Download complete ({size / (1024 * 1024):.0f} MB)")
                return
            except Exception as e:
                last_err = e
                print(f"[OpenVoice] Mirror failed: {url} → {e}")
                logger.warning(f"OpenVoice mirror failed ({url}): {e}")
                continue
        raise RuntimeError(
            f"All OpenVoice checkpoint mirrors failed. Last error: {last_err}"
        )

    def _ensure_checkpoints(self) -> bool:
        config_path = os.path.join(self.en_ckpt, "config.json")
        ckpt_path = os.path.join(self.en_ckpt, "checkpoint.pth")
        if os.path.exists(config_path) and os.path.exists(ckpt_path):
            return True

        os.makedirs(os.path.dirname(self.checkpoint_root), exist_ok=True)
        zip_path = os.path.join(
            os.path.dirname(self.checkpoint_root), "checkpoints_1226.zip"
        )
        try:
            need_download = True
            if os.path.exists(zip_path):
                try:
                    size = os.path.getsize(zip_path)
                    # Reject tiny/corrupt leftovers from the 404 HTML error page
                    if size > 50_000_000:
                        with zipfile.ZipFile(zip_path, "r") as zf:
                            zf.testzip()
                        need_download = False
                        print(
                            f"[OpenVoice] Using existing zip "
                            f"({size / (1024 * 1024):.0f} MB)"
                        )
                    else:
                        print(
                            f"[OpenVoice] Removing incomplete zip "
                            f"({size} bytes)"
                        )
                        os.remove(zip_path)
                except Exception as e:
                    print(f"[OpenVoice] Existing zip unusable ({e}), re-downloading")
                    try:
                        os.remove(zip_path)
                    except OSError:
                        pass

            if need_download:
                self._download_checkpoint_zip(zip_path)

            extract_parent = os.path.dirname(self.checkpoint_root)
            print(f"[OpenVoice] Extracting checkpoints to {extract_parent}")
            self.status_changed.emit("Extracting OpenVoice checkpoints…")
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(extract_parent)

            # Zip may extract to checkpoints/ or checkpoints_1226/
            if not os.path.exists(config_path):
                for name in os.listdir(extract_parent):
                    candidate = os.path.join(extract_parent, name)
                    en = os.path.join(candidate, "base_speakers", "EN", "config.json")
                    if os.path.isfile(en):
                        # Normalize to models/openvoice/checkpoints
                        if os.path.abspath(candidate) != os.path.abspath(
                            self.checkpoint_root
                        ):
                            if os.path.exists(self.checkpoint_root):
                                import shutil

                                shutil.rmtree(self.checkpoint_root, ignore_errors=True)
                            os.rename(candidate, self.checkpoint_root)
                        break

            if not (os.path.exists(config_path) and os.path.exists(ckpt_path)):
                raise FileNotFoundError(
                    f"OpenVoice EN checkpoint missing after extract: {self.en_ckpt}"
                )
            print(f"[OpenVoice] ✅ Checkpoints ready at {self.en_ckpt}")
            return True
        except Exception as e:
            logger.error(f"Checkpoint setup failed: {e}", print_to_terminal=True)
            self.tts_error.emit(f"OpenVoice checkpoint download failed: {e}")
            return False

    def _resolve_device(self) -> str:
        """Prefer CUDA when a GPU build of PyTorch is installed."""
        import torch

        if torch.cuda.is_available():
            name = torch.cuda.get_device_name(0)
            print(f"[OpenVoice] CUDA available — using cuda:0 ({name})")
            return "cuda:0"
        # Helpful diagnostics when stuck on CPU
        build = getattr(torch.version, "cuda", None)
        print(
            f"[OpenVoice] CUDA not available (torch={torch.__version__}, "
            f"torch.version.cuda={build}) — using cpu. "
            f"Install a CUDA wheel, e.g. "
            f"pip install torch torchvision torchaudio "
            f"--index-url https://download.pytorch.org/whl/cu124"
        )
        return "cpu"

    def _load_models(self):
        import torch
        from openvoice.api import BaseSpeakerTTS, ToneColorConverter

        self.device = self._resolve_device()
        config = os.path.join(self.en_ckpt, "config.json")
        ckpt = os.path.join(self.en_ckpt, "checkpoint.pth")

        tts = BaseSpeakerTTS(config, device=self.device)
        tts.load_ckpt(ckpt)
        self.base_speaker_tts = tts

        # Tone-color lock: emotional styles keep prosody, one speaker identity
        try:
            conv_cfg = os.path.join(self.converter_ckpt, "config.json")
            conv_ckpt = os.path.join(self.converter_ckpt, "checkpoint.pth")
            if os.path.exists(conv_cfg) and os.path.exists(conv_ckpt):
                converter = ToneColorConverter(conv_cfg, device=self.device)
                converter.load_ckpt(conv_ckpt)
                # Skip watermark model (saves VRAM / avoids extra download)
                converter.watermark_model = None
                self.tone_converter = converter

                se_default = os.path.join(self.en_ckpt, "en_default_se.pth")
                se_style = os.path.join(self.en_ckpt, "en_style_se.pth")
                if os.path.exists(se_default):
                    self._se_default = torch.load(
                        se_default, map_location=self.device, weights_only=False
                    ).to(self.device)
                    self._se_target = self._se_default
                if os.path.exists(se_style):
                    self._se_style = torch.load(
                        se_style, map_location=self.device, weights_only=False
                    ).to(self.device)
                print(
                    f"[OpenVoice] Tone-color converter ready "
                    f"(voice lock={'ON' if self.voice_lock else 'OFF'})"
                )
            else:
                print("[OpenVoice] Converter checkpoints missing — voice lock disabled")
        except Exception as e:
            self.tone_converter = None
            print(f"[OpenVoice] Tone-color converter not loaded: {e}")
            logger.warning(f"OpenVoice converter unavailable: {e}")

        self._models_ready = True
        self._apply_voice_gender()
        logger.info(
            f"OpenVoice EN base speaker loaded on {self.device} "
            f"(gender={self.voice_gender})",
            print_to_terminal=True,
        )

    def _apply_voice_gender(self) -> bool:
        """Point `_se_target` at female default SE or cached male SE."""
        import torch

        if self.voice_gender == "male":
            if self._se_male is None:
                self._se_male = self._ensure_male_se()
            if self._se_male is not None:
                self._se_target = self._se_male
                self.voice_lock = True
                return True
            print("[OpenVoice] Male SE unavailable — falling back to female")
            self.voice_gender = "female"

        if self._se_default is not None:
            self._se_target = self._se_default
            return True
        return False

    def _ensure_male_se(self):
        """Load or build a male speaker embedding for tone-color lock."""
        import torch

        os.makedirs(self._voice_dir, exist_ok=True)
        if os.path.exists(self._male_se_path):
            try:
                se = torch.load(
                    self._male_se_path, map_location=self.device, weights_only=False
                )
                print(f"[OpenVoice] Loaded cached male SE: {self._male_se_path}")
                return se.to(self.device)
            except Exception as e:
                print(f"[OpenVoice] Failed to load male SE cache: {e}")

        if self.tone_converter is None:
            print("[OpenVoice] Need tone converter to build male SE")
            return None

        # Build a short male reference clip (Coqui VCTK male speaker), then extract SE
        if not os.path.exists(self._male_ref_wav):
            if not self._synthesize_male_reference(self._male_ref_wav):
                return None

        try:
            self.status_changed.emit("Building male OpenVoice identity…")
            se = self.tone_converter.extract_se(
                self._male_ref_wav, se_save_path=self._male_se_path
            )
            print(f"[OpenVoice] ✅ Male SE created at {self._male_se_path}")
            return se.to(self.device) if hasattr(se, "to") else se
        except Exception as e:
            print(f"[OpenVoice] Male SE extract failed: {e}")
            logger.error(f"Male SE extract failed: {e}")
            return None

    def _synthesize_male_reference(self, out_wav: str) -> bool:
        """Generate a few seconds of male speech via Coqui VITS (VCTK)."""
        try:
            print("[OpenVoice] Generating male reference via Coqui VCTK…")
            self.status_changed.emit("Generating male voice reference…")
            from TTS.api import TTS

            # p226 is a standard adult male speaker in VCTK
            model = "tts_models/en/vctk/vits"
            tts = TTS(model_name=model, progress_bar=False)
            device = "cuda" if "cuda" in (self.device or "") else "cpu"
            try:
                tts.to(device)
            except Exception:
                pass
            text = (
                "Hello. This is a short reference sample for a clear male voice. "
                "It will be used only to lock tone color across emotions."
            )
            # Try common male speaker ids
            for speaker in ("p226", "p228", "p229", "p230", "ED"):
                try:
                    tts.tts_to_file(
                        text=text,
                        file_path=out_wav,
                        speaker=speaker,
                    )
                    if os.path.exists(out_wav) and os.path.getsize(out_wav) > 1000:
                        print(
                            f"[OpenVoice] Male reference WAV ready "
                            f"(speaker={speaker}): {out_wav}"
                        )
                        return True
                except Exception as e:
                    print(f"[OpenVoice] Male ref speaker {speaker} failed: {e}")
                    continue
            print("[OpenVoice] Could not synthesize male reference with Coqui")
            return False
        except Exception as e:
            print(f"[OpenVoice] Male reference generation failed: {e}")
            logger.error(f"Male reference generation failed: {e}")
            return False

    def speak_text(self, text: str, use_streaming: bool = False, segments=None):
        """Synthesize and play. Optional ``segments`` = [(style, text), ...]."""
        del use_streaming  # OpenVoice path is file-based for now
        if (not text or not text.strip()) and not segments:
            return
        if self._tts_in_progress:
            logger.warning("OpenVoice TTS already in progress")
            return

        self._tts_in_progress = True
        try:
            if not self.ensure_ready():
                return
            # Re-apply gender in case settings changed after first load
            self._apply_voice_gender()

            self.tts_started.emit()
            if segments:
                audio_path = self._synthesize_segments(segments)
                play_text = " ".join(t for _, t in segments)
            else:
                audio_path = self._synthesize(text.strip(), style=self.current_style)
                play_text = text
            if not audio_path:
                self.tts_error.emit("OpenVoice failed to generate audio")
                self.tts_finished.emit()
                return
            self._play_audio(audio_path, play_text)
        except Exception as e:
            logger.error(f"OpenVoice speak_text error: {e}", print_to_terminal=True)
            self.tts_error.emit(str(e))
            self.tts_finished.emit()
        finally:
            QTimer.singleShot(100, lambda: setattr(self, "_tts_in_progress", False))

    def _synthesize(self, text: str, style: Optional[str] = None) -> Optional[str]:
        out_dir = os.path.join(os.getcwd(), "User_history", "audio")
        os.makedirs(out_dir, exist_ok=True)
        import datetime

        style = (style or self.current_style or "default").strip().lower()
        if style not in OPENVOICE_STYLES:
            style = "default"

        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        out_path = os.path.join(out_dir, f"openvoice_{style}_{stamp}.wav")

        print(
            f"[OpenVoice] Synthesizing style={style} speed={self.speech_speed} "
            f"device={self.device} voice_lock={self.voice_lock}"
        )
        raw_path = out_path
        if self.voice_lock and self.tone_converter is not None and self._se_target is not None:
            # Synthesize to a temp file, then convert to locked identity
            raw_path = out_path.replace(".wav", f"_raw_{style}.wav")

        self.base_speaker_tts.tts(
            text,
            raw_path,
            speaker=style,
            language=self.language,
            speed=self.speech_speed,
        )
        if not os.path.exists(raw_path):
            return None

        if (
            self.voice_lock
            and self.tone_converter is not None
            and self._se_target is not None
            and raw_path != out_path
        ):
            try:
                # Never use "tensor or tensor" — PyTorch rejects bool(Tensor)
                if style == "default" and self._se_default is not None:
                    src_se = self._se_default
                elif self._se_style is not None:
                    src_se = self._se_style
                else:
                    src_se = self._se_default
                if src_se is None or self._se_target is None:
                    return raw_path
                self.tone_converter.convert(
                    audio_src_path=raw_path,
                    src_se=src_se,
                    tgt_se=self._se_target,
                    output_path=out_path,
                    tau=0.35,
                    message="OV",
                )
                try:
                    os.remove(raw_path)
                except OSError:
                    pass
                if os.path.exists(out_path):
                    return out_path
            except Exception as e:
                print(f"[OpenVoice] Voice-lock convert failed ({e}); using raw style audio")
                logger.warning(f"OpenVoice convert failed: {e}")
                return raw_path

        return raw_path

    def _synthesize_segments(self, segments) -> Optional[str]:
        """Synthesize each (style, text) segment and concatenate to one WAV."""
        import datetime
        import wave

        paths = []
        for style, sentence in segments:
            if not sentence or not sentence.strip():
                continue
            path = self._synthesize(sentence.strip(), style=style)
            if path:
                paths.append(path)
                logger.info(
                    f"[OpenVoice] dynamic segment style={style}: {sentence[:60]}…",
                    print_to_terminal=True,
                )

        if not paths:
            return None
        if len(paths) == 1:
            return paths[0]

        out_dir = os.path.join(os.getcwd(), "User_history", "audio")
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(out_dir, f"openvoice_dynamic_{stamp}.wav")

        try:
            from pydub import AudioSegment

            combined = AudioSegment.empty()
            for path in paths:
                combined += AudioSegment.from_wav(path)
                combined += AudioSegment.silent(duration=120)
            combined.export(out_path, format="wav")
            return out_path
        except Exception:
            # Fallback: raw wave concat (same format assumed)
            with wave.open(paths[0], "rb") as first:
                params = first.getparams()
                frames = [first.readframes(first.getnframes())]
            for path in paths[1:]:
                with wave.open(path, "rb") as w:
                    frames.append(w.readframes(w.getnframes()))
            with wave.open(out_path, "wb") as out:
                out.setparams(params)
                for chunk in frames:
                    out.writeframes(chunk)
            return out_path

    def _play_audio(self, audio_file: str, text: str):
        try:
            if not self.media_player:
                self.media_player = QMediaPlayer()
                self.audio_output = QAudioOutput()
                self.media_player.setAudioOutput(self.audio_output)
                self.media_player.mediaStatusChanged.connect(
                    self._on_media_status_changed
                )

            self.audio_output.setVolume(0.9)
            self.current_audio_file = audio_file
            self.media_player.setSource(QUrl.fromLocalFile(audio_file))
            self.media_player.play()

            word_count = max(1, len(text.split()))
            estimated = max(0.8, word_count * (0.28 / self.speech_speed))
            QTimer.singleShot(
                int(estimated * 1000) + 4000,
                lambda: self._cleanup_audio_file(audio_file),
            )
        except Exception as e:
            logger.error(f"OpenVoice playback failed: {e}")
            self.tts_error.emit(str(e))
            self.tts_finished.emit()

    def _on_media_status_changed(self, status):
        try:
            if status == QMediaPlayer.MediaStatus.EndOfMedia:
                self.tts_finished.emit()
        except Exception:
            self.tts_finished.emit()

    def stop_playback(self):
        try:
            if self.media_player:
                self.media_player.stop()
            self.tts_finished.emit()
        except Exception as e:
            logger.error(f"OpenVoice stop_playback error: {e}")

    def _cleanup_audio_file(self, path: str):
        try:
            if path and os.path.exists(path) and path == self.current_audio_file:
                # Keep recent files for debugging; only clear handle
                self.current_audio_file = None
        except Exception:
            pass

    def cleanup(self):
        try:
            self.stop_playback()
            self.base_speaker_tts = None
            self._models_ready = False
        except Exception as e:
            logger.error(f"OpenVoice cleanup error: {e}")
