"""Session settings of an ACP agent: the mode, the model and the effort it advertises."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..acp.jsonrpc import AcpError, AcpProtocolError
from .acp_common import MODE_FALLBACKS, MODE_PLAN, READ_ONLY_MODE, AcpStartError
from .base import EngineConfig
from .profiles.base import HarnessProfile

Request = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
Warn = Callable[[str, str], Awaitable[None]]

EFFORT_ID = "effort"
EFFORT_CATEGORY = "thought_level"


def _choose_mode(modes: dict[str, Any] | None) -> tuple[str | None, bool]:
    """Mode id to use and whether it differs from the agent's current mode."""
    if not isinstance(modes, dict):
        return None, False
    available = [
        mode
        for mode in modes.get("availableModes") or ()
        if isinstance(mode, dict) and isinstance(mode.get("id"), str) and mode["id"]
    ]
    if not available:
        return None, False
    current = modes.get("currentModeId")
    current = current if isinstance(current, str) else None
    if current is not None and not _is_plan({"id": current}):
        return current, False
    for wanted in MODE_FALLBACKS:
        for mode in available:
            if mode["id"] == wanted:
                return wanted, wanted != current
    for mode in available:
        if not _is_plan(mode):
            return mode["id"], mode["id"] != current
    return current, False


def _mode_ids_of(modes: Any) -> tuple[str, ...]:
    if isinstance(modes, dict):
        return tuple(
            item["id"]
            for item in modes.get("availableModes") or ()
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
        )
    if isinstance(modes, (tuple, list, set, frozenset)):
        return tuple(item for item in modes if isinstance(item, str) and item)
    return ()


def agent_mode(
    mode: str, modes: tuple[str, ...], profile: HarnessProfile, *, isolated: bool = False
) -> str:
    """The mode id an agent runs in for a chassis permission mode."""
    if mode != "auto":
        return mode
    ids = _mode_ids_of(modes)
    if not isolated:
        review = profile.review_mode_id(ids)
        if review is not None:
            return review
    if profile.mode_id("acceptEdits", ids) is not None:
        return "acceptEdits"
    return "default"


def _is_plan(mode: dict[str, Any]) -> bool:
    """Plan-like id or name: kept to leave an agent's own plan mode and to pick a read-only mode
    for a session without tools; ``plan`` is no longer a chassis permission mode."""
    name = mode.get("name")
    return mode.get("id") == MODE_PLAN or (isinstance(name, str) and MODE_PLAN in name.lower())


def _config_mode_value(option: dict[str, Any] | None) -> str | None:
    """Mode value to set on a ``mode`` config option, or ``None`` when it offers none."""
    if not isinstance(option, dict):
        return None
    values = _select_values(option)
    for wanted in MODE_FALLBACKS:
        if wanted in values:
            return wanted
    current = option.get("currentValue")
    return current if isinstance(current, str) and current else None


def _select_values(option: dict[str, Any]) -> dict[str, str]:
    """``value -> name`` of a select option, flat or grouped."""
    options = option.get("options")
    if not isinstance(options, list):
        return {}
    values: dict[str, str] = {}

    def add(entry: Any) -> None:
        if not isinstance(entry, dict):
            return
        value = entry.get("value")
        name = entry.get("name")
        if isinstance(value, str) and value:
            values[value] = name if isinstance(name, str) else value

    for entry in options:
        if isinstance(entry, dict) and isinstance(entry.get("options"), list):
            for nested in entry["options"]:
                add(nested)
        else:
            add(entry)
    return values


def _read_only_option_value(option: dict[str, Any] | None) -> str | None:
    """A read-only or plan value of a ``mode`` config option, preferring ``read-only``."""
    if not isinstance(option, dict):
        return None
    values = _select_values(option)
    if READ_ONLY_MODE in values:
        return READ_ONLY_MODE
    for value, name in values.items():
        if _is_plan({"id": value, "name": name}):
            return value
    return None


def find_option(options: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    """The option called *key*; the effort option may also be the ``thought_level`` category."""
    names = {key} | ({EFFORT_CATEGORY, EFFORT_ID} if key == EFFORT_ID else set())
    return next((o for o in options if o.get("id") in names or o.get("category") in names), None)


def _as_bool(value: str | bool) -> bool | None:
    if isinstance(value, bool):
        return value
    lowered = value.strip().lower()
    if lowered in {"true", "1", "yes", "on"}:
        return True
    if lowered in {"false", "0", "no", "off"}:
        return False
    return None


class AcpSettings:
    """Applying the chassis choices to the agent's own modes and config options.

    It holds what ``session/new`` answered (modes, options) and what chassis set; the session
    binds it once the agent has a session id.
    """

    def __init__(
        self,
        config: EngineConfig,
        profile: HarnessProfile,
        *,
        request: Request,
        warn: Warn,
        label: str,
    ) -> None:
        self._config = config
        self._profile = profile
        self._request = request
        self._warn = warn
        self._label = label
        self.permission_mode = config.permission_mode
        #: The agent took the model with the session (profile params), so no option is set for it.
        self.model_in_params = profile.model_in_params(config)
        self.session_id: str | None = None
        self.modes: dict[str, Any] | None = None
        self.options: list[dict[str, Any]] = []
        self.applied: dict[str, str] = {}
        #: Mode changes announced by the agent while a request of ours is in flight.
        self._mode_announcements = 0

    def bind(self, session_id: str | None, answer: dict[str, Any]) -> None:
        """Take the modes and config options of the ``session/new|load|resume|fork`` answer."""
        self.session_id = session_id
        modes = answer.get("modes")
        self.modes = modes if isinstance(modes, dict) else None
        options = answer.get("configOptions")
        self.options = (
            [item for item in options if isinstance(item, dict)]
            if isinstance(options, list)
            else []
        )

    @property
    def reviewed(self) -> bool:
        """Chassis asked for Automatic and the agent's current mode is its reviewer."""
        if self.permission_mode != "auto" or self._config.endpoint:
            return False
        ids = self._available_mode_ids()
        review = self._profile.review_mode_id(ids)
        return review is not None and review == self._current_mode_id()

    def observe(self, update: dict[str, Any]) -> None:
        """Take a mode change the agent announces in a ``session/update``."""
        kind = update.get("sessionUpdate")
        if kind == "current_mode_update":
            mode_id = update.get("currentModeId")
            if isinstance(mode_id, str) and mode_id:
                self._announce_mode(mode_id)
            return
        if kind != "config_option_update":
            return
        options = update.get("configOptions")
        if not isinstance(options, list):
            return
        self.options = [item for item in options if isinstance(item, dict)]
        option = self._find_mode_option()
        value = option.get("currentValue") if option is not None else None
        if isinstance(value, str) and value:
            self._announce_mode(value)

    def _available_mode_ids(self) -> tuple[str, ...]:
        """The advertised mode ids, from ``modes`` or the ``mode`` config option."""
        ids = _mode_ids_of(self.modes)
        if ids:
            return ids
        option = self._find_mode_option()
        return tuple(_select_values(option)) if option is not None else ()

    def _current_mode_id(self) -> str | None:
        """The agent's current mode id, from ``modes`` or the ``mode`` config option."""
        if isinstance(self.modes, dict):
            current = self.modes.get("currentModeId")
            if isinstance(current, str) and current:
                return current
        option = self._find_mode_option()
        if option is not None:
            current = option.get("currentValue")
            if isinstance(current, str) and current:
                return current
        return None

    def _announce_mode(self, mode_id: str) -> None:
        """Record a mode change the agent announced on its own."""
        self._mode_announcements += 1
        self._set_current_mode(mode_id)

    def _set_current_mode(self, mode_id: str) -> None:
        """Record a mode id the agent confirmed, keeping its advertised modes."""
        if isinstance(self.modes, dict):
            self.modes = {**self.modes, "currentModeId": mode_id}
        else:
            self.modes = {"currentModeId": mode_id}

    async def apply(self, *, resumed: bool) -> None:
        """Mode, then model, then the profile's extra options; each awaited.

        A new session fails here when the agent does not advertise a requested setting, before
        any prompt. A resumed session already has its own mode and model, so a setting it does
        not advertise is skipped with a warning notice in the thread instead.
        """
        await self._apply_mode(resumed)
        if self._config.model and not self.model_in_params:
            option = self._find_option("model")
            if option is None:
                await self._setting_skipped(
                    resumed, "model", f"{self._label} advertises no model option"
                )
            else:
                try:
                    await self._set_option(option, self._config.model)
                except AcpStartError as exc:
                    await self._setting_skipped(resumed, "model", str(exc))
        await self._apply_effort()
        for key, value in self._config.config_options.items():
            option = self._find_option(key)
            if option is None:
                await self._setting_skipped(
                    resumed,
                    key,
                    f"{self._label} advertises no config option {key!r} "
                    f"(advertised: {self._option_ids()})",
                )
                continue
            try:
                await self._set_option(option, value, name=key)
            except AcpStartError as exc:
                await self._setting_skipped(resumed, key, str(exc))

    async def _apply_effort(self) -> None:
        """Apply the session's reasoning effort after the model; never fails the start.

        The session choice is a preference, not chassis configuration: a model that does not
        offer the value keeps the agent default and the thread gets a warning notice.
        """
        effort = self._config.effort
        if not effort or effort == "default" or "effort" in self._config.config_options:
            return
        option = self._find_option("effort")
        if option is None:
            await self._warn(
                "effort not applied",
                f"{self._label} advertises no effort option for this model; "
                "keeping the agent default",
            )
            return
        try:
            await self._set_option(option, effort, name="effort")
        except AcpStartError as exc:
            await self._warn("effort not applied", str(exc))

    async def _setting_skipped(self, resumed: bool, name: str, reason: str) -> None:
        """Fail before the first prompt on a new session; warn on a resumed one."""
        if not resumed:
            raise AcpStartError(reason)
        await self._warn(f"{name} not applied on resume", reason)

    async def _apply_mode(self, resumed: bool) -> None:
        """Set the mode through ``session/set_mode`` or the agent's mode config option.

        A session without tools whose profile does not enforce that policy itself (Claude and
        OpenCode do) starts only in a read-only or plan mode; anything else would let the agent
        write the memory notes directly.
        """
        if self._config.no_tools and not self._profile.enforces_no_tools:
            await self._apply_read_only_mode()
            return
        mode = agent_mode(
            self.permission_mode,
            self._available_mode_ids(),
            self._profile,
            isolated=bool(self._config.endpoint),
        )
        if await self._apply_effective_mode(mode):
            return
        mode_id, switch = _choose_mode(self.modes)
        if mode_id is not None:
            if switch:
                await self._switch_mode(mode_id)
            return
        option = self._find_mode_option()
        value = _config_mode_value(option)
        if option is None or value is None:
            return
        if option.get("currentValue") == value:
            return
        try:
            await self._set_option(option, value, name="mode")
        except AcpStartError as exc:
            if not resumed:
                raise
            await self._warn("mode not applied on resume", str(exc))

    async def _apply_read_only_mode(self) -> None:
        """Put a session without tools in a read-only or plan mode, or refuse to start."""
        mode_id = self._read_only_mode_id()
        if mode_id is not None:
            current = self.modes.get("currentModeId") if self.modes is not None else None
            if current != mode_id:
                try:
                    await self._switch_mode(mode_id)
                except AcpError as exc:
                    raise AcpStartError(f"cannot set {mode_id}: {exc}") from exc
            return
        option = self._find_mode_option()
        value = _read_only_option_value(option)
        if option is not None and value is not None:
            if option.get("currentValue") != value:
                await self._set_option(option, value, name="mode")
            return
        raise AcpStartError(
            f"{self._label} has no read-only mode, so it cannot write the memory notes: "
            "choose another agent in Settings > Memory"
        )

    def _read_only_mode_id(self) -> str | None:
        if not isinstance(self.modes, dict):
            return None
        available = [
            mode
            for mode in self.modes.get("availableModes") or ()
            if isinstance(mode, dict) and isinstance(mode.get("id"), str) and mode["id"]
        ]
        for mode in available:
            if mode.get("id") == READ_ONLY_MODE:
                return READ_ONLY_MODE
        for mode in available:
            if _is_plan(mode):
                mode_id = mode.get("id")
                return mode_id if isinstance(mode_id, str) else None
        return None

    async def set_permission_mode(self, mode: str) -> None:
        self.permission_mode = mode
        effective = agent_mode(
            mode,
            self._available_mode_ids(),
            self._profile,
            isolated=bool(self._config.endpoint),
        )
        if await self._apply_effective_mode(effective):
            return
        mode_id, switch = _choose_mode(self.modes)
        if mode_id is not None:
            if switch:
                await self._switch_mode(mode_id)
            return
        # Some agents (OpenCode) advertise the mode as a session config option, not as modes.
        option = self._find_mode_option()
        value = _config_mode_value(option)
        if option is None or value is None:
            return
        await self._set_option(option, value, name="mode")

    async def set_effort(self, effort: str) -> None:
        option = self._find_option("effort")
        if option is None:
            raise AcpProtocolError(
                f"{self._label} advertises no effort option for this model "
                f"(options: {self._option_ids()})"
            )
        await self._set_option(option, effort, name="effort")

    async def _apply_effective_mode(self, mode: str) -> bool:
        """Apply the chosen mode; a review mode the agent refuses falls back to today's mode."""
        try:
            if await self._profile_mode(mode):
                return True
        except (AcpError, AcpStartError):
            ids = self._available_mode_ids()
            review = None if self._config.endpoint else self._profile.review_mode_id(ids)
            if review is None or mode != review:
                raise
            fallback = agent_mode(self.permission_mode, ids, self._profile, isolated=True)
            return await self._profile_mode(fallback)
        return False

    async def _profile_mode(self, mode: str) -> bool:
        """Switch to the id the harness profile names for *mode*; ``False`` when it names none."""
        ids = self._available_mode_ids()
        mode_id = self._profile.mode_id(mode, ids)
        if mode_id is None and mode == self._profile.review_mode_id(ids):
            mode_id = mode
        if mode_id is None:
            return False
        if _mode_ids_of(self.modes) and isinstance(self.modes, dict):
            current = self.modes.get("currentModeId")
            if current != mode_id:
                await self._switch_mode(mode_id)
            return True
        option = self._find_mode_option()
        if option is None:
            return False
        await self._set_option(option, mode_id, name="mode")
        return True

    async def _switch_mode(self, mode_id: str) -> None:
        before = self._mode_announcements
        await self._request("session/set_mode", {"sessionId": self.session_id, "modeId": mode_id})
        if self._mode_announcements == before:
            self._set_current_mode(mode_id)

    def _find_mode_option(self) -> dict[str, Any] | None:
        for option in self.options:
            if option.get("category") == "mode" or option.get("id") == "mode":
                return option
        return None

    def _find_option(self, key: str) -> dict[str, Any] | None:
        return find_option(self.options, key)

    def _option_ids(self) -> str:
        ids = [str(option.get("id")) for option in self.options if option.get("id")]
        return ", ".join(ids) if ids else "none"

    def _remember(self, option_id: str, value: str) -> None:
        """Record a setting for the run meta; the model already has its own field."""
        if option_id != "model":
            self.applied[option_id] = value

    async def _set_option(
        self, option: dict[str, Any], value: str | bool, *, name: str | None = None
    ) -> None:
        option_id = option.get("id")
        label = name or str(option_id)
        if not isinstance(option_id, str) or not option_id:
            raise AcpStartError(f"{self._label} advertised a config option without an id")
        if option.get("type") == "boolean":
            boolean = _as_bool(value)
            if boolean is None:
                raise AcpStartError(f"{label} is a boolean option; {value!r} is not")
            if option.get("currentValue") is boolean:
                self._remember(option_id, "true" if boolean else "false")
                return
            params: dict[str, Any] = {
                "sessionId": self.session_id,
                "configId": option_id,
                "type": "boolean",
                "value": boolean,
            }
            applied = "true" if boolean else "false"
        else:
            values = _select_values(option)
            if not values:
                raise AcpStartError(f"{label} is not a select option")
            if not isinstance(value, str) or value not in values:
                raise AcpStartError(
                    f"{label}: {value!r} is not offered by {self._label} "
                    f"(offered: {', '.join(values)})"
                )
            if option.get("currentValue") == value:
                self._remember(option_id, value)
                if option.get("category") == "mode" or option_id == "mode":
                    self._set_current_mode(value)
                return
            params = {
                "sessionId": self.session_id,
                "configId": option_id,
                "value": value,
            }
            applied = value
        before = self._mode_announcements
        try:
            answer = await self._request("session/set_config_option", params)
        except AcpError as exc:
            raise AcpStartError(f"cannot set {label}: {exc}") from exc
        self._remember(option_id, applied)
        options = answer.get("configOptions")
        if isinstance(options, list):
            self.options = [item for item in options if isinstance(item, dict)]
        if option.get("category") == "mode" or option_id == "mode":
            response_mode = None
            if isinstance(options, list):
                response_option = next(
                    (
                        item
                        for item in self.options
                        if item.get("category") == "mode" or item.get("id") == "mode"
                    ),
                    None,
                )
                current = response_option.get("currentValue") if response_option else None
                if isinstance(current, str) and current:
                    response_mode = current
            if response_mode is not None:
                self._set_current_mode(response_mode)
            elif self._mode_announcements == before:
                self._set_current_mode(applied)
