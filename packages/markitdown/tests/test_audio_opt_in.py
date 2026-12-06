import io
from unittest.mock import patch

from markitdown import MarkItDown, StreamInfo
from markitdown.converters import AudioConverter, _audio_converter


def _convert(converter):
    with patch.object(_audio_converter, "exiftool_metadata", return_value={}):
        return converter.convert(
            io.BytesIO(b"fake audio"),
            StreamInfo(extension=".wav", mimetype="audio/x-wav"),
        )


def test_audio_transcription_is_disabled_by_default():
    converter = AudioConverter()
    with patch.object(_audio_converter, "transcribe_audio") as transcribe:
        result = _convert(converter)
    transcribe.assert_not_called()
    assert "Audio Transcript" not in result.markdown


def test_audio_transcription_requires_explicit_opt_in():
    converter = AudioConverter(enable_transcription=True)
    with patch.object(
        _audio_converter, "transcribe_audio", return_value="hello world"
    ) as transcribe:
        result = _convert(converter)
    transcribe.assert_called_once()
    assert "hello world" in result.markdown


def test_markitdown_propagates_transcription_option_to_converter():
    default_md = MarkItDown(enable_audio_transcription=False)
    enabled_md = MarkItDown(enable_audio_transcription=True)
    default_audio = next(
        registration.converter
        for registration in default_md._converters
        if isinstance(registration.converter, AudioConverter)
    )
    enabled_audio = next(
        registration.converter
        for registration in enabled_md._converters
        if isinstance(registration.converter, AudioConverter)
    )
    assert default_audio._enable_transcription is False
    assert enabled_audio._enable_transcription is True
