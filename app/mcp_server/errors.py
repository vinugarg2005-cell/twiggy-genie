import json

from mcp import types


def result(data: dict, *, error=False) -> types.CallToolResult:
    return types.CallToolResult(
        structuredContent=data,
        content=[types.TextContent(type="text", text=json.dumps(data, ensure_ascii=False))],
        isError=error,
    )


def failure(code: str, message: str, details: dict | None = None) -> types.CallToolResult:
    return result(
        {"ok": False, "error": {"code": code, "message": message, "details": details or {}}},
        error=True,
    )
