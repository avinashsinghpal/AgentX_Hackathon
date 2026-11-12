# Known Limitations

This document records architectural, functional, and security trade-offs intentionally accepted or scoped for future milestones.

---

## 1. Unverified Registration Emails in Order Ownership Verification

### Context
During order self-linking (`POST /api/v1/buyer/orders/link`), the system checks whether the authenticated buyer's email matches the order's `customer_email` (case-insensitive and trimmed).

### Limitation
Account registration (`POST /api/v1/auth/register/buyer`) does not currently require an out-of-band email verification step (e.g. magic link, OTP, or confirmation email).

### Impact & Mitigation
- A malicious actor who knows a customer's email and order number could theoretically attempt to register an unverified account using that exact email address if that customer has not yet created an account.
- **Mitigation in place**:
  1. Rate limiting prevents brute-forcing order numbers or seller directories.
  2. Failed order linking attempts are audit-logged (capturing buyer ID and seller ID without disclosing order numbers).
  3. Every order link failure emits an identical 404 error envelope with a uniform message (`We could not verify this order. Check the order number and the email address on the order.`) to prevent account/order enumeration.
- **Future Resolution**: Implement mandatory email verification flows (confirmation link / token) upon registration prior to granting order claiming capabilities.

---

## 2. Orders Lacking Customer Email

### Context
Legacy orders or orders ingested from external store channels that lack an associated `customer_email` cannot be claimed via the self-service buyer linking endpoint.

### Resolution
Orders without a recorded `customer_email` must be linked directly by the merchant administrator through the seller customer management dashboard or store synchronization tool.

---

## 3. Demo Mode Localized Copy (`hi.yaml` and `hinglish.yaml`)

### Context
In Demo Mode (`LLM_PROVIDER=scripted`), Hindi Devanagari (`apps/api/app/demo/responses/hi.yaml`) and Roman-script Hinglish (`apps/api/app/demo/responses/hinglish.yaml`) response templates are loaded from YAML alongside `en.yaml` to cover all 50 scenario, intent, summary, and notification keys.

### Limitation
All `en.yaml`, `hi.yaml`, and `hinglish.yaml` templates pass automated structural, slot, zero-emoji, and routing tests, and every seeded/scripted agent reply is recorded transparently with `source = "scripted"`. However, native bilingual human copy review is still pending for phrasing nuance in `hi.yaml` and `hinglish.yaml` (marked `"needs native review"`).


