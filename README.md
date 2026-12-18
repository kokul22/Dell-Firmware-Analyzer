# Dell Firmware Analyzer

Cross-platform Python tooling for analysing Dell TSR collections and reporting hardware and firmware inventory. It does not install firmware. All catalog matches must be validated against exact component identity, supported platforms, prerequisites, release notes, and the Dell update path.

## Data safety
TSR files may contain Service Tags, serial numbers, hostnames, network details, and configuration. Do not commit TSR archives or generated reports.

## Planned capabilities
- Nested TSR archive extraction
- Redfish firmware inventory parsing
- Service Tag and server model detection
- Dell catalog ingestion and evidence-based matching
- CSV/Excel reports
- CLI and local Streamlit interface

Unknown or ambiguous matches must remain Manual verification.
