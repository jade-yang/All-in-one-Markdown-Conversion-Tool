# MarkItDown

> [!TIP]
> MarkItDown is a Python package and command-line utility for converting various files to Markdown (e.g., for indexing, text analysis, etc). 
>
> For more information, and full documentation, see the project [README.md](https://github.com/microsoft/markitdown) on GitHub.

> [!IMPORTANT]
> MarkItDown performs I/O with the privileges of the current process. Like open() or requests.get(), it will access resources that the process itself can access. Sanitize your inputs in untrusted environments, and call the narrowest `convert_*` function needed for your use case (e.g., `convert_stream()`, or `convert_local()`). See the [Security Considerations](https://github.com/microsoft/markitdown#security-considerations) section of the documentation for more information.

## Installation

From PyPI:

```bash
pip install markitdown[all]
```

From source:

```bash
git clone git@github.com:microsoft/markitdown.git
cd markitdown
pip install -e packages/markitdown[all]
```

## Usage

### Command-Line

```bash
markitdown path-to-file.pdf > document.md
```

### Python API

```python
from markitdown import MarkItDown

md = MarkItDown()
result = md.convert("test.xlsx")
print(result.text_content)
```

### Audio transcription opt-in

Google speech transcription is disabled by default because audio is sent to an external service. Enable it only when you explicitly accept that behavior:

```python
md = MarkItDown(enable_audio_transcription=True)
```

The equivalent CLI flag is `--enable-audio-transcription`; the environment opt-in is `MARKITDOWN_ENABLE_AUDIO_TRANSCRIPTION=true`.

### Cloud AI opt-in

Passing an `llm_client` enables external image description, and the OCR plugin additionally requires explicit consent before sending document images to a cloud model:

```python
md = MarkItDown(
    enable_plugins=True,
    llm_client=client,
    llm_model="gpt-4o",
    allow_cloud_ai=True,
)
```

`allow_cloud_ai` defaults to false; the environment opt-in is `MARKITDOWN_ALLOW_CLOUD_AI=true`. Review the configured provider's retention and training policies before enabling it.

### Archive resource limits

ZIP-based containers are checked before conversion. Defaults can be overridden with `MARKITDOWN_MAX_ARCHIVE_ENTRIES`, `MARKITDOWN_MAX_ARCHIVE_UNCOMPRESSED_MB`, `MARKITDOWN_MAX_ARCHIVE_ENTRY_MB`, `MARKITDOWN_MAX_ARCHIVE_COMPRESSION_RATIO`, and `MARKITDOWN_MAX_ARCHIVE_DEPTH`.

### More Information

For more information, and full documentation, see the project [README.md](https://github.com/microsoft/markitdown) on GitHub.

## Trademarks

This project may contain trademarks or logos for projects, products, or services. Authorized use of Microsoft
trademarks or logos is subject to and must follow
[Microsoft's Trademark & Brand Guidelines](https://www.microsoft.com/en-us/legal/intellectualproperty/trademarks/usage/general).
Use of Microsoft trademarks or logos in modified versions of this project must not cause confusion or imply Microsoft sponsorship.
Any use of third-party trademarks or logos are subject to those third-party's policies.
