"""The providers chassis already knows, with their endpoints.

One table, one place: the wizard offers these presets, the user picks one and pastes a key. The
model list is never here: it is read live from the provider.

Each preset links the provider's own documentation in ``docs``; that page is the source of its
endpoints, and nothing else is cited here.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PresetEndpoint:
    """One address of a provider: a provider can serve the same API from several clusters."""

    id: str
    label: str
    url: str


@dataclass(frozen=True)
class Preset:
    id: str
    label: str
    #: The well-known variable a key can come from when the user leaves the field empty.
    env: str
    docs: str
    endpoints: tuple[PresetEndpoint, ...]


PRESETS: tuple[Preset, ...] = (
    Preset(
        id="deepseek",
        label="DeepSeek",
        env="DEEPSEEK_API_KEY",
        docs="https://api-docs.deepseek.com/",
        endpoints=(
            PresetEndpoint("anthropic", "Anthropic API", "https://api.deepseek.com/anthropic"),
        ),
    ),
    Preset(
        id="glm",
        label="GLM (Z.ai)",
        env="ZAI_API_KEY",
        docs="https://docs.z.ai/devpack/quick-start",
        endpoints=(PresetEndpoint("coding-plan", "Coding Plan", "https://api.z.ai/api/anthropic"),),
    ),
    Preset(
        id="kimi",
        label="Kimi",
        env="KIMI_API_KEY",
        docs="https://www.kimi.com/code/docs/en/",
        endpoints=(PresetEndpoint("coding", "Kimi Code", "https://api.kimi.ai/coding/"),),
    ),
    Preset(
        id="mimo",
        label="MiMo",
        env="MIMO_API_KEY",
        docs="https://platform.xiaomimimo.com/docs/en-US/integration/claudecode",
        endpoints=(
            PresetEndpoint(
                "token-plan-cn", "Token Plan CN", "https://token-plan-cn.xiaomimimo.com/anthropic"
            ),
            PresetEndpoint(
                "token-plan-sgp",
                "Token Plan SGP",
                "https://token-plan-sgp.xiaomimimo.com/anthropic",
            ),
            PresetEndpoint(
                "token-plan-ams",
                "Token Plan AMS",
                "https://token-plan-ams.xiaomimimo.com/anthropic",
            ),
            PresetEndpoint("payg", "Pay as you go", "https://api.xiaomimimo.com/anthropic"),
        ),
    ),
)


def find(preset_id: str) -> Preset | None:
    for preset in PRESETS:
        if preset.id == preset_id:
            return preset
    return None
