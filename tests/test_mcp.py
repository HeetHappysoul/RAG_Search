import asyncio
import os

import pytest

from tracker.mcp_server import server
from tracker.store import Store


def test_the_server_only_offers_reading_tools():
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {
        "list_companies",
        "get_promises",
        "search_filings",
    }


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="needs PostgreSQL")
def test_an_unknown_company_gets_a_clear_error():
    with Store.open():
        pass  # Makes the tables, so this works on an empty database too.
    with pytest.raises(Exception, match="Unknown company"):
        asyncio.run(server.call_tool("get_promises", {"company": "nobody"}))
