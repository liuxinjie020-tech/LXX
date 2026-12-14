import pytest
from dailypm.links import fetch_public_text


@pytest.mark.asyncio
async def test_links_reject_local_targets():
    with pytest.raises(ValueError): await fetch_public_text("http://127.0.0.1/private")
