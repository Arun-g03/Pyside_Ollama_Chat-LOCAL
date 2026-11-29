"""
Sandboxed filesystem tools for Ollama tool calling.

Gives the model list/search/read/write access under configured roots so it can
gather local context and create or update text files. Not a full MCP host —
same capability as a filesystem MCP server, implemented natively for Windows.
"""

from __future__ import annotations

import fnmatch
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

# Default caps
DEFAULT_MAX_FILE_BYTES = 100_000
DEFAULT_MAX_WRITE_BYTES = 200_000
DEFAULT_MAX_SEARCH_RESULTS = 50
DEFAULT_MAX_LIST_ENTRIES = 200
TEXT_SAMPLE_BYTES = 2048


def get_filesystem_tool_definitions() -> List[Dict[str, Any]]:
    """Ollama-compatible tool schemas for filesystem context gathering."""
    return [
        {
            "type": "function",
            "function": {
                "name": "list_directory",
                "description": (
                    "List files and folders at a path under the allowed roots. "
                    "Use when the user asks about local folders or project layout."
                ),

                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": (
                                "Directory path relative to an allowed root, "
                                "or an absolute path inside an allowed root. "
                                "Use '.' for the primary root."
                            ),
                        },
                        "recursive": {
                            "type": "boolean",
                            "description": "If true, list up to 2 levels deep.",
                        },
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_files",
                "description": (
                    "Search for files by name glob (e.g. '*.py', '*config*', "
                    "'README*') and/or by text content under allowed roots. "
                    "Use when looking for specific files or content."
                ),

                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Root folder to search (default '.').",
                        },
                        "name_pattern": {
                            "type": "string",
                            "description": "Filename glob pattern, e.g. '*.py' or '*controller*'.",
                        },
                        "content_query": {
                            "type": "string",
                            "description": "Optional substring to find inside text files (case-insensitive).",
                        },
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": (
                    "Read a text file under the allowed roots. "
                    "For large files, use start_line/max_lines to read a slice."
                ),

                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "File path relative to an allowed root, or absolute inside a root.",
                        },
                        "start_line": {
                            "type": "integer",
                            "description": "1-based line to start reading (default 1).",
                        },
                        "max_lines": {
                            "type": "integer",
                            "description": "Maximum number of lines to return (default 400).",
                        },
                    },
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": (
                    "Create a new text file or overwrite an existing one under "
                    "the allowed roots. Use when the user asks to create, save, "
                    "or update a local file. Parent folders are created as needed."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": (
                                "File path relative to an allowed root, "
                                "or absolute inside a root."
                            ),
                        },
                        "content": {
                            "type": "string",
                            "description": "Full text content to write (UTF-8).",
                        },
                        "overwrite": {
                            "type": "boolean",
                            "description": (
                                "If false, fail when the file already exists "
                                "(default true)."
                            ),
                        },
                    },
                    "required": ["path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "create_directory",
                "description": (
                    "Create a directory (and parents) under the allowed roots. "
                    "Use when the user asks to make a folder."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": (
                                "Directory path relative to an allowed root, "
                                "or absolute inside a root."
                            ),
                        },
                    },
                    "required": ["path"],
                },
            },
        },
    ]


class FilesystemToolService:
    """Execute filesystem tools within configured sandbox roots."""

    def __init__(
        self,
        allowed_roots: Optional[Sequence[str]] = None,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
        max_search_results: int = DEFAULT_MAX_SEARCH_RESULTS,
        max_list_entries: int = DEFAULT_MAX_LIST_ENTRIES,
        permission_callback=None,
        config_manager=None,
    ):
        roots = list(allowed_roots) if allowed_roots else []
        if not roots:
            roots = [os.getcwd()]
        self.allowed_roots = [self._normalize_root(r) for r in roots]
        self.max_file_bytes = max(1024, int(max_file_bytes))
        self.max_write_bytes = DEFAULT_MAX_WRITE_BYTES
        self.max_search_results = max(1, int(max_search_results))
        self.max_list_entries = max(1, int(max_list_entries))
        # callback(tool_name, path, suggested_root) -> ToolPermissionRequest | None
        self.permission_callback = permission_callback
        self.config_manager = config_manager
        self._pending_tool_name = "filesystem"
        logger.info("[ID:FS_TOOLS] Filesystem tools ready. roots=%s", self.allowed_roots)

    @staticmethod
    def _normalize_root(path: str) -> Path:
        return Path(path).expanduser().resolve()

    def add_allowed_root(self, path: str, persist: bool = False) -> Path:
        """Add a folder to the sandbox for this session (optionally persist to config)."""
        root = self._normalize_root(path)
        if root.is_file():
            root = root.parent
        if root not in self.allowed_roots:
            self.allowed_roots.append(root)
            logger.info("[ID:FS_TOOLS] Added allowed root: %s (persist=%s)", root, persist)
        if persist and self.config_manager is not None:
            try:
                current = list(
                    self.config_manager.get("filesystem_tools.allowed_roots", []) or [])
                root_str = str(root)
                if root_str not in current:
                    current.append(root_str)
                    self.config_manager.set(
                        "filesystem_tools.allowed_roots", current)
            except Exception as e:
                logger.warning("[ID:FS_TOOLS] Failed to persist allowed root: %s", e)
        return root

    def _is_allowed(self, resolved: Path) -> bool:
        for root in self.allowed_roots:
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                continue
        return False

    @staticmethod
    def _suggested_root_for(resolved: Path) -> Path:
        return resolved if resolved.is_dir() else resolved.parent

    def _resolve_path(self, raw_path: str) -> Path:
        raw = (raw_path or ".").strip() or "."
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            # Prefer first root for relative paths
            candidate = self.allowed_roots[0] / candidate
        resolved = candidate.resolve()

        if self._is_allowed(resolved):
            return resolved

        suggested = self._suggested_root_for(resolved)
        if self.permission_callback:
            decision = self.permission_callback(
                self._pending_tool_name,
                str(resolved),
                str(suggested),
            )
            allowed = bool(getattr(decision, "allowed", decision))
            remember = bool(getattr(decision, "remember", False))
            resolution = getattr(decision, "resolution", "")
            if allowed:
                if remember or resolution == "folder":
                    self.add_allowed_root(str(suggested), persist=True)
                elif resolution != "once":
                    # session expand when not a strict one-shot
                    self.add_allowed_root(str(suggested), persist=False)
                # "once" permits only this resolved path for this call
                return resolved

        raise PermissionError(
            f"Path '{raw}' is outside allowed roots: "
            + ", ".join(str(r) for r in self.allowed_roots)
        )

    def execute(self, name: str, arguments: Dict[str, Any]) -> str:
        self._pending_tool_name = name or "filesystem"
        try:
            if name == "list_directory":
                return self._list_directory(
                    arguments.get("path", "."),
                    bool(arguments.get("recursive", False)),
                )
            if name == "search_files":
                return self._search_files(
                    arguments.get("path", "."),
                    arguments.get("name_pattern") or "*",
                    arguments.get("content_query") or "",
                )
            if name == "read_file":
                return self._read_file(
                    arguments.get("path", ""),
                    int(arguments.get("start_line") or 1),
                    int(arguments.get("max_lines") or 400),
                )
            if name == "write_file":
                return self._write_file(
                    arguments.get("path", ""),
                    arguments.get("content", ""),
                    overwrite=bool(
                        arguments["overwrite"]
                        if "overwrite" in arguments
                        else True
                    ),
                )
            if name == "create_directory":
                return self._create_directory(arguments.get("path", ""))
            return json.dumps({"error": f"Unknown tool: {name}"})
        except Exception as e:
            logger.warning("[ID:FS_TOOLS] Tool '%s' failed: %s", name, e)
            return json.dumps({"error": str(e)})

    def _list_directory(self, path: str, recursive: bool) -> str:
        directory = self._resolve_path(path)
        if not directory.exists():
            return json.dumps({"error": f"Directory not found: {directory}"})
        if not directory.is_dir():
            return json.dumps({"error": f"Not a directory: {directory}"})

        entries: List[Dict[str, Any]] = []
        if recursive:
            for root, dirs, files in os.walk(directory):
                rel_root = Path(root).relative_to(directory)
                depth = 0 if str(rel_root) == "." else len(rel_root.parts)
                if depth >= 2:
                    dirs[:] = []
                    continue
                for name in sorted(dirs):
                    entries.append({
                        "path": str((Path(root) / name).relative_to(self.allowed_roots[0]))
                        if self._under_primary(Path(root) / name)
                        else str(Path(root) / name),
                        "type": "dir",
                    })
                    if len(entries) >= self.max_list_entries:
                        break
                for name in sorted(files):
                    entries.append({
                        "path": str((Path(root) / name).relative_to(self.allowed_roots[0]))
                        if self._under_primary(Path(root) / name)
                        else str(Path(root) / name),
                        "type": "file",
                    })
                    if len(entries) >= self.max_list_entries:
                        break
                if len(entries) >= self.max_list_entries:
                    break
        else:
            for child in sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                rel = self._display_path(child)
                entries.append({"path": rel, "type": "dir" if child.is_dir() else "file"})
                if len(entries) >= self.max_list_entries:
                    break

        return json.dumps({
            "directory": self._display_path(directory),
            "count": len(entries),
            "truncated": len(entries) >= self.max_list_entries,
            "entries": entries,
        }, indent=2)

    def _search_files(self, path: str, name_pattern: str, content_query: str) -> str:
        directory = self._resolve_path(path)
        if not directory.exists() or not directory.is_dir():
            return json.dumps({"error": f"Search root not found: {directory}"})

        pattern = name_pattern or "*"
        query = (content_query or "").lower()
        matches: List[Dict[str, Any]] = []

        for root, _dirs, files in os.walk(directory):
            # Skip heavy / irrelevant trees
            base = Path(root).name.lower()
            if base in {".git", "node_modules", "__pycache__", ".venv", "venv", "chat_env", "Logs"}:
                _dirs[:] = []
                continue

            for name in files:
                if not fnmatch.fnmatch(name, pattern) and not fnmatch.fnmatch(name.lower(), pattern.lower()):
                    continue
                file_path = Path(root) / name
                hit: Dict[str, Any] = {"path": self._display_path(file_path)}

                if query:
                    snippet = self._content_match_snippet(file_path, query)
                    if snippet is None:
                        continue
                    hit["match"] = snippet

                matches.append(hit)
                if len(matches) >= self.max_search_results:
                    break
            if len(matches) >= self.max_search_results:
                break

        return json.dumps({
            "query": {"path": self._display_path(directory), "name_pattern": pattern, "content_query": content_query},
            "count": len(matches),
            "truncated": len(matches) >= self.max_search_results,
            "matches": matches,
        }, indent=2)

    def _read_file(self, path: str, start_line: int, max_lines: int) -> str:
        if not path:
            return json.dumps({"error": "path is required"})
        file_path = self._resolve_path(path)
        if not file_path.exists():
            return json.dumps({"error": f"File not found: {file_path}"})
        if not file_path.is_file():
            return json.dumps({"error": f"Not a file: {file_path}"})

        size = file_path.stat().st_size
        if size > self.max_file_bytes and max_lines > 800:
            # Still allow sliced reads of larger files
            pass
        if size > self.max_file_bytes * 20:
            return json.dumps({
                "error": f"File too large ({size} bytes). Use start_line/max_lines on a smaller slice, or search first.",
                "path": self._display_path(file_path),
                "size": size,
            })

        if not self._looks_like_text(file_path):
            return json.dumps({"error": "File appears binary; refusing to read.", "path": self._display_path(file_path)})

        start_line = max(1, start_line)
        max_lines = max(1, min(max_lines, 2000))

        lines_out: List[str] = []
        total_lines = 0
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            for idx, line in enumerate(f, start=1):
                total_lines = idx
                if idx < start_line:
                    continue
                if len(lines_out) >= max_lines:
                    break
                lines_out.append(f"{idx}:{line.rstrip(chr(10))}")

        return json.dumps({
            "path": self._display_path(file_path),
            "size": size,
            "start_line": start_line,
            "lines_returned": len(lines_out),
            "total_lines_seen": total_lines,
            "truncated": len(lines_out) >= max_lines,
            "content": "\n".join(lines_out),
        }, indent=2)

    def _write_file(self, path: str, content: Any, overwrite: bool = True) -> str:
        if not path:
            return json.dumps({"error": "path is required"})
        if content is None:
            content = ""
        if not isinstance(content, str):
            content = str(content)

        encoded = content.encode("utf-8")
        if len(encoded) > self.max_write_bytes:
            return json.dumps({
                "error": (
                    f"Content too large ({len(encoded)} bytes). "
                    f"Max write size is {self.max_write_bytes} bytes."
                ),
            })
        if "\x00" in content:
            return json.dumps({"error": "Refusing to write binary/null content."})

        file_path = self._resolve_path(path)
        if file_path.exists() and file_path.is_dir():
            return json.dumps({
                "error": f"Path is a directory, not a file: {self._display_path(file_path)}"
            })
        created = not file_path.exists()
        if file_path.exists() and not overwrite:
            return json.dumps({
                "error": f"File already exists (overwrite=false): {self._display_path(file_path)}"
            })

        parent = file_path.parent
        # Ensure parent is inside sandbox before creating folders
        parent_resolved = self._resolve_path(str(parent))
        parent_resolved.mkdir(parents=True, exist_ok=True)

        # Re-check final path after parents exist (handles symlink edge cases)
        file_path = self._resolve_path(str(file_path))
        if not self._is_allowed(file_path):
            return json.dumps({"error": "Write path left the allowed roots."})

        with open(file_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)

        size = file_path.stat().st_size
        logger.info(
            "[ID:FS_TOOLS] write_file %s (%s, %s bytes)",
            file_path,
            "created" if created else "overwrote",
            size,
        )
        return json.dumps({
            "ok": True,
            "path": self._display_path(file_path),
            "created": created,
            "overwrote": not created,
            "bytes_written": size,
        }, indent=2)

    def _create_directory(self, path: str) -> str:
        if not path:
            return json.dumps({"error": "path is required"})
        directory = self._resolve_path(path)
        if directory.exists():
            if directory.is_dir():
                return json.dumps({
                    "ok": True,
                    "path": self._display_path(directory),
                    "created": False,
                    "message": "Directory already exists",
                }, indent=2)
            return json.dumps({
                "error": f"Path exists and is a file: {self._display_path(directory)}"
            })

        # Resolve via parent first so permission prompts use a real folder
        parent = directory.parent
        if not parent.exists():
            self._resolve_path(str(parent))
        directory = self._resolve_path(str(directory))
        if not self._is_allowed(directory):
            return json.dumps({"error": "Directory path left the allowed roots."})

        directory.mkdir(parents=True, exist_ok=True)
        logger.info("[ID:FS_TOOLS] create_directory %s", directory)
        return json.dumps({
            "ok": True,
            "path": self._display_path(directory),
            "created": True,
        }, indent=2)

    def _content_match_snippet(self, file_path: Path, query: str) -> Optional[str]:
        try:
            if file_path.stat().st_size > self.max_file_bytes:
                return None
            if not self._looks_like_text(file_path):
                return None
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                for idx, line in enumerate(f, start=1):
                    if query in line.lower():
                        return f"L{idx}: {line.strip()[:200]}"
                    if idx > 5000:
                        break
        except OSError:
            return None
        return None

    def _looks_like_text(self, file_path: Path) -> bool:
        try:
            with open(file_path, "rb") as f:
                sample = f.read(TEXT_SAMPLE_BYTES)
            if b"\x00" in sample:
                return False
            sample.decode("utf-8")
            return True
        except Exception:
            return False

    def _under_primary(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.allowed_roots[0])
            return True
        except ValueError:
            return False

    def _display_path(self, path: Path) -> str:
        resolved = path.resolve()
        for root in self.allowed_roots:
            try:
                return str(resolved.relative_to(root)).replace("\\", "/")
            except ValueError:
                continue
        return str(resolved)


def execute_filesystem_tool(
    name: str,
    arguments: Dict[str, Any],
    service: Optional[FilesystemToolService] = None,
) -> str:
    """Convenience wrapper for a one-off tool call."""
    svc = service or FilesystemToolService()
    return svc.execute(name, arguments or {})


def build_filesystem_tool_service_from_config(
    config_manager,
    permission_callback=None,
) -> FilesystemToolService:
    """Create a service from ConfigManager settings."""
    roots = config_manager.get("filesystem_tools.allowed_roots", []) or []
    # Always include project cwd if roots empty or as first root
    if not roots:
        roots = [os.getcwd()]
    return FilesystemToolService(
        allowed_roots=roots,
        max_file_bytes=config_manager.get(
            "filesystem_tools.max_file_bytes", DEFAULT_MAX_FILE_BYTES
        ),
        max_search_results=config_manager.get(
            "filesystem_tools.max_search_results", DEFAULT_MAX_SEARCH_RESULTS
        ),
        permission_callback=permission_callback,
        config_manager=config_manager,
    )
