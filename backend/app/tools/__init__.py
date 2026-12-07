"""Aya's first-party tools."""

from __future__ import annotations

from app.tools.assistant_core import ASSISTANT_TOOLS
from app.tools.career import CAREER_TOOLS
from app.tools.code import CODE_TOOLS
from app.tools.documents import DOCUMENT_TOOLS
from app.tools.files import FILE_TOOLS
from app.tools.library import LibrarySearcher, library_tool
from app.tools.reminders import REMINDER_TOOLS
from app.tools.research_sources import SEARCH_PAPERS, WIKIPEDIA
import sys
from app.tools.registry import Tool, ToolContext, ToolRegistry, ToolResult, ToolSource
from app.tools.web import WEB_FETCH, WEB_SEARCH


def build_registry(*, library_searcher: LibrarySearcher | None = None) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(WEB_SEARCH)
    registry.register(WEB_FETCH)
    registry.register(SEARCH_PAPERS)
    registry.register(WIKIPEDIA)
    for tool in (*FILE_TOOLS, *DOCUMENT_TOOLS, *CODE_TOOLS, *REMINDER_TOOLS, *ASSISTANT_TOOLS, *CAREER_TOOLS):
        registry.register(tool)
    if sys.platform == "darwin":
        from app.tools.macos import MACOS_TOOLS
        from app.tools.spotify import SPOTIFY

        for tool in (*MACOS_TOOLS, SPOTIFY):
            registry.register(tool)
    if library_searcher is not None:
        registry.register(library_tool(library_searcher))
    return registry


__all__ = ["Tool", "ToolContext", "ToolRegistry", "ToolResult", "ToolSource", "build_registry"]
