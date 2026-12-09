from __future__ import annotations

import httpx
import pytest

from easy_mail.gateway import _download_attachment


@pytest.mark.asyncio
async def test_downloads_only_bounded_https_yandex_attachment(monkeypatch):
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={"content-type": "application/pdf", "content-length": "4"},
            content=b"data",
        )
    )

    def client_factory(**kwargs):
        return async_client(transport=transport, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client_factory)
    content, content_type = await _download_attachment("https://cdn.yandex.net/file")

    assert content == b"data"
    assert content_type == "application/pdf"


@pytest.mark.asyncio
async def test_download_rejects_untrusted_host_and_oversized_content(monkeypatch):
    with pytest.raises(ValueError, match="trusted Yandex"):
        await _download_attachment("https://evil.example/file")

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200, headers={"content-length": str(20 * 1024 * 1024 + 1)}, content=b""
        )
    )
    async_client = httpx.AsyncClient

    def client_factory(**kwargs):
        return async_client(transport=transport, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client_factory)
    with pytest.raises(ValueError, match="20 MiB"):
        await _download_attachment("https://cdn.yandex.net/file")
