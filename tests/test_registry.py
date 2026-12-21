"""Tests for ToolRegistry validation, execution, error hiding, and truncation."""

from __future__ import annotations

from typing import Any

import pytest
from jsonschema import SchemaError

from maxse.core.cancel import Cancelled, CancelToken
from maxse.safety.policy import ToolDenied
from maxse.tools.registry import MAX_OUTPUT_CHARS, Tool, ToolRegistry


def _sample_tool() -> Tool:
    def _handler(args: dict[str, Any], _cancel: CancelToken) -> str:
        return f"count={args['count']}"

    return Tool(
        name="sample",
        description="Sample tool.",
        parameters={
            "type": "object",
            "properties": {
                "count": {"type": "integer"},
                "label": {"type": "string"},
            },
            "required": ["count", "label"],
            "additionalProperties": False,
        },
        risk="read",
        handler=_handler,
    )


def test_valid_and_invalid_arguments_never_repeat_values() -> None:
    reg = ToolRegistry()
    tool = _sample_tool()
    reg.register(tool)

    assert reg.argument_error(tool, {"count": 3, "label": "ok"}) is None

    missing = reg.argument_error(tool, {})
    assert missing == "missing required argument: count, label"

    secret_val = "SECRET-VALUE-123"
    bad_type = reg.argument_error(tool, {"count": secret_val, "label": "ok"})
    assert bad_type == "argument 'count' failed the 'type' check"
    assert secret_val not in bad_type

    unexpected = reg.argument_error(tool, {"count": 1, "label": "ok", "extra": secret_val})
    assert unexpected == "argument 'arguments' failed the 'additionalProperties' check"
    assert secret_val not in unexpected


def test_unknown_tool_returns_none() -> None:
    reg = ToolRegistry()
    assert reg.get("nope") is None


def test_unregister_removes_tool_and_unknown_raises_value_error() -> None:
    reg = ToolRegistry()
    tool = _sample_tool()
    reg.register(tool)
    assert reg.get("sample") is tool
    assert [spec.name for spec in reg.specs()] == ["sample"]

    reg.unregister("sample")
    assert reg.get("sample") is None
    assert reg.specs() == []

    # Re-registering after unregister succeeds.
    reg.register(tool)
    assert reg.get("sample") is tool

    with pytest.raises(ValueError, match="not registered"):
        reg.unregister("nope")


def test_bad_registrations_are_refused() -> None:
    reg = ToolRegistry()
    tool = _sample_tool()
    reg.register(tool)

    with pytest.raises(ValueError, match="Duplicate|already registered"):
        reg.register(tool)

    bad_risk = Tool(
        name="bad_risk",
        description="Bad risk.",
        parameters={"type": "object", "properties": {}},
        risk="magical",
        handler=lambda _a, _c: "ok",
    )
    with pytest.raises(ValueError, match="Unknown risk level"):
        reg.register(bad_risk)

    bad_schema = Tool(
        name="bad_schema",
        description="Bad schema.",
        parameters={"type": "not-a-json-type"},
        risk="read",
        handler=lambda _a, _c: "ok",
    )
    with pytest.raises(SchemaError):
        reg.register(bad_schema)


def test_handler_failure_hides_message_and_handles_denial_and_cancel() -> None:
    reg = ToolRegistry()

    def _boom(_args: dict[str, Any], _cancel: CancelToken) -> str:
        raise RuntimeError("sensitive internal detail /Users/secret")

    def _deny(_args: dict[str, Any], _cancel: CancelToken) -> str:
        raise ToolDenied("outside allowed folders")

    def _cancel(_args: dict[str, Any], cancel: CancelToken) -> str:
        cancel.cancel()
        cancel.check()
        return "unreachable"

    boom_tool = Tool(
        name="boom",
        description="Fails.",
        parameters={"type": "object", "properties": {}},
        risk="read",
        handler=_boom,
    )
    deny_tool = Tool(
        name="deny",
        description="Denied.",
        parameters={"type": "object", "properties": {}},
        risk="read",
        handler=_deny,
    )
    cancel_tool = Tool(
        name="canceller",
        description="Cancels.",
        parameters={"type": "object", "properties": {}},
        risk="read",
        handler=_cancel,
    )

    err = reg.run(boom_tool, {}, CancelToken())
    assert err == "error: boom failed (RuntimeError)"
    assert "sensitive internal detail" not in err

    assert reg.run(deny_tool, {}, CancelToken()) == "denied: outside allowed folders"

    with pytest.raises(Cancelled):
        reg.run(cancel_tool, {}, CancelToken())


def test_long_output_is_truncated() -> None:
    reg = ToolRegistry()
    long_tool = Tool(
        name="long",
        description="Long output.",
        parameters={"type": "object", "properties": {}},
        risk="read",
        handler=lambda _a, _c: "x" * (MAX_OUTPUT_CHARS + 500),
    )
    out = reg.run(long_tool, {}, CancelToken())
    assert out.endswith("\n[output truncated]")
    assert len(out) == MAX_OUTPUT_CHARS + len("\n[output truncated]")
