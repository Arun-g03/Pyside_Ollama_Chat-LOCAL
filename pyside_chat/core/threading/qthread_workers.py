# Shared imports
from pyside_chat.core.shared_imports.pyside_imports import *
from pyside_chat.core.shared_imports.shared_imports import *


"""
QThread-based workers for long-running, persistent tasks.

These workers are designed for tasks that need:
- Continuous operation
- Signal/slot communication
- Persistent thread lifecycle
- Complex state management
- Reusable configuration for persistent thread pools
"""

logger = CustomLogger.get_logger(__name__)


class StreamingWorker(QObject):
    """
    Base streaming worker for long-running operations with signal/slot communication.

    Use this for:
    - Real-time data streaming
    - Continuous monitoring
    - Persistent background tasks
    - Reusable workers for thread pools
    """

    # Signals for communication with main thread
    # chunk, model_name, msg_id, chunk_index
    chunk_received = Signal(str, str, str, int)
    progress_updated = Signal(str)  # Emitted for progress updates
    finished = Signal()  # Emitted when task completes
    error = Signal(str)  # Emitted when error occurs
    status_changed = Signal(str)  # Emitted for status changes
    # ToolPermissionRequest object — UI must resolve on main thread
    tool_permission_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False
        self._should_stop = False
        self._start_time = None
        self._request_count = 0
        self._thread_id = None
        self._configuration = {}

        logger.debug(f"[ID:TH001] StreamingWorker created - ID: {id(self)}")

    def _log_thread_info(self, action: str):
        """Log thread information for debugging"""
        current_thread = QThread.currentThread()
        thread_name = current_thread.objectName() or 'unnamed'
        thread_id = id(current_thread)
        logger.debug(
            f"[ID:TH002] StreamingWorker {action} - Thread: {thread_name} (ID: {thread_id})")

    def configure_streaming(self, **kwargs):
        """
        Configure the worker for streaming operations.

        Args:
            **kwargs: Configuration parameters for streaming
        """
        try:
            # Log the streaming_message_id specifically if it's being set
            if 'streaming_message_id' in kwargs:
                logger.debug(
                    f"[ID:TH003] StreamingWorker configured with streaming_message_id: {kwargs['streaming_message_id']}")
            else:
                logger.debug(
                    f"[ID:TH003] StreamingWorker configured with: {list(kwargs.keys())}")

            self._configuration.update(kwargs)

            # Log the final configuration state
            if 'streaming_message_id' in self._configuration:
                logger.debug(
                    f"[ID:TH003A] Final configuration has streaming_message_id: {self._configuration['streaming_message_id']}")
            else:
                logger.debug(
                    f"[ID:TH003A] Final configuration has no streaming_message_id")

        except Exception as e:
            logger.error(f"[ID:TH004] Error configuring streaming worker: {e}")

    def reset_state(self):
        """Reset worker state for reuse in persistent thread pool."""
        try:
            # Store the streaming_message_id before clearing configuration
            streaming_message_id = self._configuration.get(
                'streaming_message_id')

            self._running = False
            self._should_stop = False
            self._start_time = None
            self._request_count = 0

            # Clear configuration but preserve streaming_message_id if it exists
            self._configuration = {}
            if streaming_message_id:
                self._configuration['streaming_message_id'] = streaming_message_id
                logger.debug(
                    f"[ID:TH005] StreamingWorker state reset - preserved streaming_message_id: {streaming_message_id}")
            else:
                logger.debug(
                    "[ID:TH005] StreamingWorker state reset - no streaming_message_id to preserve")

        except Exception as e:
            logger.error(
                f"[ID:TH006] Error resetting streaming worker state: {e}")

    def is_running(self) -> bool:
        """Check if the worker is currently running."""
        return self._running

    @Slot()
    def start_streaming(self):
        """Start the streaming operation (must run on this worker's QThread)."""
        try:
            self._log_thread_info("starting streaming")
            app = QCoreApplication.instance()
            if app and QThread.currentThread() == app.thread():
                logger.warning(
                    "[ID:TH007B] start_streaming running on UI thread — "
                    "work should be QueuedConnection onto the worker QThread")

            # Log configuration state before starting
            if 'streaming_message_id' in self._configuration:
                logger.debug(
                    f"[ID:TH007A] Configuration has streaming_message_id: {self._configuration['streaming_message_id']}")
            else:
                logger.warning(
                    f"[ID:TH007A] Configuration missing streaming_message_id! Available keys: {list(self._configuration.keys())}")

            self._running = True
            self._should_stop = False
            self._start_time = time.time()
            self._request_count = 0

            # Start the actual streaming operation
            self._stream_operation()

        except Exception as e:
            logger.error(f"[ID:TH007] Error starting streaming: {e}")
            self.error.emit(f"Failed to start streaming: {str(e)}")

    @Slot()
    def stop(self):
        """Stop the streaming operation."""
        try:
            self._log_thread_info("stopping streaming")
            self._should_stop = True
            self._running = False

        except Exception as e:
            logger.error(f"[ID:TH008] Error stopping streaming: {e}")

    def _stream_operation(self):
        """
        Implement the actual streaming operation.

        This method should be overridden by subclasses.
        """
        raise NotImplementedError(
            "Subclasses must implement _stream_operation")


class ChatStreamingWorker(StreamingWorker):
    """
    Worker for streaming chat responses from Ollama.

    This is a long-running operation that needs:
    - Continuous streaming of chat responses
    - Signal/slot communication for chunks
    - Persistent thread lifecycle
    - Reusable configuration for thread pools
    """

    def configure_streaming(self, context_messages: List[Dict], model: str, temperature: float, config_manager, streaming_message_id: str = None):
        """
        Configure the worker for chat streaming.

        Args:
            context_messages: List of conversation messages
            model: Model name to use
            temperature: Temperature setting
            config_manager: Configuration manager
            streaming_message_id: ID of the streaming message for chunk updates
        """
        try:
            super().configure_streaming(
                context_messages=context_messages,
                model=model,
                temperature=temperature,
                config_manager=config_manager,
                streaming_message_id=streaming_message_id
            )

            # Store configuration for streaming
            self._configuration.update({
                'context_messages': context_messages,
                'model': model,
                'temperature': temperature,
                'config_manager': config_manager,
                'streaming_message_id': streaming_message_id
            })

            logger.debug(
                f"[ID:TH009] ChatStreamingWorker configured for model: {model}, streaming_message_id: {streaming_message_id}")

        except Exception as e:
            logger.error(
                f"[ID:TH010] Error configuring chat streaming worker: {e}")

    def _stream_operation(self):
        """Stream chat responses from Ollama, with optional filesystem tool rounds."""
        try:
            self._log_thread_info("starting chat streaming")

            # Get configuration
            context_messages = list(
                self._configuration.get('context_messages', []))
            model = self._configuration.get('model', 'llama2')
            temperature = self._configuration.get('temperature', 0.7)
            config_manager = self._configuration.get('config_manager')

            if not config_manager:
                raise ValueError(
                    "Configuration manager is required for chat streaming")

            ollama_url = config_manager.get_ollama_url()
            stream_url = f"{ollama_url}/api/chat"
            streaming_message_id = self._configuration.get(
                'streaming_message_id', "msg_id_placeholder")

            tools_enabled = bool(
                config_manager.get("filesystem_tools.enabled", True))
            max_tool_rounds = int(
                config_manager.get("filesystem_tools.max_rounds", 16))
            tools = None
            tool_service = None
            if tools_enabled:
                try:
                    from pyside_chat.features.tools.filesystem_tools import (
                        get_filesystem_tool_definitions,
                        build_filesystem_tool_service_from_config,
                    )
                    from pyside_chat.features.tools.permission import ToolPermissionRequest

                    def _ask_tool_permission(tool_name, path, suggested_root):
                        """Ask UI for access from the worker thread (non-blocking for UI)."""
                        request = ToolPermissionRequest(
                            tool_name=tool_name,
                            path=path,
                            suggested_root=suggested_root,
                        )
                        self.progress_updated.emit(
                            f"Waiting for permission: {tool_name} → {path}")
                        # Queued to UI thread; worker waits on the Event
                        self.tool_permission_requested.emit(request)
                        request.wait(timeout=120.0)
                        return request

                    tools = get_filesystem_tool_definitions()
                    tool_service = build_filesystem_tool_service_from_config(
                        config_manager,
                        permission_callback=_ask_tool_permission,
                    )
                    logger.info(
                        f"[ID:TH011A] Filesystem tools enabled ({len(tools)} tools, max_rounds={max_tool_rounds})",
                        print_to_terminal=True,
                    )
                except Exception as tool_init_err:
                    logger.error(
                        f"[ID:TH011B] Failed to init filesystem tools, continuing without: {tool_init_err}")
                    tools = None
                    tool_service = None

            options = {
                "temperature": temperature,
                "num_predict": config_manager.get_max_tokens(),
                "top_p": config_manager.get_top_p(),
                "frequency_penalty": config_manager.get_frequency_penalty(),
                "presence_penalty": config_manager.get_presence_penalty(),
            }

            logger.debug(
                f"[ID:TH011] Starting chat streaming to: {stream_url}")
            self.progress_updated.emit("Starting chat streaming...")

            if streaming_message_id == "msg_id_placeholder":
                logger.warning(
                    "[WORKER_DEBUG] Using placeholder streaming_message_id - this indicates a configuration issue!")
            else:
                logger.debug(
                    f"[WORKER_DEBUG] Using real streaming_message_id: {streaming_message_id}")

            messages = list(context_messages)
            if tools:
                tools_hint = (
                    "You have filesystem tools for gathering local context: "
                    "list_directory, search_files, and read_file.\n"
                    "Investigation rules:\n"
                    "- Prefer tools over guessing from directory or file names.\n"
                    "- After listing, search for and read overview docs "
                    "(README*, *OVERVIEW*, *ARCHITECTURE*, setup/guides) "
                    "before summarizing what a project or platform is about.\n"
                    "- Do not give a final answer until you have text from files, "
                    "not only folder names.\n"
                    "- Use multiple tool rounds; stop only when you can cite "
                    "what you read.\n"
                    "- On follow-ups about the same path, use tools again if "
                    "prior context was only a listing.\n"
                    "You may request paths outside the default project folder; "
                    "the user will see an in-chat allow/deny prompt and can approve access."
                )
                if messages and messages[0].get("role") == "system":
                    messages[0] = {
                        **messages[0],
                        "content": (messages[0].get("content") or "") + "\n\n" + tools_hint,
                    }
                else:
                    messages.insert(0, {"role": "system", "content": tools_hint})

            chunk_count = 0
            rounds = max_tool_rounds if tools else 1
            used_list_or_search = False
            read_file_succeeded = False
            evidence_nudge_sent = False

            for round_idx in range(rounds):
                if self._should_stop:
                    logger.debug("[ID:TH013] Chat streaming stopped by user")
                    break

                if tools:
                    self.progress_updated.emit(
                        f"Investigating… round {round_idx + 1}/{rounds}")

                request_data = {
                    "model": model,
                    "messages": messages,
                    "stream": True,
                    "options": options,
                }
                if tools:
                    request_data["tools"] = tools

                response = requests.post(
                    stream_url,
                    json=request_data,
                    stream=True,
                    timeout=120,
                )

                if response.status_code != 200:
                    error_msg = (
                        f"Ollama API error: {response.status_code} - {response.text}"
                    )
                    logger.error(f"[ID:TH012] {error_msg}")
                    self.error.emit(error_msg)
                    return

                accumulated_content = ""
                tool_calls = None
                pending_chunks = []

                for line in response.iter_lines():
                    if self._should_stop:
                        logger.debug(
                            "[ID:TH013] Chat streaming stopped by user")
                        break

                    if not line:
                        continue

                    try:
                        data = json.loads(line.decode("utf-8"))
                        message = data.get("message") or {}

                        content = message.get("content") or ""
                        if content:
                            accumulated_content += content
                            pending_chunks.append(content)

                        # Ollama usually attaches tool_calls on the final/done chunk
                        if message.get("tool_calls"):
                            tool_calls = message.get("tool_calls")

                        if data.get("done", False):
                            if message.get("tool_calls"):
                                tool_calls = message.get("tool_calls")
                            logger.debug(
                                f"[ID:TH014] Round {round_idx + 1} done "
                                f"(tool_calls={bool(tool_calls)}, "
                                f"content_len={len(accumulated_content)})"
                            )
                            break

                    except json.JSONDecodeError as e:
                        logger.warning(f"[ID:TH015] JSON decode error: {e}")
                        continue
                    except Exception as e:
                        logger.error(
                            f"[ID:TH016] Error processing streaming chunk: {e}")
                        self.error.emit(f"Error processing chunk: {str(e)}")
                        return

                can_run_more_tools = (
                    tool_calls
                    and tools
                    and tool_service
                    and round_idx < rounds - 1
                )

                if can_run_more_tools:
                    messages.append({
                        "role": "assistant",
                        "content": accumulated_content or "",
                        "tool_calls": tool_calls,
                    })

                    for call in tool_calls:
                        if self._should_stop:
                            break
                        function = call.get("function") or {}
                        name = function.get("name", "")
                        raw_args = function.get("arguments", {})
                        if isinstance(raw_args, str):
                            try:
                                raw_args = json.loads(
                                    raw_args) if raw_args else {}
                            except json.JSONDecodeError:
                                raw_args = {"_raw": raw_args}

                        self.progress_updated.emit(
                            f"Investigating… {name} "
                            f"(round {round_idx + 1}/{rounds})")
                        logger.info(
                            f"[ID:TH014A] Executing tool '{name}' args={raw_args}",
                            print_to_terminal=True,
                        )
                        result = tool_service.execute(name, raw_args or {})
                        if name in ("list_directory", "search_files"):
                            used_list_or_search = True
                        elif name == "read_file":
                            # Treat clear tool errors as unsuccessful reads
                            result_l = (result or "").lower()
                            if not result_l.startswith("error"):
                                read_file_succeeded = True
                        messages.append({
                            "role": "tool",
                            "content": result,
                        })

                    # Continue to next model round with tool results
                    continue

                # Soft nudge: model tried to finish after list/search only
                needs_evidence_nudge = (
                    tools
                    and tool_service
                    and not tool_calls
                    and not read_file_succeeded
                    and used_list_or_search
                    and not evidence_nudge_sent
                    and round_idx < rounds - 1
                )
                if needs_evidence_nudge:
                    evidence_nudge_sent = True
                    nudge = (
                        "You have only listed or searched so far. "
                        "Read 1–3 key docs that explain purpose "
                        "(README, architecture/overview, or setup guides), "
                        "then answer with evidence from those files."
                    )
                    messages.append({
                        "role": "assistant",
                        "content": accumulated_content or "",
                    })
                    messages.append({
                        "role": "system",
                        "content": nudge,
                    })
                    self.progress_updated.emit(
                        f"Investigating… need file evidence "
                        f"(round {round_idx + 1}/{rounds})")
                    logger.info(
                        "[ID:TH014B] Soft evidence nudge: continue after "
                        "list/search without read_file",
                        print_to_terminal=True,
                    )
                    continue

                # Final answer round — emit buffered content to the UI
                for content in pending_chunks:
                    if not content.strip():
                        continue
                    chunk_count += 1
                    self.chunk_received.emit(
                        content, model, streaming_message_id, chunk_count)
                    if chunk_count % 10 == 0:
                        self.progress_updated.emit(
                            f"Received {chunk_count} chunks...")
                break

            self.progress_updated.emit(
                f"Chat streaming completed - {chunk_count} chunks")
            logger.debug(
                f"[ID:TH017] Chat streaming finished - Total chunks: {chunk_count}")

        except requests.exceptions.RequestException as e:
            error_msg = f"Network error during chat streaming: {str(e)}"
            logger.error(f"[ID:TH018] {error_msg}")
            self.error.emit(error_msg)
        except Exception as e:
            error_msg = f"Unexpected error during chat streaming: {str(e)}"
            logger.error(f"[ID:TH019] {error_msg}")
            logger.error(
                f"[ID:TH020] Chat streaming error traceback: {traceback.format_exc()}")
            self.error.emit(error_msg)
        finally:
            self._running = False
            self.finished.emit()


class AudioStreamingWorker(StreamingWorker):
    """
    Worker for streaming audio processing.

    This is a long-running operation that needs:
    - Continuous audio processing
    - Signal/slot communication for audio chunks
    - Persistent thread lifecycle
    - Reusable configuration for thread pools
    """

    def configure_audio_streaming(self, audio_source: str, sample_rate: int = 16000, chunk_size: int = 1024):
        """
        Configure the worker for audio streaming.

        Args:
            audio_source: Source of audio data
            sample_rate: Audio sample rate
            chunk_size: Size of audio chunks
        """
        try:
            super().configure_streaming(
                audio_source=audio_source,
                sample_rate=sample_rate,
                chunk_size=chunk_size
            )

            # Store configuration for audio streaming
            self._configuration.update({
                'audio_source': audio_source,
                'sample_rate': sample_rate,
                'chunk_size': chunk_size
            })

            logger.debug(
                f"[ID:TH021] AudioStreamingWorker configured for source: {audio_source}")

        except Exception as e:
            logger.error(
                f"[ID:TH022] Error configuring audio streaming worker: {e}")

    @Slot()
    def start_audio_streaming(self):
        """Start audio streaming operation (worker QThread)."""
        try:
            self._log_thread_info("starting audio streaming")
            self._running = True
            self._should_stop = False
            self._start_time = time.time()

            # Start the actual audio streaming operation
            self._stream_operation()

        except Exception as e:
            logger.error(f"[ID:TH023] Error starting audio streaming: {e}")
            self.error.emit(f"Failed to start audio streaming: {str(e)}")

    def _stream_operation(self, audio_source: str, sample_rate: int = 16000,
                          chunk_size: int = 1024):
        """
        Stream audio processing.

        Args:
            audio_source: Source of audio data
            sample_rate: Audio sample rate
            chunk_size: Size of audio chunks
        """
        try:
            self._log_thread_info("starting audio streaming operation")

            # Get configuration
            audio_source = self._configuration.get(
                'audio_source', audio_source)
            sample_rate = self._configuration.get('sample_rate', sample_rate)
            chunk_size = self._configuration.get('chunk_size', chunk_size)

            logger.debug(f"[ID:TH024] Audio streaming from: {audio_source}")
            self.progress_updated.emit("Starting audio streaming...")

            # Simulate audio processing (replace with actual implementation)
            chunk_count = 0
            while self._running and not self._should_stop:
                try:
                    # Simulate audio chunk processing
                    time.sleep(0.1)  # Simulate processing time
                    chunk_count += 1

                    # Emit simulated audio chunk
                    simulated_chunk = f"audio_chunk_{chunk_count}"
                    self.chunk_received.emit(
                        simulated_chunk, "simulated_model", "simulated_msg_id", chunk_count)

                    # Update progress periodically
                    if chunk_count % 10 == 0:
                        self.progress_updated.emit(
                            f"Processed {chunk_count} audio chunks...")

                    # Simulate completion after some chunks
                    if chunk_count >= 100:
                        break

                except Exception as e:
                    logger.error(
                        f"[ID:TH025] Error processing audio chunk: {e}")
                    self.error.emit(f"Error processing audio chunk: {str(e)}")
                    break

            self.progress_updated.emit(
                f"Audio streaming completed - {chunk_count} chunks")
            logger.debug(
                f"[ID:TH026] Audio streaming finished - Total chunks: {chunk_count}")

        except Exception as e:
            error_msg = f"Unexpected error during audio streaming: {str(e)}"
            logger.error(f"[ID:TH027] {error_msg}")
            logger.error(
                f"[ID:TH028] Audio streaming error traceback: {traceback.format_exc()}")
            self.error.emit(error_msg)
        finally:
            self._running = False
            self.finished.emit()


class VoiceProcessingWorker(StreamingWorker):
    """
    Worker for voice processing operations (STT, TTS, recording).

    This is a long-running operation that needs:
    - Continuous voice processing
    - Signal/slot communication for voice events
    - Persistent thread lifecycle
    - Reusable configuration for thread pools
    """

    # Voice-specific signals
    voice_input_received = Signal(str)  # Emitted when voice input is received
    voice_input_error = Signal(str)     # Emitted when voice input fails
    tts_started = Signal()              # Emitted when TTS starts
    tts_finished = Signal()             # Emitted when TTS finishes
    tts_error = Signal(str)             # Emitted when TTS fails
    recording_started = Signal()        # Emitted when recording starts
    recording_stopped = Signal()        # Emitted when recording stops
    recording_error = Signal(str)       # Emitted when recording fails
    audio_level_changed = Signal(float) # Emitted when audio level changes
    eq_bars_changed = Signal(list)      # Emitted when EQ bars change
    user_interrupted = Signal()         # Emitted when user interrupts
    request_cancelled = Signal()        # Emitted when request is cancelled

    def configure_voice_processing(self, operation_type: str, **kwargs):
        """
        Configure the worker for voice processing.

        Args:
            operation_type: Type of voice operation ('stt', 'tts', 'recording')
            **kwargs: Additional configuration parameters
        """
        try:
            super().configure_streaming(
                operation_type=operation_type,
                **kwargs
            )

            # Store configuration for voice processing
            self._configuration.update({
                'operation_type': operation_type,
                **kwargs
            })

            logger.debug(
                f"[ID:TH029] VoiceProcessingWorker configured for operation: {operation_type}")

        except Exception as e:
            logger.error(
                f"[ID:TH030] Error configuring voice processing worker: {e}")

    @Slot()
    def start_voice_processing(self):
        """Start voice processing operation (worker QThread)."""
        try:
            print(f"[VOICE WORKER] 🎤 Starting voice processing operation")
            self._log_thread_info("starting voice processing")
            self._running = True
            self._should_stop = False
            self._start_time = time.time()

            # Start the actual voice processing operation
            self._stream_operation()

        except Exception as e:
            print(f"[VOICE WORKER] ❌ Error starting voice processing: {e}")
            logger.error(f"[ID:TH031] Error starting voice processing: {e}")
            self.error.emit(f"Failed to start voice processing: {str(e)}")

    def _stream_operation(self):
        """Stream voice processing operations."""
        try:
            self._log_thread_info("starting voice processing operation")

            # Get configuration
            operation_type = self._configuration.get('operation_type', 'unknown')
            
            logger.debug(f"[ID:TH032] Voice processing operation: {operation_type}")
            self.progress_updated.emit(f"Starting {operation_type} processing...")

            if operation_type == 'stt':
                self._process_stt_operation()
            elif operation_type == 'tts':
                self._process_tts_operation()
            elif operation_type == 'recording':
                self._process_recording_operation()
            else:
                error_msg = f"Unknown voice operation type: {operation_type}"
                logger.error(f"[ID:TH033] {error_msg}")
                self.error.emit(error_msg)
                return

            self.progress_updated.emit(f"Voice processing completed: {operation_type}")
            logger.debug(f"[ID:TH034] Voice processing finished: {operation_type}")

        except Exception as e:
            error_msg = f"Unexpected error during voice processing: {str(e)}"
            logger.error(f"[ID:TH035] {error_msg}")
            logger.error(
                f"[ID:TH036] Voice processing error traceback: {traceback.format_exc()}")
            self.error.emit(error_msg)
        finally:
            self._running = False
            self.finished.emit()

    def _process_stt_operation(self):
        """Process speech-to-text operation."""
        try:
            # Get STT configuration
            audio_data = self._configuration.get('audio_data')
            stt_service = self._configuration.get('stt_service')
            
            if not stt_service:
                # Try to create an STT service if not provided
                try:
                    from pyside_chat.features.voice.stt.stt_service import STTService
                    stt_service = STTService()
                    logger.debug("[ID:TH037] Created STT service dynamically")
                except Exception as e:
                    raise ValueError(f"STT service not available: {str(e)}")
            
            if not audio_data:
                raise ValueError("Audio data not provided in configuration")

            logger.debug("[ID:TH037] Processing STT operation")
            self.voice_processing_started.emit()

            # Process audio data for STT
            # This would integrate with the actual STT service
            # For now, we'll simulate the process
            time.sleep(0.5)  # Simulate processing time
            
            # Simulate text result
            simulated_text = "Hello, this is a simulated voice input"
            self.voice_input_received.emit(simulated_text)
            
            logger.debug("[ID:TH038] STT operation completed")
            self.voice_processing_finished.emit()

        except Exception as e:
            error_msg = f"STT processing error: {str(e)}"
            logger.error(f"[ID:TH039] {error_msg}")
            self.voice_input_error.emit(error_msg)

    def _process_tts_operation(self):
        """Process text-to-speech operation."""
        try:
            # Get TTS configuration
            text = self._configuration.get('text')
            tts_service = self._configuration.get('tts_service')
            
            if not tts_service:
                # Try to create a TTS service if not provided
                try:
                    from pyside_chat.features.voice.tts.tts_service import TTSService
                    tts_service = TTSService()
                    logger.debug("[ID:TH040] Created TTS service dynamically")
                except Exception as e:
                    raise ValueError(f"TTS service not available: {str(e)}")
            
            if not text:
                raise ValueError("Text not provided in configuration")

            logger.debug("[ID:TH040] Processing TTS operation")
            self.tts_started.emit()

            # Process text for TTS
            # This would integrate with the actual TTS service
            # For now, we'll simulate the process
            time.sleep(1.0)  # Simulate processing time
            
            logger.debug("[ID:TH041] TTS operation completed")
            self.tts_finished.emit()

        except Exception as e:
            error_msg = f"TTS processing error: {str(e)}"
            logger.error(f"[ID:TH042] {error_msg}")
            self.tts_error.emit(error_msg)

    def _process_recording_operation(self):
        """Process audio recording operation."""
        try:
            # Get recording configuration
            recording_service = self._configuration.get('recording_service')
            
            if not recording_service:
                # Try to create a recording service if not provided
                try:
                    from pyside_chat.features.voice.audio.recording_service import RecordingService
                    recording_service = RecordingService()
                    logger.debug("[ID:TH043] Created recording service dynamically")
                except Exception as e:
                    raise ValueError(f"Recording service not available: {str(e)}")

            print(f"[VOICE WORKER] 🎤 Starting actual recording operation")
            logger.debug("[ID:TH043] Processing recording operation")
            
            # Reset processing flag
            self._auto_stopped_processed = False
            
            self.recording_started.emit()

            # Connect recording service signals to worker signals with QueuedConnection for thread safety
            recording_service.recording_started.connect(
                self.recording_started.emit, Qt.ConnectionType.QueuedConnection)
            recording_service.recording_stopped.connect(
                self.recording_stopped.emit, Qt.ConnectionType.QueuedConnection)
            recording_service.recording_error.connect(
                self.recording_error.emit, Qt.ConnectionType.QueuedConnection)
            recording_service.audio_level_changed.connect(
                self.audio_level_changed.emit, Qt.ConnectionType.QueuedConnection)
            recording_service.eq_bars_changed.connect(
                self.eq_bars_changed.emit, Qt.ConnectionType.QueuedConnection)
            recording_service.recording_auto_stopped.connect(
                self._on_recording_auto_stopped, Qt.ConnectionType.QueuedConnection)

            # Start actual recording
            print(f"[VOICE WORKER] 🎙️ Calling recording_service.start_recording()")
            recording_service.start_recording()
            
            # Wait for recording to complete (it will auto-stop on silence)
            # Add timeout to prevent infinite hanging
            timeout_start = time.time()
            timeout_duration = 30.0  # 30 second timeout
            
            while recording_service.is_recording and not self._should_stop:
                time.sleep(0.1)  # Check every 100ms
                
                # Check for timeout
                if time.time() - timeout_start > timeout_duration:
                    print(f"[VOICE WORKER] ⚠️ Recording timeout reached, stopping")
                    recording_service.stop_recording()
                    break
                
            print(f"[VOICE WORKER] ✅ Recording operation completed")
            logger.debug("[ID:TH044] Recording operation completed")
            
            # Fallback: If recording stopped but auto-stopped signal wasn't emitted,
            # manually trigger processing
            if not hasattr(self, '_auto_stopped_processed'):
                print(f"[VOICE WORKER] 🔄 Fallback: Manual processing trigger")
                self._on_recording_auto_stopped()

        except Exception as e:
            error_msg = f"Recording processing error: {str(e)}"
            print(f"[VOICE WORKER] ❌ {error_msg}")
            logger.error(f"[ID:TH045] {error_msg}")
            self.recording_error.emit(error_msg)

    def _on_recording_auto_stopped(self):
        """Handle recording auto-stopped signal"""
        try:
            # Prevent duplicate processing
            if hasattr(self, '_auto_stopped_processed') and self._auto_stopped_processed:
                print(f"[VOICE WORKER] ⚠️ Auto-stopped already processed, skipping")
                return
                
            self._auto_stopped_processed = True
            print(f"[VOICE WORKER] 🔇 Recording auto-stopped, processing audio")
            logger.debug("[ID:TH046] Recording auto-stopped, processing audio")
            
            # Get the recording service from configuration
            recording_service = self._configuration.get('recording_service')
            if recording_service:
                # Process the recorded audio
                result = recording_service.stop_recording()
                if result and result[0]:  # Audio file path and speech detected
                    audio_file_path, speech_detected = result
                    if speech_detected:
                        print(f"[VOICE WORKER] 🎤 Speech detected, processing with STT")
                        # Process with STT service
                        stt_service = self._configuration.get('stt_service')
                        if stt_service:
                            # Use QTimer to process STT in a non-blocking way
                            from PySide6.QtCore import QTimer
                            def process_stt():
                                try:
                                    stt_service.process_audio_file(audio_file_path)
                                except Exception as e:
                                    print(f"[VOICE WORKER] ❌ STT processing error: {e}")
                                    logger.error(f"[ID:TH048] STT processing error: {e}")
                            
                            # Process STT after a short delay to prevent blocking
                            QTimer.singleShot(100, process_stt)
                        else:
                            print(f"[VOICE WORKER] ⚠️ STT service not available")
                    else:
                        print(f"[VOICE WORKER] 🔇 No speech detected")
                else:
                    print(f"[VOICE WORKER] ⚠️ No audio file to process")
        except Exception as e:
            print(f"[VOICE WORKER] ❌ Error processing recording: {e}")
            logger.error(f"[ID:TH047] Error processing recording: {e}")
            import traceback
            logger.error(f"[ID:TH049] Recording processing traceback: {traceback.format_exc()}")


class MonitoringWorker(StreamingWorker):
    """
    Worker for continuous monitoring tasks.

    This is a long-running operation that needs:
    - Continuous monitoring of system resources
    - Periodic status updates
    - Signal/slot communication for monitoring updates
    - Reusable configuration for thread pools
    """

    resource_updated = Signal(dict)  # Emitted when resource usage changes
    alert_triggered = Signal(str)  # Emitted when alert condition is met

    def configure_monitoring(self, monitor_interval: float = 1.0, alert_threshold: float = 0.8):
        """
        Configure the worker for monitoring.

        Args:
            monitor_interval: Interval between monitoring checks
            alert_threshold: Threshold for triggering alerts
        """
        try:
            super().configure_streaming(
                monitor_interval=monitor_interval,
                alert_threshold=alert_threshold
            )

            # Store configuration for monitoring
            self._configuration.update({
                'monitor_interval': monitor_interval,
                'alert_threshold': alert_threshold
            })

            logger.debug(
                f"[ID:TH029] MonitoringWorker configured - interval: {monitor_interval}s")

        except Exception as e:
            logger.error(
                f"[ID:TH030] Error configuring monitoring worker: {e}")

    @Slot()
    def start_monitoring(self):
        """Start monitoring operation (worker QThread)."""
        try:
            self._log_thread_info("starting monitoring")
            self._running = True
            self._should_stop = False
            self._start_time = time.time()

            # Start the actual monitoring operation
            self._stream_operation()

        except Exception as e:
            logger.error(f"[ID:TH031] Error starting monitoring: {e}")
            self.error.emit(f"Failed to start monitoring: {str(e)}")

    def _stream_operation(self, monitor_interval: float = 1.0,
                          alert_threshold: float = 0.8):
        """
        Monitor system resources continuously.

        Args:
            monitor_interval: Interval between monitoring checks
            alert_threshold: Threshold for triggering alerts
        """
        try:
            logger.debug(
                f"[ID:TH032] Monitoring started - Interval: {monitor_interval}s")
            self.progress_updated.emit("Starting system monitoring...")

            # Get configuration
            monitor_interval = self._configuration.get(
                'monitor_interval', monitor_interval)
            alert_threshold = self._configuration.get(
                'alert_threshold', alert_threshold)

            import psutil

            while self._running and not self._should_stop:
                try:
                    # Get system resource usage
                    cpu_percent = psutil.cpu_percent(interval=0.1)
                    memory = psutil.virtual_memory()
                    disk = psutil.disk_usage('/')

                    resource_data = {
                        'cpu_percent': cpu_percent,
                        'memory_percent': memory.percent,
                        'disk_percent': disk.percent,
                        'timestamp': time.time()
                    }

                    # Emit resource update
                    self.resource_updated.emit(resource_data)

                    # Check for alerts
                    if cpu_percent > (alert_threshold * 100):
                        self.alert_triggered.emit(
                            f"High CPU usage: {cpu_percent:.1f}%")

                    if memory.percent > (alert_threshold * 100):
                        self.alert_triggered.emit(
                            f"High memory usage: {memory.percent:.1f}%")

                    # Update progress periodically
                    if int(time.time()) % 10 == 0:  # Every 10 seconds
                        self.progress_updated.emit(
                            f"Monitoring - CPU: {cpu_percent:.1f}%, "
                            f"Memory: {memory.percent:.1f}%"
                        )

                    time.sleep(monitor_interval)

                except Exception as e:
                    logger.error(f"[ID:TH033] Monitoring iteration error: {e}")
                    time.sleep(monitor_interval)
                    continue

            logger.debug("[ID:TH034] Monitoring completed")
            self.progress_updated.emit("System monitoring stopped")

        except Exception as e:
            error_msg = f"Unexpected error during monitoring: {str(e)}"
            logger.error(f"[ID:TH035] {error_msg}")
            logger.error(
                f"[ID:TH036] Monitoring error traceback: {traceback.format_exc()}")
            self.error.emit(error_msg)
        finally:
            self._running = False
            self.finished.emit()
