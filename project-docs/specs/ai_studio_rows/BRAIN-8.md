# BRAIN-8

Tier: HIGH

Gate: AGENT-SAFE

Task: 6541

## What

**Door ops reach CRM and Projects** (MCP-P2a, D136). `APPS` in `app_manifests/__init__.py` holds Knowledge only. Each new app manifest declares its ops with a class, and the route of that app checks the viewer. BRAIN-8a, 8b and 8c hold the parts. Outside agents stay with MCP-P2a (task 866)

## Done when

An app reads a CRM record and a project task as the viewer. It gets only what that viewer reads in the app. Each write asks by its class
