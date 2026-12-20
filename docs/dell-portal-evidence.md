# Operator-supplied Dell Support evidence

DFA can attach details that an operator manually verifies in Dell Support to its existing firmware recommendation rows. This is an optional fallback for evidence the catalog and public Dell driver-details page do not provide; it is not an authenticated Dell API integration.

## Workflow

1. Run DFA and load the TSR plus Lifecycle Controller catalog.
2. Open Dell Support from the TSR view and sign in directly in your browser.
3. Enter the Service Tag on Dell's website and inspect the relevant package page and release notes.
4. Create a local JSON file using the schema below. Record only evidence you personally verified.
5. Upload that JSON in **Import operator-verified Dell Support evidence**.
6. Review the enriched recommendation table and export CSV/JSON.

The imported record is attached only when component name and any supplied installed version, hardware model, hardware part number, and supported-system criteria match the current TSR analysis. Evidence for another server or installed version is ignored.

## JSON schema version 1

```json
{
  "schema_version": 1,
  "evidence": [
    {
      "component": "PERC H965i Front",
      "hardware_model": "PERC H965i Front",
      "hardware_part_number": "",
      "installed_version": "8.14.0.0.18-14",
      "package_name": "Dell PERC firmware package",
      "package_version": "8.19.0.0.18-65",
      "release_date": "2026-11-20",
      "package_id": "operator-verified-package-id",
      "release_id": "operator-verified-release-id",
      "supported_systems": ["PowerEdge R570"],
      "prerequisites": "Copy the prerequisite text from Dell's release notes.",
      "release_notes_url": "https://www.dell.com/support/home/en-in",
      "download_url": "https://downloads.dell.com/FOLDER/package.exe",
      "package_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "verified_on": "2026-12-19"
    }
  ]
}
```

Replace every example value with details actually verified on Dell Support. Every evidence entry must include `component`, `installed_version`, and at least one scope field: `hardware_model`, `hardware_part_number`, or `supported_systems`. The URLs must use HTTPS and a Dell-owned hostname. Do not fabricate package IDs, release IDs, version numbers, dates, or applicability.

`package_sha256` is optional. To enable a package download from imported evidence, provide both `download_url` and the 64-character SHA-256 digest shown by Dell. Hashed evidence downloads are restricted to `downloads.dell.com`. DFA checks the downloaded bytes against the supplied digest and deletes a failed download. The digest is operator-supplied evidence, so verify it against Dell's package page before relying on it. Records without a digest can still attach a portal link. DFA first looks for hashes in the catalog and matching public Dell driver-details page; when neither has a hash, it will not download the package.

## Safety rules

- Never put Dell passwords, OTPs, cookies, browser tokens, or session data in this file.
- Do not include Service Tags, serial numbers, hostnames, or personal data.
- Do not upload TSR archives to this feature or to Dell.
- The evidence file is limited to 1 MB.
- Evidence remains labeled **Operator-verified Dell Support portal** and **Evidence attached - manual verification required**.
- DFA does not change an update candidate to approved and does not install or flash firmware. It can download a direct `downloads.dell.com` package URL when Dell's catalog, Dell's public driver-details page, or imported evidence supplies a SHA-256 digest; the digest check confirms byte equality to that value, not package applicability or safety.
- A manually entered record is an operator assertion. Verify it against the official package page and release notes before relying on it.
- The current version supports one evidence object per recommendation row; create separate files/entries carefully where components differ.
