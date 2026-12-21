from __future__ import annotations

import logging
from pathlib import Path

from conftest import FAKE_ENV, make_png
from PIL import Image

from comfyui_column_atlas.media.sanitize import (
    derivative_has_metadata,
    image_metadata_findings,
    strip_metadata,
)
from comfyui_column_atlas.privacy.redact import (
    RedactingFilter,
    redact_obj,
    redact_text,
    redact_url,
)
from comfyui_column_atlas.privacy.scan import scan_file, scan_text, scan_tree


def _rules(text: str, **kwargs) -> list[str]:
    return [rule for rule, _line in scan_text(text, env=FAKE_ENV, **kwargs)]


def test_scan_detects_local_paths():
    assert "WINDOWS_PATH" in _rules(r"see C:\Users\somebody\secret\file.txt for details")
    assert "WINDOWS_PATH" in _rules("see C:/Users/somebody/secret/file.txt for details")
    assert "UNC_PATH" in _rules(r"open \\fileserver\share\secret.txt please")
    assert "FILE_URL" in _rules("open file:///tmp/synthetic/secret.txt now")
    assert "POSIX_HOME_PATH" in _rules("read /home/someone/private/notes.txt here")


def test_scan_detects_credentials_and_forbidden_strings():
    assert "COOKIE_HEADER" in _rules("Cookie: SESSDATA=abcdef123456; bili_jct=xyz987654")
    assert "COOKIE_PAIR" in _rules("value SESSDATA=abcdef123456&next")
    assert "AUTH_HEADER" in _rules("Authorization: Bearer synthetic-token-value-1234")
    assert "BEARER_TOKEN" in _rules("token Bearer abcdefghijklmnop")
    assert "API_TOKEN" in _rules("api_token = synthetic-token-12345")
    assert "SENSITIVE_QUERY" in _rules("https://example.invalid/x?token=synthetic12345&x=1")
    assert "PRIVATE_STRING" in _rules(
        "this mentions a private person xyzzy", forbidden_strings=["xyzzy"]
    )


def test_scan_detects_environment_values():
    env = {
        "USERNAME": "localuser",
        "USERPROFILE": "C:\\Users\\localuser",
        "HOME": "/home/localuser",
        "COMPUTERNAME": "WORKSTATION-XYZ",
        "BILIBILI_COOKIE": "SESSDATA=super-secret-cookie",
    }
    text = "user localuser lives at WORKSTATION-XYZ and has SESSDATA=super-secret-cookie"
    rules = {rule for rule, _line in scan_text(text, env=env)}
    assert "ENV_USERNAME" in rules
    assert "ENV_HOSTNAME" in rules
    assert "ENV_SECRET" in rules
    # Generic CI account names ("runner" on GitHub Actions) must not flag ordinary words.
    assert scan_text("GitHub runner os and runner", env={"USERNAME": "runner"}) == []


def test_scan_does_not_flag_clean_public_json_or_urls():
    clean = (
        '{"title": "Synthetic Column", "url": "https://www.bilibili.com/read/cv1000001", '
        '"profile_url": "https://space.bilibili.com/900000000001", '
        '"media": "media/thumb/img_001.webp"}'
    )
    assert scan_text(clean, env=FAKE_ENV) == []


def test_scan_tree_blocks_public_file_and_skips_private_files(tmp_path: Path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "leak.json").write_text(
        '{"home": "C:\\\\Users\\\\synthetic-user\\\\secret"}', encoding="utf-8"
    )
    result = scan_tree(tmp_path, env=FAKE_ENV)
    assert not result.ok
    assert any(f.rule == "WINDOWS_PATH" for f in result.findings)
    assert all(f.file.replace("\\", "/") == "data/leak.json" for f in result.findings)

    # Private config, env files and cache directories are intentionally skipped.
    (tmp_path / "atlas.local.yaml").write_text(
        "secret: C:\\Users\\synthetic-user\\x", encoding="utf-8"
    )
    (tmp_path / ".env").write_text(
        "BILIBILI_COOKIE=SESSDATA=synthetic-secret-value", encoding="utf-8"
    )
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "raw.json").write_text(
        "C:\\Users\\synthetic-user\\raw", encoding="utf-8"
    )
    (tmp_path / ".originals").mkdir()
    (tmp_path / ".originals" / "x.txt").write_text(
        "C:\\Users\\synthetic-user\\raw", encoding="utf-8"
    )
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("C:\\Users\\synthetic-user\\git", encoding="utf-8")
    (tmp_path / "data" / "leak.json").unlink()

    clean = scan_tree(tmp_path, env=FAKE_ENV)
    assert clean.ok, clean.findings


def test_scan_tree_checks_image_metadata_and_derivatives(tmp_path: Path):
    png_with_prompt = tmp_path / "with_meta.png"
    make_png(
        png_with_prompt,
        prompt={"1": {"class_type": "KSampler"}},
        extra_text={"author": "secret-author"},
    )
    findings = image_metadata_findings(png_with_prompt)
    assert any(f.startswith("IMAGE_METADATA:") for f in findings)
    assert derivative_has_metadata(png_with_prompt)

    clean_png = tmp_path / "clean.png"
    make_png(clean_png)
    (tmp_path / "media").mkdir()
    clean_webp = tmp_path / "media" / "clean.webp"
    with Image.open(clean_png) as img:
        strip_metadata(img).save(clean_webp, format="WEBP", quality=80)
    assert image_metadata_findings(clean_webp) == []
    assert not derivative_has_metadata(clean_webp)

    result = scan_tree(tmp_path, env=FAKE_ENV)
    assert not result.ok
    assert any(
        "media/clean.webp" not in f.file and f.file.endswith("with_meta.png")
        for f in result.findings
    )


def test_strip_metadata_removes_text_and_exif(tmp_path: Path):
    from PIL import PngImagePlugin

    info = PngImagePlugin.PngInfo()
    info.add_text("prompt", '{"synthetic": true}')
    info.add_text("Comment", "synthetic comment")
    source = tmp_path / "meta.png"
    Image.new("RGB", (16, 16), (1, 2, 3)).save(source, format="PNG", pnginfo=info)
    with Image.open(source) as opened:
        clean = strip_metadata(opened)
    assert clean.info == {}
    dest = tmp_path / "plain.png"
    clean.save(dest, format="PNG")
    with Image.open(dest) as check:
        assert not getattr(check, "text", None)
        assert dict(check.getexif()) == {}


def test_redaction_masks_paths_credentials_and_secrets():
    text = (
        r"failed C:\Users\someone\secret\a.png at file:///tmp/x and /home/someone/y "
        "Cookie: SESSDATA=abcdef123456\nAuthorization: Bearer abcdefghijklmnop\n"
        "https://example.invalid/x?token=secretvalue123&ok=1"
    )
    redacted = redact_text(text, forbidden_strings=["other-private"], secrets=["my-secret-value"])
    assert "C:\\Users\\someone" not in redacted
    assert "file:///tmp/x" not in redacted
    assert "/home/someone" not in redacted
    assert "abcdef123456" not in redacted
    assert "abcdefghijklmnop" not in redacted
    assert "secretvalue123" not in redacted
    assert "ok=1" in redacted
    assert "my-secret-value" not in redact_text(
        "token my-secret-value", secrets=["my-secret-value"]
    )
    assert (
        redact_text("mentions other-private", forbidden_strings=["other-private"])
        == "mentions <redacted>"
    )
    redacted_url = redact_url("https://example.invalid/a?token=abc123&x=2")
    assert "token=" in redacted_url and "abc123" not in redacted_url and "x=2" in redacted_url
    assert redact_obj({"p": "/home/someone/a", "list": ["C:\\Temp\\a.txt"]}) == {
        "p": "<home-path>",
        "list": ["<local-path>"],
    }


def test_redacting_filter_cleans_log_messages():
    filt = RedactingFilter(forbidden_strings=["private-word"], secrets=["cookie-secret-123"])
    record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "leak %s", ("cookie-secret-123 private-word",), None
    )
    assert filt.filter(record) is True
    assert "cookie-secret-123" not in record.getMessage()
    assert "private-word" not in record.getMessage()
    assert "<redacted>" in record.getMessage()


def test_scan_file_ignores_binary_and_unknown_extensions(tmp_path: Path):
    binary = tmp_path / "blob.bin"
    binary.write_bytes(b"\x00\x01C:\\Users\\synthetic-user\\x")
    assert scan_file(binary, env=FAKE_ENV) == []
    text_file = tmp_path / "notes.txt"
    text_file.write_text("path C:\\Users\\synthetic-user\\x", encoding="utf-8")
    findings = scan_file(text_file, display_path="notes.txt", env=FAKE_ENV)
    assert any(f.rule == "WINDOWS_PATH" and f.file == "notes.txt" for f in findings)
