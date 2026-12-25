# The official Workspace-Bench image plus a separate Python environment for the graph's MCP server.
# Build the official image first and tag it workspace-bench:local, then:
#   docker build -t workspace-bench-kg:local bench
FROM workspace-bench:local
ARG PIP_INDEX_URL=https://pypi.org/simple
COPY requirements.txt /opt/kg/requirements.txt
RUN python3 -m venv /opt/kg/venv && /opt/kg/venv/bin/pip install -q -i "$PIP_INDEX_URL" -r /opt/kg/requirements.txt
