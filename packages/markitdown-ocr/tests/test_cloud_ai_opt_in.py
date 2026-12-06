import io
import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from markitdown_ocr._ocr_service import LLMVisionOCRService  # noqa: E402
from markitdown_ocr._plugin import register_converters  # noqa: E402


def test_ocr_plugin_requires_explicit_cloud_ai_opt_in(monkeypatch):
    monkeypatch.delenv("MARKITDOWN_ALLOW_CLOUD_AI", raising=False)
    markitdown = MagicMock()

    register_converters(
        markitdown,
        llm_client=object(),
        llm_model="test-model",
    )

    markitdown.register_converter.assert_not_called()


def test_ocr_plugin_registers_after_opt_in(monkeypatch):
    monkeypatch.delenv("MARKITDOWN_ALLOW_CLOUD_AI", raising=False)
    markitdown = MagicMock()

    register_converters(
        markitdown,
        llm_client=object(),
        llm_model="test-model",
        allow_cloud_ai=True,
    )

    assert markitdown.register_converter.call_count == 4


def test_ocr_plugin_accepts_environment_opt_in(monkeypatch):
    monkeypatch.setenv("MARKITDOWN_ALLOW_CLOUD_AI", "true")
    markitdown = MagicMock()

    register_converters(
        markitdown,
        llm_client=object(),
        llm_model="test-model",
    )

    assert markitdown.register_converter.call_count == 4


def test_ocr_service_does_not_return_raw_provider_errors():
    client = MagicMock()
    client.chat.completions.create.side_effect = RuntimeError("secret provider detail")
    service = LLMVisionOCRService(client=client, model="test-model")

    result = service.extract_text(io.BytesIO(b"not-an-image"))

    assert result.text == ""
    assert result.error == "Cloud AI OCR request failed"
    assert "secret provider detail" not in result.error
