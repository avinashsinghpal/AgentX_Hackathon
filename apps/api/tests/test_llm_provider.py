from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.core.config import Settings, settings
from app.services.llm.client import (
    FakeLLMClient,
    GeminiLLMClient,
    LLMMessage,
    get_llm_client,
)


def test_settings_rejects_invalid_llm_provider():
    """Only 'gemini' and 'fake' are valid LLM_PROVIDER values."""
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        Settings(LLM_PROVIDER="anthropic")

    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        Settings(LLM_PROVIDER="openai")

    s_gemini = Settings(LLM_PROVIDER="gemini")
    assert s_gemini.LLM_PROVIDER == "gemini"

    s_fake = Settings(LLM_PROVIDER="fake")
    assert s_fake.LLM_PROVIDER == "fake"


def test_settings_defaults_to_gemini_model_and_no_anthropic_field():
    """ANTHROPIC_API_KEY must be removed and default LLM_MODEL must be Gemini."""
    s = Settings(_env_file=None)
    assert not hasattr(s, "ANTHROPIC_API_KEY")
    assert s.LLM_MODEL == "gemini-3.1-flash-lite-preview"


@pytest.mark.asyncio
async def test_gemini_client_sends_key_via_header_and_respects_model():
    """API key must be passed in x-goog-api-key header, never in URL query string."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "Order verified."}]}}]
    }

    mock_post = AsyncMock(return_value=mock_response)

    with patch.object(httpx.AsyncClient, "post", mock_post):
        client = GeminiLLMClient(api_key="secret-gemini-key-123", model="gemini-2.5-pro")
        res = await client.generate_response([LLMMessage(role="user", content="Check my order")])

    assert res.text == "Order verified."
    assert mock_post.called
    called_args, called_kwargs = mock_post.call_args
    called_url = called_args[0] if called_args else called_kwargs.get("url", "")
    called_headers = called_kwargs.get("headers", {})

    assert "secret-gemini-key-123" not in called_url
    assert "?key=" not in called_url
    assert "models/gemini-2.5-pro:generateContent" in called_url
    assert called_headers.get("x-goog-api-key") == "secret-gemini-key-123"


def test_get_llm_client_passes_configured_model():
    """get_llm_client must pass settings.LLM_MODEL to GeminiLLMClient."""
    orig_provider = settings.LLM_PROVIDER
    orig_key = settings.GEMINI_API_KEY
    orig_model = settings.LLM_MODEL
    try:
        settings.LLM_PROVIDER = "gemini"
        settings.GEMINI_API_KEY = "test-key-xyz"
        settings.LLM_MODEL = "gemini-2.5-pro"

        client = get_llm_client()
        assert isinstance(client, GeminiLLMClient)
        assert client.model == "gemini-2.5-pro"
        assert client.api_key == "test-key-xyz"

        settings.LLM_PROVIDER = "fake"
        fake_client = get_llm_client()
        assert isinstance(fake_client, FakeLLMClient)
    finally:
        settings.LLM_PROVIDER = orig_provider
        settings.GEMINI_API_KEY = orig_key
        settings.LLM_MODEL = orig_model

