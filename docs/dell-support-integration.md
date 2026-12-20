# Dell Support and TechDirect enrichment

## Purpose

This document defines a safe integration boundary for adding Dell-authoritative support context to DFA. It is a design note, not a claim that an authenticated firmware-download API is currently available to the application.

## What is available today

1. **Dell Lifecycle Controller catalog (current DFA source).** DFA can download or parse the public Dell catalog and compare its software-component metadata against TSR inventory. This remains the primary firmware package discovery source.
2. **TechDirect APIs.** Dell documents REST APIs secured with HTTPS and OAuth. The published API set includes Warranty Management, Technical Support Requests, and Self-Dispatch Support Requests. Access is enrolled and managed from the organization's TechDirect API dashboard; Dell supplies the relevant SDKs and API details after enrollment.
3. **TechDirect custom update catalogs.** Dell documents a portal capability for administrators to curate catalogs of BIOS, driver, firmware, and application updates for managed devices. The public documentation describes the portal workflow; it does not establish a generally available endpoint for DFA to query firmware applicability or release notes.
4. **Public Dell driver-details pages and package release notes.** When a Lifecycle catalog candidate has a package ID but no SHA-256, DFA reads the public driver-details page for that ID and accepts a digest only when it appears in the download block for the exact package filename. This lookup sends no Service Tag or inventory. Authenticated pages are not accessed or scraped, and the lookup is not treated as a firmware applicability API.

## Important distinction

A Dell account by itself does not prove that an API subscription, client credentials, permissions, or firmware-specific API is enabled. The currently documented TechDirect API list establishes warranty and support-workflow capabilities; it does not establish a supported API that returns the latest firmware package for a Service Tag or validates a component's firmware compatibility.

Therefore:
- Do not use warranty entitlement as firmware compatibility evidence.
- Do not treat an as-shipped configuration as proof of current installed hardware.
- Do not assume a TechDirect custom catalog is available through a public API.
- Do not automate login, bypass MFA, store user passwords, or call undocumented endpoints.
- Never upload TSR files or their embedded Service Tags, serial numbers, hostnames, or inventory to Dell or another service unless the operator explicitly configures and authorizes that data transfer.

## Proposed provider boundary

Keep the existing catalog parser independent from account-specific enrichment. A future provider should return normalized, provenance-bearing evidence and must be optional:

- `source`: Dell public catalog, TechDirect API, Dell Support page, or operator-supplied custom catalog.
- `retrieved_at_utc`: retrieval timestamp.
- `asset_reference`: local opaque asset key; avoid persisting Service Tags in shared reports.
- `component_identity`: manufacturer, model, part number, revision, and device family where provided.
- `package_identity`: Dell package ID, release ID, version, package path, release date, and criticality where provided.
- `applicability_evidence`: explicit supported server models and component identifiers, preserving the original Dell evidence.
- `prerequisites`: minimum versions, intermediate update requirements, OS constraints, and reboot requirements where documented.
- `evidence_url`: official Dell reference or package release-note URL.

Every field should be optional and retain its source. Missing evidence must remain missing; do not fill it with assumptions.

## Safe matching and presentation rules

1. Match platform firmware (such as BIOS and iDRAC) to explicit server-model applicability.
2. Match device firmware to the exact component model or part number, and revision when Dell publishes it.
3. Compare versions only when their formats are safely understood. Opaque versions require manual review.
4. Show the evidence source and retrieval date alongside each candidate.
5. Keep candidate status as **Manual verification** until exact applicability, prerequisites, release notes, and deployment path have been checked.
6. Never flash, stage, install, or trigger a firmware update. DFA remains read-only.

## What an administrator can provide for a future integration

- Confirmation that the organization has TechDirect access and which API products are enabled.
- Dell-issued API documentation/SDK for the enabled service.
- OAuth client credentials supplied through local environment variables or a secret manager (never committed or pasted into chat).
- An approved, non-sensitive sample response with Service Tags and personal data removed.

Do not request credentials until a documented API is confirmed to provide data DFA actually needs. If the only enabled API is warranty management, it can be considered as a separate warranty-enrichment feature, not as a firmware recommendation source.

## Official Dell references

- [TechDirect APIs and enrollment](https://www.dell.com/support/contents/en-us/article/product-support/self-support-knowledgebase/technologies-and-tools/techdirect/self-dispatch-and-apis)
- [Manage custom update catalogs in TechDirect](https://www.dell.com/support/kbdoc/en-in/000191857/manage-custom-update-catalogs)
- [Dell Technologies Developer portal](https://developer.dell.com/apis/)
