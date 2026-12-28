"""The shapes of a credential, masked in what chassis shows, stores or logs."""

from __future__ import annotations

import re

_NAME = r"(?:api[_-]?key|access[_-]?key|private[_-]?key|\w*token|\w*secret|password|passwd)"
#: A field that holds a credential, by its whole name.
SECRET_KEY = re.compile(rf"(?i){_NAME}")
SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----"
            r".*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|\Z)",
            re.S,
        ),
        "***",
    ),
    # Tokens that name their issuer: OpenAI and Anthropic, AWS, Google, GitHub, GitLab, Slack, npm,
    # PyPI, Hugging Face, Stripe; then any JWT.
    (re.compile(r"sk-[A-Za-z0-9_-]{16,}"), "***"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "***"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}"), "***"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}"), "***"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}"), "***"),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{18,}"), "***"),
    (re.compile(r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}"), "***"),
    (re.compile(r"\b(?:npm_[A-Za-z0-9]{36}|pypi-[A-Za-z0-9_-]{40,}|hf_[A-Za-z0-9]{30,})"), "***"),
    (re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}"), "***"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "***"),
    # The password of an address: scheme://user:password@host.
    (re.compile(r"(://[^\s/:@\"']{0,200}:)[^\s/@\"']{1,200}(?=@)"), r"\1***"),
    (re.compile(r"(?i)\b(authorization\s*:\s*(?:bearer|basic|token)\s+)[^\s\"']+"), r"\1***"),
    (
        re.compile(r"(?i)(--?(?:password|passwd|token|secret|api[_-]?key)\s+)[^\s-]\S*"),
        r"\1***",
    ),
    # JSON, also inside a JSON string: "password": "...", \"password\": \"...\".
    (
        re.compile(rf"(?i)([\"']{_NAME}\\?[\"']\s*:\s*\\?[\"'])(?:[^\"'\\]|\\[^\"'])+"),
        r"\1***",
    ),
    (re.compile(r"\b([A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN|ACCESS_KEY)=)[^\s\"'&]+"), r"\1***"),
    (
        re.compile(r"(?i)(?<![a-z0-9])(api[_-]?key|token|secret|password)\s*([=:])\s*\S+"),
        r"\1\2***",
    ),
)


def redact(text: str) -> str:
    """Return *text* with API keys and assigned secrets replaced by ``***``."""
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text
