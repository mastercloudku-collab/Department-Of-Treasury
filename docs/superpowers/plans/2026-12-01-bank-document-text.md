# Bank Document Text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Kode/Name/Text table for bank document text, reachable from the WIKA bank presentation menu.

**Architecture:** Register a new page and generic data set, then add it as a permission-filtered second item under Input Data Presentasi Bank.

**Tech Stack:** Flask, Jinja2, existing generic data manager and Excel import/export.

**Spec:** `docs/superpowers/specs/2026-12-01-bank-document-text-design.md`

## Global Constraints

- Use exactly the columns `Kode`, `Name`, `Text`.
- Do not seed the sample B5 row into saved data.
- Keep PDF OCR/scanning for a later integration.
- Keep access filtering and the route out of the general DATA BASE sidebar.

## Review Focus

- New schema initializes through the existing data-set path and does not modify other datasets.
- The new submenu is visible only when the feature page is allowed.
- Generic editing and Excel operations use the `salin_text_dokumen_bank` dataset key.
- Existing Bank Mandiri navigation remains available.

---

### Task 1: Add the bank text worksheet

**Files:**
- Modify: `app.py`
- Modify: `database_items.py`
- Modify: `templates/wika_document_hub.html`
- Modify: `templates/index.html`

**Interfaces:**
- Dataset key: `salin_text_dokumen_bank`
- Display label: `Salin Text Dokumen Bank`
- Columns: `Kode`, `Name`, `Text`

- [x] Register the page with the generic data manager and WIKA navigation state, without adding it to `DATABASE_PAGES`.
- [x] Register the three ordered starter columns.
- [x] Add a permission-filtered submenu under Input Data Presentasi Bank and route it to the generic worksheet.
- [x] Review menu visibility, access registration, and existing Bank Mandiri navigation; do not add PDF OCR.
