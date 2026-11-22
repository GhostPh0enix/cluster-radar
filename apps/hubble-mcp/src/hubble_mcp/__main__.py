import os

# FastMCP configures its own rich (non-JSON) log handler at import time unless this is off.
# Must be set before fastmcp is imported. logs.setup() also re-routes the "fastmcp" logger.
os.environ.setdefault("FASTMCP_LOG_ENABLED", "false")

from .server import main  # noqa: E402

main()
