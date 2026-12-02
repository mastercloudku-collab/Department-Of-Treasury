# PT Wijaya Karya Document Workspace Implementation Plan

> Inline execution approved by the user. Tasks use existing page, worksheet, draft, and PDF-generation patterns.

**Goal:** Add a permission-separated PT Wijaya Karya document hub with isolated invoice rows and document drafts.

**Architecture:** Add a `wika` workspace key to invoice data access and document draft storage while preserving the current workspace as the default. Reuse existing document forms and PDF builders through explicit workspace-aware routes and page aliases.

**Tech Stack:** Flask, SQLite/MySQL/PostgreSQL-compatible database layer, Jinja, existing invoice/document JavaScript.

**Spec:** `docs/superpowers/specs/2026-11-30-wijaya-karya-document-workspace-design.md`

## Global Constraints

- Existing Dokumen Tagihan data, routes, labels, and permissions keep their current behavior.
- PT Wijaya Karya invoice rows and document drafts are stored separately and start empty.
- Company/employee references and PO Direct Selling price source stay shared.
- New page grants are independent of the existing billing-document grants.
- Reuse the current document PDF layouts and generation logic.
- No tests are added or run unless requested; use syntax and focused manual checks only.

## Review Focus

- Existing invoice rows and drafts remain unchanged/readable as the default workspace.
- WIKA data requests cannot read or alter default workspace rows or drafts.
- Document source selection and PDF generation use the same workspace as the selected page.
- New page authorization applies to both page loads and data-changing routes.
- Shared PO pricing and usage balances remain consistent across the existing application.

### Task 1: Add PT Wijaya Karya pages and menu

**Files:** `app.py`, `templates/index.html`, `templates/document_hub.html`, new/reused hub template context.

- Add page IDs for the WIKA hub, invoice input, and six document types.
- Render a peer submenu under Membuat Dokumen with one E-Invoice Wijaya Karya variant.
- Render a WIKA hub with its dedicated invoice input link and six document links.
- Keep page visibility tied to the new independent page IDs.
- Manually inspect rendered menu and hub for both all-menu and restricted access contexts.

### Task 2: Isolate invoice worksheet storage

**Files:** `invoice_items.py`, `po_balances.py`, `templates/invoice_items.html`, `app.py` route context.

- Add a workspace field to worksheet reads/writes/import/export; default all existing routes to the current workspace.
- Create the WIKA worksheet state and row storage without moving existing rows.
- Keep PO balance/price source shared and keep usage accounting global to prevent over-allocation.
- Verify old and WIKA data queries use distinct rows and revisions.

### Task 3: Isolate document drafts and source selection

**Files:** `billing_documents.py`, `templates/billing_documents.html`, `templates/index.html`, `access_policy.py`.

- Add a workspace-aware draft identity while preserving legacy draft keys for the current hub.
- Resolve selected invoice IDs only from the current workspace.
- Route WIKA document aliases through the existing base-kind forms and PDF generators.
- Keep authorization checks based on the new WIKA page keys.
- Manually verify one source selection, save/reload, and PDF route for each document type.

### Task 4: Compatibility and final review

**Files:** changed files from Tasks 1–3.

- Check every route and generated link carries the intended workspace.
- Inspect the complete diff for cross-workspace reads/writes and regressions to the old hub.
- Run syntax checks for modified Python and JavaScript where available; report any unavailable checks.
