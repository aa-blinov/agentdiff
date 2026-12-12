from __future__ import annotations

from agentdiff.agents.base import (
    AgentCapabilities,
    BaseCliAdapter,
    PreparedAgent,
    RunContext,
)


class OpenCodeAdapter(BaseCliAdapter):
    """OpenCode CLI adapter.

    Command shape verified against the installed binary via `opencode run --help`:
      opencode run --format json --auto --model <provider/model> <message>
    The subprocess cwd is the run workspace. MCP servers and skills are supplied
    through user config files (variant.config_files), e.g. opencode.json / skill dirs.
    """

    name = "opencode"
    binary = "opencode"

    def capabilities(self) -> AgentCapabilities:
        return AgentCapabilities(
            agent="opencode",
            supports_model=True,
            supports_reasoning=True,
            supports_skills=True,
            supports_mcp=True,
            supports_structured_output=True,
            token_usage_available=True,
            cost_reporting=True,
            supports_cancel=True,
            auth_methods=["opencode auth (subscription)", "api-key env per provider"],
            notes=(
                "Reasoning effort via model variant suffix (provider/model#variant). "
                "Skills/MCP via config files overlaid by the variant (config_files)."
            ),
        )

    def build_command(self, context: RunContext, prepared: PreparedAgent) -> list[str]:
        cmd = ["opencode", "run", "--format", "json", "--auto"]
        model = prepared.variant.model
        if prepared.variant.reasoning_effort and model:
            model = f"{model}#{prepared.variant.reasoning_effort}"
        if model:
            cmd += ["--model", model]
        cmd.append(context.prompt)
        return cmd
