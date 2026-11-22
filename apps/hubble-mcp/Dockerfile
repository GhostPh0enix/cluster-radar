FROM python:3.12-slim-bookworm AS hubble
# BuildKit sets TARGETARCH. Fallback for the legacy builder (no BuildKit).
ARG TARGETARCH=amd64
ARG HUBBLE_VERSION=v1.20.4
ARG HUBBLE_SHA256_AMD64=78ed68bd56d244bf2691ae4ba186d78e87e6814df58573d6de6089d0e5d7ddd8
ARG HUBBLE_SHA256_ARM64=cccecf20e204c0bcbb2635c5efc9672fea0e33a58d01f04e94324caddb572250
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /tmp/hubble
RUN case "$TARGETARCH" in \
      amd64) sha="$HUBBLE_SHA256_AMD64" ;; \
      arm64) sha="$HUBBLE_SHA256_ARM64" ;; \
      *) echo "unsupported arch: $TARGETARCH" >&2; exit 1 ;; \
    esac \
    && f="hubble-linux-${TARGETARCH}.tar.gz" \
    && curl -fsSLO "https://github.com/cilium/hubble/releases/download/${HUBBLE_VERSION}/${f}" \
    && echo "${sha}  ${f}" | sha256sum -c - \
    && tar xzf "$f" hubble \
    && install -m 0755 hubble /usr/local/bin/hubble

FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /usr/local/bin/uv
COPY --from=hubble /usr/local/bin/hubble /usr/local/bin/hubble
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev
RUN useradd --system --uid 10001 --no-create-home app
USER 10001
ENV HOME=/tmp FASTMCP_LOG_ENABLED=false
EXPOSE 8080
CMD ["python", "-m", "hubble_mcp"]
