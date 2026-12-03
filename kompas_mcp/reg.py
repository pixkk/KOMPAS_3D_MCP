"""Tool registry: functions are plain Python; server.py wraps them for MCP (COM thread + error formatting)."""
TOOLS = []


def tool(fn):
    TOOLS.append(fn)
    return fn


def no_com(fn):
    """Mark a tool that must not wait for the COM thread (works while a COM call is blocked)."""
    fn.no_com = True
    return fn
