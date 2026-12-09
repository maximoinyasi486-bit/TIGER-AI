# TIGER AI Android dashboard shell

This is a lightweight Android WebView client for the existing mobile-first FastAPI dashboard. It does not run an LLM or the backend on the phone. The backend must be deployed separately and reachable over HTTPS.

## Build a debug APK

Requirements: JDK 17, Android SDK Platform 35, Android Build Tools 35.0.0, and Gradle 8.7.

From this directory:

```bash
gradle --no-daemon assembleDebug
```

APK output:

```
app/build/outputs/apk/debug/app-debug.apk
```

## Connect the app

1. Install the debug APK.
2. Enter the HTTPS origin of the deployed TIGER AI backend, for example `https://ai.example.com`.
3. Sign in or create an account in the dashboard.

The URL must be HTTPS and may not contain credentials, a query, a fragment, or a custom path. The app stores the chosen origin locally. It restricts WebView navigation to that same HTTPS origin, blocks mixed content and local file access, enables Android Safe Browsing, and uses the system document picker for dashboard file uploads.

No backend URL, account, password, API key, or provider credential is embedded in the APK. The current app cannot connect until a real HTTPS backend deployment is available.
