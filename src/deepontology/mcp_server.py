"""Read-only MCP server exposing overview, search, get_node and read."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from mcp.server.fastmcp import FastMCP

from .files import read_target
from .i18n import w
from .store import Map
from .views import Session, get_view, overview, run_search

if TYPE_CHECKING:
    from .embed import Embedder, VectorIndex

INSTRUCTIONS = """\
工作区知识地图（只读）：业务节点和关系，上面挂着规则、口径、流程和注意事项，都标明出处。
开始时调用一次 overview，传入完整的任务描述，据此确定要用的文件，不必再逐个目录查找。
任务已写明要用的文件时，直接处理文件即可。缺规定、口径或数据位置时再用 search，一次问一件事；\
提示没有直接对应的内容时就不要换说法重搜。
没有标“待确认”的条目已对照原文核实，可以直接使用。
标“说法不一”的列出了各种说法：写了“暂按”的先照它做，没写的按任务涉及的文件选一种，并在成果里写明；\
会明显改变结果又判断不了时，先问用户。
read 能直接读 Word、PDF、PPT、扫描件和旧版表格，不必先转换；大表用 sql 只取需要的数字。
盘点、归档、核对文件是否齐全时，用 read 列出文件夹，图谱里没有空文件和读不了的文件。
要修改原文件或生成成果时用自己的工具。对话被压缩后可重新调用 overview。"""

OVERVIEW_HELP = (
    "传入完整的任务描述，列出可能要用的文件夹、文件、注意事项和节点。不传则介绍整个工作区。"
)
SEARCH_HELP = "查一个具体问题：返回相关的规则、口径、数据位置、原文片段和文件。几个关键词即可。"
GET_NODE_HELP = """\
查看节点（或关系、业务域）的数据列、条目、关系和文件。多个 ID 用逗号隔开。

about 写明关心的问题，条目多时优先列出相关的。"""
READ_HELP = """\
读文件、段落或列出文件夹。target 是文件路径或段落 ID，支持 Office、PDF、图片和文本。

target 也可以是文件夹（制度/）或通配符（*SOP*、数据/2024*.csv）：列出全部文件，
包括空文件和图谱没有收录的，适合盘点和核对。

表格：小表给出全部行，大表列出各表的列；可用 sheet 指定工作表，或用 sql 取数，例如
sql="SELECT 部门, SUM(金额) FROM t1 GROUP BY 部门"。
几条查询可以一起传，每条以分号结尾并换行。
一起查多个表格：target 每行写一个路径，或用文件夹、通配符，先传 sql="tables" 看表名和列。"""


def vector_index(m: Map, embedder: Embedder | None = None) -> VectorIndex | None:
    """Attach the optional vector index, or return None without the extra."""
    try:
        from .embed import VectorIndex
    except ImportError:
        return None
    return VectorIndex(m, embedder)


def find_root(m: Map) -> Path | None:
    """Use the folder of the build, or the current one if the workspace was moved there."""
    if m.root is not None and m.root.is_dir():
        return m.root
    some = list(m.sources)[:: max(1, len(m.sources) // 20)][:20]
    # The map lies in a folder of the workspace, or the client was started there.
    for folder in (m.path.resolve().parent.parent, Path.cwd()):
        if sum((folder / p).is_file() for p in some) > len(some) / 2:
            return folder
    return None


def create_server(map_path: Path, root: Path | None = None) -> FastMCP:
    """Build a FastMCP server bound to one compiled map."""
    m = Map(map_path, root)
    if root is None:
        m.root = find_root(m)
    vector = vector_index(m)
    # Plain text only: as structured output clients show it as JSON, with every line break escaped.
    server = FastMCP("deepontology", instructions=w(INSTRUCTIONS))

    session = Session()

    @server.tool(name="overview", structured_output=False, description=w(OVERVIEW_HELP))
    def overview_tool(task: str = "") -> str:
        return overview(m, task, vector=vector, session=session)

    @server.tool(structured_output=False, description=w(SEARCH_HELP))
    def search(query: str) -> str:
        return run_search(m, query, vector=vector, session=session)

    @server.tool(structured_output=False, description=w(GET_NODE_HELP))
    def get_node(id: str, about: str = "") -> str:
        return get_view(m, id, about=about, session=session)

    @server.tool(structured_output=False, description=w(READ_HELP))
    def read(target: str, page: int = 1, sheet: str = "", sql: str = "") -> str:
        return read_target(m, target, page, sheet, sql)

    return server


def serve(map_path: Path, root: Path | None = None) -> None:
    """Run the MCP server over stdio."""
    create_server(map_path, root).run()
