# WIKA Document Hub Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve the visual hierarchy and scanability of the PT Wijaya Karya hub, with links to existing PO Direct Selling, routing, and company data pages.

**Architecture:** Keep the existing Flask/Jinja page and its dedicated billing-document stylesheet. Make the primary data-entry action distinct and align six document cards into a consistent, responsive catalog.

**Tech Stack:** Jinja2, HTML, CSS.

**Spec:** `docs/superpowers/specs/2026-12-01-wika-document-hub-design.md`

## Global Constraints

- Only the `dokumen_presentasi_wika` page is touched; other document pages are unaffected.
- Do not change URLs, access rules, document names, or navigation behavior.
- Do not add dependencies, images, or new descriptive copy.
- Limit implementation to `templates/wika_document_hub.html` and page-specific rules in `static/billing-documents.css`; update only its stylesheet URL version in `templates/index.html` to invalidate browser cache.

## Review Focus

- Partial page permissions: retain the existing `g.allowed_pages` filtering and verify available cards still render independently.
- PO Direct Selling access: show its card only when `po_direct_selling` is in `g.allowed_pages`; retain its current URL, route, and sidebar entry.
- Shared data menus: show routing and each directory card only when its matching key is in `g.allowed_pages`; retain each existing URL and access rule.
- Narrow viewports: preserve the three/two/one-column responsive layout.
- Keyboard navigation: keep a visible focus outline on both the hero action and document links.
- Reduced motion: preserve the existing `prefers-reduced-motion` behavior.
- Existing routes: keep each card's `url_for` target and period parameter unchanged.

---

### Task 1: Refine the WIKA document hub

**Files:**
- Modify: `templates/wika_document_hub.html`
- Modify: `static/billing-documents.css`
- Modify: `templates/index.html` (stylesheet cache version only)

**Interfaces:**
- Keep the existing Jinja context (`g.allowed_pages`, `period`, `url_for`, and `nav_icon`) and all current route keys.

- [x] Add a concise section heading for WIKA documents, PO Direct Selling, routing, and directory links; place each card's arrow consistently at the upper right beside its icon.
- [x] Refine only `.wika-document-hub` styles for spacing, contrast, card hierarchy, and six restrained category accents; retain responsive layout, keyboard focus, and reduced-motion support.
- [x] Add PO Direct Selling, routing, and directory cards as conditional links to existing routes, then review the template and CSS against the Review Focus conditions; keep routes and access filters unchanged.
