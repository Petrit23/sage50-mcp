# Sage 50 runs on Windows, so a container can't reach real Sage data. This image serves the bundled
# demo company so MCP directories (e.g. Glama) can start the server and inspect its tools.
# For real use, install the Claude Desktop extension or `pip install sage50-mcp` on the Sage PC.
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE.md ./
COPY src ./src
RUN pip install --no-cache-dir .
ENTRYPOINT ["sage50-mcp"]
CMD ["--demo"]
