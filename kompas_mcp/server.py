"""KOMPAS-3D MCP server (stdio)."""
import asyncio
import functools
import traceback

from mcp.server.fastmcp import FastMCP

from . import core
from .reg import TOOLS
from . import tools_generic, tools_doc, tools_2d, tools_spec, tools_shot, tools_edit  # noqa: F401  (register)
try:
    from . import tools_3d  # noqa: F401
except ImportError:
    pass

INSTRUCTIONS = """Controls KOMPAS-3D (COM API7/API5). Typical flow: kompas_connect -> doc_new(drawing) ->
sheet_configure (format, frame/stamp) -> view_create / view_add_projection -> draw_2d / annotate_2d ->
stamp_set -> doc_save_as(.cdw/.pdf). 3D: doc_new(part) -> sketch_begin -> draw_2d -> sketch_end -> extrude.
Units: mm and degrees. Handles ('@h12') reference COM objects; kompas_get/set/call give access to the whole API
(api_search / api_describe / enum_lookup to discover it; enum constants as '#Enum.member')."""

mcp = FastMCP("kompas3d", instructions=INSTRUCTIONS)


def _wrap(fn):
    @functools.wraps(fn)
    async def w(*a, **kw):
        loop = asyncio.get_running_loop()

        def run():
            try:
                return fn(*a, **kw)
            except Exception as e:  # surface readable error to the model
                if core.os.environ.get("KOMPAS_MCP_DEBUG"):
                    traceback.print_exc()
                extra = core.kompas_error()
                more = f" | KOMPAS: [{extra['code']}] {extra['description']}" if extra else ""
                raise RuntimeError(f"{fn.__name__}: {core.fmt_err(e)}{more}") from None

        return await loop.run_in_executor(None if getattr(fn, 'no_com', False) else core.EXECUTOR, run)

    return w


for _f in TOOLS:
    mcp.tool()(_wrap(_f))


def main():
    mcp.run()


if __name__ == "__main__":
    main()
