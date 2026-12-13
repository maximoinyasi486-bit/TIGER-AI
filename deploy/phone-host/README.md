# TIGER HOST — Phone Edition

## Purpose

Use the Android phone as the first TIGER AI development host.
This is a limited single-device deployment profile, not a production
multi-user server.

## Current services

- FastAPI: http://127.0.0.1:8000
- Local model server: http://127.0.0.1:11434
- Termux:Boot starts the existing local services.
- Git auto-sync remains on the existing development branch.

## Safety rules

1. Keep API and model services bound to localhost.
2. Never expose port 8000 or 11434 directly to mobile internet.
3. Never commit `.env`, model files, database files, tokens or backups.
4. Keep the developer-only TIGER CLOUD authorization enforced by the API.
5. Do not enable multiple API workers while SQLite is the active database.
6. Keep the phone's model context and concurrency limits conservative.
7. Treat Android battery, thermal throttling, mobile data and sleep behavior
   as availability constraints.

## Remote access limitation

Mobile carriers may use CGNAT and block inbound connections.
A public hostname alone does not make this phone reachable.

Remote access requires a secure outbound tunnel or a network with a
publicly reachable address, plus HTTPS, authentication, rate limits,
logging and a tested recovery process.

No tunnel provider, public hostname or external hosting service is
configured by this phone profile.

## Migration target

The same application should later move to an owned physical server.
Keep configuration in environment variables and persistent application
data separate from deployment scripts. Do not make Android-specific
paths mandatory in application code.

## Preflight

Run:

    bash scripts/tiger-host-preflight.sh

A healthy local API and model do not by themselves prove public access,
multi-user readiness or production security.
