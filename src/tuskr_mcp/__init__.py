"""Internals of the Tuskr MCP server.

The package is deliberately shallow: `server` owns the FastMCP instance,
`middleware` extracts credentials from each HTTP request, `helpers` holds the
code more than one tool shares (credentials, paging, URL paths, run lookup,
attachments), and every tool lives in its own module under `tools`. Nothing is
imported here, so that `tools` can import `server` without a cycle.
"""
