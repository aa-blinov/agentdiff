from __future__ import annotations

from agentdiff.agents.base import (
    AgentCapabilities,
    BaseCliAdapter,
    PreparedAgent,
    RunContext,
)


class CodexAdapter(BaseCliAdapter):
    """Muse adapter.

    Command shape verified against the installed binary via `codex exec --help`:
      codex exec --json -m <model> -C <workspace> -s workspace-write <prompt>
    Reasoning effort uses the documented `-c model_reasoning_effort=...` override.
    MCP servers/skills are supplied through user config files overlaid by the variant.
    """

    name = "codex"
    binary = "codex"

    def capabilities(self) -> AgentCapabilities:
        return AgentCapabilities(
            agent="codex",
            supports_model=True,
            supports_reasoning=True,
            supports_skills=True,
            supports_mcp=True,
            supports_structured_output=True,
            token_usage_available=True,
            cost_reporting=False,
            supports_cancel=True,
            auth_methods=["codex login (ChatGPT)", "OPENAI_API_KEY"],
            notes="Skills/MCP via codex config files overlaid by the variant (config_files).",
        )

    def build_command(self, context: RunContext, prepared: PreparedAgent) -> list[str]:
        cmd = [
            "codex",
            "exec",
            "--json",
            "-C",
            str(context.workspace),
            "-s",
            "workspace-write",
        ]
        if prepared.variant.model:
            cmd += ["-m", prepared.variant.model]
        if prepared.variant.reasoning_effort:
            cmd += ["-c", f'model_reasoning_effort="{prepared.variant.reasoning_effort}"']
        cmd.append(context.prompt)
        return cmd
