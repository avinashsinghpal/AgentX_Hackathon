# SellerResolve Demo Mode

SellerResolve includes a repeatable, production-guarded **Demo Mode** (`DEMO_MODE=true`, `LLM_PROVIDER=scripted`) designed for product walkthroughs and video capture without external LLM latency or nondeterministic prose.

---

## 1. Design Principle: Real Pipeline, Scripted Wording & Pacing

**The real operational pipeline always runs.** Only prose composition and UI pacing are scripted:

1. **What executes for real against PostgreSQL:**
   - Order lookup (`lookup_order`), shipment and tracking history lookup (`lookup_shipment`), and conditional delivery PIN coverage checks (`check_delivery_coverage`).
   - Deterministic policy evaluation (`PolicyEngine`) producing genuine reason codes, eligibility checks, financial limits in minor units (paise), and verification steps (`ActionService`).
   - Merchant approval requests (`ApprovalService`), refund / return / store-credit creation, idempotency keys, notifications, rate limits, CSRF validation, opaque DB sessions, and HMAC-SHA256 hash-chained audit logs (`AuditLogService`).

2. **What is scripted when `LLM_PROVIDER=scripted`:**
   - Language-model wording (`ScriptedResponder` and `ScriptedSummarizer`) drawn from localized YAML templates (`apps/api/app/demo/responses/en.yaml`, `hi.yaml`, and `hinglish.yaml`) across 50 scenario, intent, summary, and notification keys.
   - Slots (`{amount}`, `{order_number}`, `{courier}`, `{awb}`, `{policy_ceiling}`, `{first_name}`, etc.) are populated strictly from real database records, never invented.
   - Artificial UI pacing (`DEMO_PACING_SCALE`) so typing indicators, Investigation timeline steps, and word-by-word SSE streaming are human-readable on video.

3. **Full Transparency in Storage & UI:**
   - Every scripted agent message (`case_messages.source`) and scripted notification (`notifications.source`) is tagged `source = "scripted"` in PostgreSQL (versus `source = "live"` for Gemini-generated copy).
   - Seeded demo records carry `is_demo = true`.
   - Whenever `DEMO_MODE=true` (`NEXT_PUBLIC_DEMO_MODE=true`), an unobtrusive monospace **"Demo environment"** label appears on login pages and portal sidebars.

---

## 2. Production Safety Guards

Demo Mode cannot accidentally reach staging or production:

- **Default off:** `DEMO_MODE` defaults to `false`; `NEXT_PUBLIC_DEMO_MODE` defaults to unset (`false`).
- **Backend startup fail-fast:** When `ENV` is `production`, `prod`, or `staging`, starting FastAPI with `DEMO_MODE=true` or `LLM_PROVIDER=scripted` raises a startup configuration error and refuses to boot.
- **Guarded endpoints:** `/api/v1/auth/demo-personas` and `/api/v1/auth/demo-login` return `404 Not Found` whenever `DEMO_MODE=false` or `ENV` is production-like. Demo personas expose zero passwords in responses.
- **Frontend build guard:** Running `next build` with `ENV=production` (or `staging` / `prod`) and `NEXT_PUBLIC_DEMO_MODE=true` throws an error in `apps/web/next.config.mjs` and fails the build.
- **Static credential & hygiene scanners:** `scripts/check-no-demo-credentials.js`, `scripts/check-no-emoji.js`, `scripts/check-no-stale-provider.js`, and `scripts/check-no-raw-mutating-fetch.js` enforce clean builds.

---

## 3. Configuration Reference

| Variable | Side | Default | Purpose |
| :--- | :--- | :--- | :--- |
| `DEMO_MODE` | Backend (`apps/api`) | `false` | Enables demo seed, `/api/v1/auth/demo-*` routes, and `scripted` provider |
| `LLM_PROVIDER` | Backend (`apps/api`) | `gemini` | `gemini`, `fake`, or `scripted` (accepted only when `DEMO_MODE=true`) |
| `DEMO_PACING_SCALE` | Backend (`apps/api`) | `1.0` | Multiplier for typing (600-1200ms), step (700-1600ms), and streaming speed (35-60 chars/s); set `0` for zero delay in tests |
| `DEMO_LIVE_FALLBACK` | Backend (`apps/api`) | `false` | When `true` and `GEMINI_API_KEY` is configured, routes unmatched free-text chat intents to `GeminiLLMClient` |
| `NEXT_PUBLIC_DEMO_MODE` | Frontend (`apps/web`) | `false` | Shows the 1-click Demo Account Selector on `/login/*` and the `"Demo environment"` chrome label |

---

## 4. Seeding & Resetting Demo Data

From the repository root (`f:\AVINASH\projects\AgentX_Hackathon` or equivalent):

```powershell
# Reset existing demo rows cleanly and re-seed all 8 stores, 13 buyers, 30 INR orders, 11 cases
.\run.ps1 demo-reset

# Seed missing demo rows idempotently (safe to run repeatedly)
.\run.ps1 demo-seed

# Verify counts, INR currency integrity, and cryptographic HMAC audit chains
.\run.ps1 demo-check
```

Dataset totals created by `demo-reset`:
- **8 Seller Personas** (`Kaveri Looms`, `Sahyadri Audio Craft`, `Nilgiri Pantry Co.`, `Deccan Home Studio`, `Aarav Cycle Works` [onboarding], `Vindhya Smart Appliances`, `Malabar Textile House`, `Konkan Spice & Tea`)
- **13 Buyer Personas** spanning English (`en`), Hindi (`hi`), and Hinglish (`hinglish`)
- **30 INR Orders** (all amounts stored in paise and displayed in INR)
- **11 Cases**, **4 Pending/Historical Approvals**, **8 Actions**, and **5 Notifications**

---

## 5. Hackathon Submission Disclosure Paragraph

> **Demo Mode Disclosure:** The walkthrough video uses SellerResolve's Demo Mode (`LLM_PROVIDER=scripted`, `DEMO_MODE=true`), in which only the natural-language phrasing and typing pacing are deterministically templated (`source = "scripted"`). All backend workflows in the video—authentication sessions, CSRF protection, order and shipment lookups, the deterministic Python policy engine, INR refund and return execution, seller 1-click approvals, proactive delay scanning, and the HMAC-SHA256 audit log chain—execute live against PostgreSQL. All merchant names, customer personas, and order records are fictional (`@example.com` / `@example.org`).

