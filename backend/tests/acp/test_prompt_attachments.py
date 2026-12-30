"""Attached files and inline images in ACP prompts."""

from __future__ import annotations

import base64
from pathlib import Path

from test_engine import acp_engine, collect, make_config, params_for, run

from chassis.engines.acp import MAX_INLINE_IMAGE_BYTES
from chassis.engines.base import PromptAttachment

PNG = b"\x89PNG\r\n\x1a\n" + b"png-bytes"
PDF = b"%PDF-1.7\npdf-bytes"


def prompt_of(
    tmp_path: Path,
    *,
    image_capability: bool,
    text: str,
    files: list[PromptAttachment],
    log_name: str = "fake.log",
) -> list[dict]:
    log = tmp_path / log_name
    env = {"FAKE_ACP_IMAGE": "1"} if image_capability else {}
    config = make_config(tmp_path, log=log, env=env)

    async def scenario():
        session = await acp_engine().start(config)
        try:
            await session.send(text, files)
            await collect(session)
        finally:
            await session.close()

    run(scenario())
    return params_for(log, "session/prompt")[0]["prompt"]


def file_attachment(tmp_path: Path, name: str, body: bytes, mime: str) -> PromptAttachment:
    path = tmp_path / name
    path.write_bytes(body)
    return PromptAttachment(path=path, mime=mime, size=len(body))


def test_thin_prompt_blocks_put_the_text_then_the_copies_then_the_image(tmp_path: Path) -> None:
    image = file_attachment(tmp_path, "pixel.png", PNG, "image/png")
    pdf = file_attachment(tmp_path, "doc.pdf", PDF, "application/pdf")

    blocks = prompt_of(tmp_path, image_capability=True, text="look", files=[image, pdf])

    assert blocks[0] == {"type": "text", "text": "look"}
    assert blocks[1] == {
        "type": "text",
        "text": (
            "Attached files (local copies, open them with your tools):\n"
            f"- {image.path} (image/png, {len(PNG)} bytes)\n"
            f"- {pdf.path} (application/pdf, {len(PDF)} bytes)"
        ),
    }
    assert len(blocks) == 3
    assert blocks[2] == {
        "type": "image",
        "mimeType": "image/png",
        "data": base64.b64encode(PNG).decode("ascii"),
    }


def test_no_image_block_without_the_capability(tmp_path: Path) -> None:
    image = file_attachment(tmp_path, "pixel.png", PNG, "image/png")

    blocks = prompt_of(tmp_path, image_capability=False, text="look", files=[image])

    assert [block["type"] for block in blocks] == ["text", "text"]
    assert "Attached files (local copies" in blocks[1]["text"]


def test_no_image_block_over_three_and_a_half_megabytes(tmp_path: Path) -> None:
    body = b"\x89PNG\r\n\x1a\n" + b"0" * (MAX_INLINE_IMAGE_BYTES + 1)
    image = file_attachment(tmp_path, "big.png", body, "image/png")

    blocks = prompt_of(tmp_path, image_capability=True, text="look", files=[image])

    assert [block["type"] for block in blocks] == ["text", "text"]
    assert str(image.path) in blocks[1]["text"]


def test_without_text_the_files_block_comes_first_and_no_empty_text_block(tmp_path: Path) -> None:
    image = file_attachment(tmp_path, "pixel.png", PNG, "image/png")

    blocks = prompt_of(tmp_path, image_capability=True, text="", files=[image])

    assert blocks[0]["type"] == "text"
    assert blocks[0]["text"].startswith("Attached files (local copies")
    assert blocks[1]["type"] == "image"
    assert not any(block.get("text") == "" for block in blocks)
