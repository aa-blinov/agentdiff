from __future__ import annotations

from collections.abc import Iterator

from agentdiff.agents.base import (
    AgentCapabilities,
    BaseCliAdapter,
    PreparedAgent,
    RunContext,
    UnsupportedCapabilityError,
)
from agentdiff.events.model import AgentEvent


class ClaudeCodeAdapter(BaseCliAdapter):
    """Claude Code: detection only in this build.

    The headless flags were NOT verified against a local `claude` binary in the
    development environment, so execute() refuses instead of inventing flags
    (TZ §10: "Не выдумывать CLI-флаги"). Use agent: generic with your own
    verified `claude` command template meanwhile.
    """

    name = "claude-code"
    binary = "claude"

    def capabilities(self) -> AgentCapabilities:
        return AgentCapabilities(
            agent="claude-code",
            auth_methods=["claude subscription / ANTHROPIC_API_KEY (via generic adapter)"],
            notes=(
                "Headless mode unverified without a local claude binary; "
                "use the generic adapter with a verified command."
            ),
        )

    def build_command(self, context: RunContext, prepared: PreparedAgent) -> list[str]:
        return ["claude", context.prompt]

    def execute(self, context: RunContext, prepared: PreparedAgent) -> Iterator[AgentEvent]:
        yield AgentEvent(
            event_type="warning",
            source=self.name,
            payload={"message": "claude-code headless flags not verified; refusing to guess"},
        )
        raise UnsupportedCapabilityError(
            "claude-code headless CLI flags are not verified in this environment; "
            "use the generic adapter with your installed claude CLI command"
        )
