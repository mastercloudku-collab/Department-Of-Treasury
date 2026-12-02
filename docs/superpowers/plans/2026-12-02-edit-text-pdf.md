# Edit Text PDF Implementation Plan

> **For agentic workers:** Implement natively in this session; follow the tasks in order.

**Goal:** Add a PDF tool that lets users select real PDF text, delete it, replace it with shorter text, preview the result, and download the modified PDF.

**Architecture:** Add an Edit Text PDF mode to the existing PDF editor page. PDF.js renders selectable text and reports selection geometry; the server uses a locally installed PDF library to remove selected text from content and insert replacement text where possible. Unsupported selections fail without changing the original.

**Tech Stack:** Flask, existing PDF.js bundle, pypdf; PyMuPDF may be added only if needed for true content redaction/replacement.

**Spec:** `docs/superpowers/specs/2026-12-02-edit-text-pdf-design.md`

## Global Constraints

- Support PDFs with selectable text; scanned image PDFs are out of scope.
- Delete or replace actual PDF text; do not hide it under a white rectangle.
- Reuse existing PDF upload limits, local processing, and download conventions.
- Preserve the source unchanged when a requested edit is unsupported.

## Review Focus

- Invalid or malformed selection geometry must be rejected.
- Selections containing no editable text must produce a clear error.
- Replacement text must be constrained and escaped safely.
- Multi-page and rotated page selections must map to PDF coordinates correctly.
- Original PDF remains unchanged on partial failure.

## Files

- Modify `templates/pdf_editor.html` to add the tool beside Document Screening and provide selection/edit controls.
- Modify `static/pdf-editor.js` to render selectable pages, capture selected text and its page geometry, and submit delete/replace operations.
- Modify `static/pdf-editor.css` for the editing controls and selectable preview.
- Modify `pdf_editor.py` to validate edits and produce the changed PDF in memory.
- Modify `requirements.txt` only if a true text-content edit cannot be done with installed libraries.

## Tasks

### Task 1: Add the server-side PDF edit operation

- [ ] Check installed PDF libraries for true text removal/replacement support.
- [ ] Add a focused server handler for the `edit_text` action using the existing upload validation and response pattern.
- [ ] Reject missing/invalid page selections, empty edit requests, unsupported spans, and oversized replacement text without returning a modified file.
- [ ] Verify through direct inspection that deleted text is absent from extracted PDF text and replacement text is extractable.

### Task 2: Add the Edit Text PDF interface

- [ ] Add a menu item immediately beside Document Screening.
- [ ] Show PDF upload, selectable preview, selected-text field, delete and replace actions, and a result preview/download flow.
- [ ] Reuse PDF.js and existing process endpoint; clearly explain when PDF text is not editable.

### Task 3: Integrate and verify the flow

- [ ] Keep edit operations in memory and avoid writing uploaded PDFs to disk.
- [ ] Check menu behavior, selection capture, errors, and download behavior against the spec.
- [ ] Review the diff for unchanged existing tools and no unnecessary dependencies.
