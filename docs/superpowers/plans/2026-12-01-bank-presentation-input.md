# Bank Presentation Input Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Bank Mandiri presentation data worksheet reachable through Input Data Presentasi Bank in the WIKA hub.

**Architecture:** Register one private-to-the-hub dataset with the existing generic data manager and its Excel/CRUD behavior. Add a permission-filtered expandable menu to the WIKA document hub that links to the dataset page.

**Tech Stack:** Flask, Jinja2, SQLite/MariaDB/PostgreSQL data layer, existing generic data table and Excel import/export.

**Spec:** `docs/superpowers/specs/2026-12-01-bank-presentation-input-design.md`

## Global Constraints

- Keep the exact 21 data columns and order from the spec; `No.` is a display row number.
- Show the Bank Mandiri submenu only when `bank_mandiri_presentasi` is in `g.allowed_pages`.
- Keep the dataset page out of the general DATA BASE sidebar; reach it from the WIKA hub submenu.
- Reuse existing generic CRUD and Excel behavior; do not add dependencies or custom storage endpoints.

## Review Focus

- Dataset initialization: new installs and existing databases initialize the new schema without changing existing data.
- Partial permissions: users without the dataset permission do not see the parent/submenu and cannot open the page.
- Wide table: all 21 columns remain available through the existing horizontal-scroll table and exports.
- Existing navigation: WIKA hub and all existing database/sidebar routes remain unchanged.
- User data: creating an empty dataset must not migrate or overwrite other datasets.

---

### Task 1: Register the Bank Mandiri data page and hub submenu

**Files:**
- Modify: `app.py`
- Modify: `database_items.py`
- Modify: `templates/index.html`
- Modify: `templates/wika_document_hub.html`
- Modify: `static/billing-documents.css`

**Interfaces:**
- Dataset key: `bank_mandiri_presentasi`
- Display label: `BANK MANDIRI`
- Columns: exact ordered list in the Spec.

- [x] Register the page in the module/access list and generic data manager without adding it to `DATABASE_PAGES`.
- [x] Register its ordered starter columns so the existing generic storage initializes them.
- [x] Route the page through `database_items.html`, keep the document navigation active, and make the standard add-data action available.
- [x] Add a permission-filtered expandable parent menu in the WIKA hub with a BANK MANDIRI link; scope its styling to that hub.
- [x] Review access, schema initialization, navigation, and wide-table behavior against the Review Focus items.
