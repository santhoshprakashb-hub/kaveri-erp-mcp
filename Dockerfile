FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY kaveri_mcp ./kaveri_mcp
RUN pip install --no-cache-dir .
CMD ["kaveri-erp-mcp"]
