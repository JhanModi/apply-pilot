"""Week 2: an MCP server that exposes the tracker (and later the posting fetcher) as tools.

It will wrap ``applypilot.tracker.sqlite.SQLiteTracker`` with the official ``mcp`` Python
SDK, so any MCP client (Claude Desktop, Claude Code, your own agent loop) can call tools
like ``save_application`` and ``list_applications``. Empty until then, on purpose.
"""
