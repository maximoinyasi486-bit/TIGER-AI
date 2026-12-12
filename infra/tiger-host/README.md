# TIGER HOST Gateway

Self-hosted HTTPS entry point for TIGER AI.

## Architecture

Internet -> TIGER Gateway (Caddy) -> private Docker network -> FastAPI.

The API remains bound to host loopback. Ollama is never published publicly.

## Requirements

- An owned Linux server with Docker Engine and Compose.
- A domain controlled by the TIGER HOST operator.
- DNS A/AAAA records pointing to the server's reachable public IP.
- Inbound TCP ports 80 and 443; UDP 443 is optional for HTTP/3.
- Valid TLS issuance and renewal through ACME.

## Configuration

Set these variables in the server's private `.env`:

- TIGER_PUBLIC_DOMAIN
- TIGER_TLS_EMAIL

Never commit `.env` or private keys.

## Start

From the repository root, after the DNS and server network are ready:

    docker compose -f compose.yaml -f infra/tiger-host/gateway.compose.yaml config
    docker compose -f compose.yaml -f infra/tiger-host/gateway.compose.yaml up -d

The gateway joins the same Compose network as the API. It does not publish
the API or model-server ports.

## Important

This gateway is not intended to run on the Android Termux phone.
A public domain alone does not provide reachability. The server needs a
publicly reachable IP and permitted inbound connectivity.

This is a self-hosted gateway, not a third-party tunnel or hosted proxy.
