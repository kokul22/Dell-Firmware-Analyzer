# Regular Dell Support account: browser-assisted workflow

## What this integration does

DFA can open Dell's official Support home page in the operator's browser. The operator can sign in with their regular Dell account, enter the Service Tag directly on Dell's site, and inspect the product's Drivers & Downloads, warranty, support history, manuals, and related product information.

Dell documents the Service Tag workflow on its Support site. A regular account can be used for this human-operated workflow; it does **not** grant DFA a documented programmatic firmware API.

## What it does not do

- DFA does not collect or store Dell account credentials, passwords, OTPs, cookies, or browser tokens.
- DFA does not submit the Service Tag to Dell automatically.
- DFA does not scrape authenticated portal pages or call undocumented endpoints.
- DFA does not claim that a Dell account exposes firmware compatibility APIs.
- DFA does not install, stage, or flash firmware.

The Service Tag remains inside the local TSR and is entered by the operator directly into Dell's official website only if the operator chooses to do so.

## Why the integration is browser-assisted

Dell's public TechDirect API documentation describes Warranty Management, Technical Support Request, and Self-Dispatch APIs using HTTPS and OAuth, with enrollment and API permissions managed in TechDirect. It does not document a general firmware recommendation API that accepts a Service Tag and returns component-level firmware compatibility. A regular Dell login therefore supports manual portal research, not an assumed API integration.

## Operator workflow

1. Run DFA locally and parse the TSR.
2. Select **Open Dell Support** in the application.
3. Sign in to Dell in the browser if needed.
4. Enter the Service Tag directly on Dell Support.
5. Open Drivers & Downloads for the identified product and review BIOS, iDRAC, PERC, NIC, and drive packages as applicable.
6. Compare the portal's model applicability, package version, release notes, prerequisites, and supported deployment path with DFA's candidate report.
7. Keep the candidate as **Manual verification** until the evidence is recorded and reviewed.

DFA's existing Lifecycle Controller catalog remains the automated, machine-readable firmware source. Portal findings are human-reviewed evidence until Dell provides a documented and authorized API suitable for automation.

## Official references

- Dell Support home: https://www.dell.com/support/home
- Dell's Service Tag and Support workflow: https://www.dell.com/support/contents/en-in/videos/videoplayer/how-to-locate-the-service-tag/6337931594112
- TechDirect APIs and enrollment: https://www.dell.com/support/contents/en-us/article/product-support/self-support-knowledgebase/technologies-and-tools/techdirect/self-dispatch-and-apis
- Manage custom update catalogs: https://www.dell.com/support/kbdoc/en-in/000191857/manage-custom-update-catalogs
