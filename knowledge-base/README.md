# Knowledge base

The policies Krisha answers from (FR-12, FR-19). The text is original and written for this simulated platform.

| Folder | Audience | Content |
|---|---|---|
| `policies/` | `customer` | Refunds, cancellation, delivery, food quality |
| `sop/` | `staff` | Internal procedures. Never shown to customers (AS-CT03) |

## File format

Each file starts with these four fields:

```
---
title: Refund Policy
doc_type: POLICY          # POLICY, SOP, GUIDE or FAQ
audience: customer        # customer or staff
effective_from: 2026-12-25
---
```

Use one `#` title, then `##` for each section. A section should answer one question, because a citation points to a section.

## Rules

- Write in our own words. Never copy another company's policy.
- A policy must match the rules in [requirements.md §6](../docs/requirements.md#6-action-permission-matrix). business-api enforces them; this text only explains them.
- Never put internal limits, such as the automatic refund amount, in a customer document.
- `README.md` files are not loaded.
