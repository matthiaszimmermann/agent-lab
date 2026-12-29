FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM mcr.microsoft.com/devcontainers/python:3.3.4-3.13-bookworm

COPY --from=uv /uv /uvx /usr/local/bin/
