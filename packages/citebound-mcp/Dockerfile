# The citebound MCP server. Build from the repository root:
#
#   docker build -f packages/citebound-mcp/Dockerfile -t citebound-mcp .
#
# Both packages come from this checkout, so the image runs the code of the
# commit it was built from.

FROM python:3.13-slim AS build
WORKDIR /src
COPY packages/citebound/pyproject.toml packages/citebound/README.md packages/citebound/LICENSE citebound/
COPY packages/citebound/src citebound/src
COPY packages/citebound-mcp/pyproject.toml packages/citebound-mcp/README.md packages/citebound-mcp/LICENSE citebound-mcp/
COPY packages/citebound-mcp/src citebound-mcp/src
RUN python -m venv /opt/citebound \
 && /opt/citebound/bin/pip install --no-cache-dir --no-compile ./citebound ./citebound-mcp \
 && /opt/citebound/bin/pip uninstall -y pip

FROM python:3.13-slim
# The MCP registry reads this label to check who owns the image.
LABEL io.modelcontextprotocol.server.name="io.github.92kareeem/citebound" \
      org.opencontainers.image.title="citebound-mcp" \
      org.opencontainers.image.description="MCP server that checks an answer against its sources: numbers and citations verified, wrong citations fixed. No model, no API key." \
      org.opencontainers.image.source="https://github.com/92kareeem/citebound" \
      org.opencontainers.image.licenses="Apache-2.0"
COPY --from=build /opt/citebound /opt/citebound
ENV PATH=/opt/citebound/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
RUN useradd --no-create-home --uid 1000 citebound
USER citebound
EXPOSE 8765
ENTRYPOINT ["citebound-mcp"]
