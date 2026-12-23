# BRAIN-8

Tier: HIGH

Gate: AGENT-SAFE

Task: 6541

## What

**Door ops reach CRM and Projects** (MCP-P2a, D136). `APPS` in `app_manifests/__init__.py` holds Knowledge only. Each new app manifest declares its ops with a class, and the route of that app checks the viewer. Read task 1438 first

## Done when

An app reads a CRM record and a project task as the viewer. It gets only what that viewer reads in the app. Each write asks by its class
