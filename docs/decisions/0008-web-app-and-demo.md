# ADR 0008: The web app runs the real gateway in memory

**Status:** accepted · **Date:** 2026-12-24

## Context

People should be able to try Sentinel in a browser, and the platform team needs a dashboard. Free web
hosting (Streamlit Community Cloud) starts one program, but Sentinel is a separate web service.

## Decision

1. **The web app starts the real Sentinel inside itself** and hands it requests in memory
   (`ui/gateway.py`). Keys, budgets, protection and logging work exactly as in the service.
2. **Two roles:** app developers try the gateway, the platform team sees the dashboard. People sign in
   with a password (scrypt hash); apps keep using keys.
3. **The dashboard starts with sample traffic** from three invented apps. It is marked in the database,
   named on the page, and never used for measured numbers such as speed.
4. **The demo protects its free allowance:** 15 questions per visit, 400 letters per question, a budget
   of $0.05 a day (paid-plan prices), and a cache of 60 minutes.
5. **"Break the first AI" is real:** Groq gets a wrong key and refuses, so visitors see the real backup.

## Consequences

**Trade-offs**
- Other apps can't call the gateway in the public demo; it has no public API address there. For real
  use, run the service (`uvicorn`) on a server.
- The limit per visit can be avoided by reloading. The daily budget is the real limit.
- The demo accounts have a published password, so nothing private belongs in this database.
