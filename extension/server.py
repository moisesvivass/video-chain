"""The desktop extension's entry point: video-chain's MCP server over stdio, as the desktop app starts it."""

from videochain.mcp.server import main

raise SystemExit(main())
