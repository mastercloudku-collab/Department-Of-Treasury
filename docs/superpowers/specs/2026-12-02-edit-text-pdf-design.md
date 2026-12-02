# Edit Text PDF

## Intent and goals

Add an **Edit Text PDF** tool beside **Document Screening** in the PDF tools page. It lets users select text in a text-based PDF, delete the selection, or replace it with shorter/new text, then preview and download the edited PDF.

## Constraints and non-goals

- This first version supports PDFs whose text can be selected; scanned/image-only PDFs are out of scope.
- Edits must change PDF text content, not hide it with a white rectangle.
- Existing PDF upload limits, local processing, and download conventions should be reused.
- A text edit may affect spacing or layout depending on the PDF's font and encoding.

## Approaches

- **Delete/replace selected text in the PDF content:** chosen. Provides the requested real content edit, with both delete and replacement actions.
- Cover text visually with a redaction rectangle: rejected because the user explicitly wants the text removed from content.
- Rebuild pages from OCR: rejected for this scope; it targets scanned PDFs and can change document layout.

## Design

Place a new **Edit Text PDF** item immediately to the right of **Document Screening**. Let the user upload a PDF, select text, choose delete or replacement text, preview the result, and download it. Keep edits in memory during the request and reuse the existing PDF editor page's validation and security conventions. The implementation may use the project's installed PDF libraries; do not add a dependency unless existing tools cannot perform true content edits.

## Open implementation choices

The builder decides how to map the browser text selection to PDF text spans and how to handle unsupported encodings. If a selection cannot be edited safely, report that clearly and leave the original unchanged.
