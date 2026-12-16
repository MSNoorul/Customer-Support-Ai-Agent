import asyncio
import sys

import pytest


@pytest.fixture(scope="session")
def anyio_backend():
    # psycopg async needs a selector event loop; Windows defaults to Proactor (AGENTS.md).
    if sys.platform == "win32":
        return ("asyncio", {"loop_factory": asyncio.SelectorEventLoop})
    return "asyncio"
