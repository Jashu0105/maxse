"""Tool registry, schema validation, and safe execution."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator, ValidationError

from maxse.core.cancel import Cancelled, CancelToken
from maxse.models.base import ToolSpec, error_name
from maxse.safety.policy import ToolDenied

RISK_LEVELS: frozenset[str] = frozenset({"read", "write", "destructive", "external", "system"})
MAX_OUTPUT_CHARS = 8000

Handler = Callable[[dict[str, Any], CancelToken], str]


@dataclass(frozen=True)
class Tool:
    """A callable tool with a JSON schema and risk classification."""

    name: str
    description: str
    parameters: dict[str, Any]
    risk: str
    handler: Handler
    sensitive: bool = False

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
        )


def _format_validation_error(err: ValidationError, arguments: Any) -> str:
    if (
        err.validator == "required"
        and isinstance(arguments, dict)
        and isinstance(err.validator_value, list)
    ):
        missing = [str(key) for key in err.validator_value if key not in arguments]
        if missing:
            return f"missing required argument: {', '.join(missing)}"
    path = ".".join(str(part) for part in err.path) if err.path else "arguments"
    return f"argument '{path}' failed the '{err.validator}' check"


class ToolRegistry:
    """Stores tools, validates arguments, and runs handlers safely."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.risk not in RISK_LEVELS:
            raise ValueError(f"Unknown risk level: {tool.risk!r}")
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name!r}")
        Draft202012Validator.check_schema(tool.parameters)
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        if name not in self._tools:
            raise ValueError(f"Tool not registered: {name!r}")
        del self._tools[name]

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def specs(self) -> list[ToolSpec]:
        return [tool.spec() for tool in self._tools.values()]

    def argument_error(self, tool: Tool, arguments: Any) -> str | None:
        validator = Draft202012Validator(tool.parameters)
        errors = sorted(
            validator.iter_errors(arguments),
            key=lambda e: ([str(p) for p in e.path], str(e.validator)),
        )
        if not errors:
            return None
        for err in errors:
            if err.validator == "required":
                return _format_validation_error(err, arguments)
        return _format_validation_error(errors[0], arguments)

    def run(self, tool: Tool, arguments: dict[str, Any], cancel: CancelToken) -> str:
        try:
            output = tool.handler(arguments, cancel)
        except Cancelled:
            raise
        except ToolDenied as exc:
            return f"denied: {exc}"
        except Exception as exc:
            return f"error: {tool.name} failed ({error_name(exc)})"

        if len(output) > MAX_OUTPUT_CHARS:
            return f"{output[:MAX_OUTPUT_CHARS]}\n[output truncated]"
        return output
