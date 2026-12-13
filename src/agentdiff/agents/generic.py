from __future__ import annotations

from agentdiff.agents.base import (
    AgentCapabilities,
    BaseCliAdapter,
    PreparedAgent,
    RunContext,
)


class GenericCliAdapter(BaseCliAdapter):
    """User-supplied CLI command template (argv list, no shell).

    variant.extra.command supports {prompt}, {model}, {workspace} placeholders.
    This is the bring-your-own-agent escape hatch for any coding-agent CLI.
    """

    name = "generic"
    binary = None

    def capabilities(self) -> AgentCapabilities:
        return AgentCapabilities(
            agent="generic",
            supports_model=True,
            # The harness provisions skill files into the workspace/profile for
            # every adapter; a generic command may read them itself.
            supports_skills=True,
            supports_structured_output=True,
            token_usage_available=True,
            supports_cancel=True,
            auth_methods=["external"],
            notes="Token/structure parsing is best-effort JSON from stdout lines.",
        )

    def prepare(self, context: RunContext, variant) -> PreparedAgent:
        command = (variant.extra or {}).get("command")
        if (
            not command
            or not isinstance(command, (list, tuple))
            or not all(isinstance(p, str) for p in command)
        ):
            raise ValueError(
                "generic adapter requires variant.extra.command as a list of strings "
                "(argv, never a shell string)"
            )
        prepared = PreparedAgent(variant=variant)
        prepared.command = self.build_command(context, prepared)
        return prepared

    def build_command(self, context: RunContext, prepared: PreparedAgent) -> list[str]:
        template = list((prepared.variant.extra or {}).get("command", []))
        model = prepared.variant.model or ""
        out = []
        for part in template:
            out.append(
                part.replace("{prompt}", context.prompt)
                .replace("{model}", model)
                .replace("{workspace}", str(context.workspace))
            )
        return out
