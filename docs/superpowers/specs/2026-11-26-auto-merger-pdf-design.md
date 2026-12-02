# PDF Merge Design

## Intent

Improve the existing **Edit PDF → Gabungkan PDF** tool so users can upload PDF files, choose which ones to merge, inspect thumbnails, and set their order before processing. Keep one PDF-related sidebar entry.

## Goals and constraints

- Use PDFs uploaded from the user's computer.
- Provide exactly one file picker with multiple-file selection; do not split the upload into a primary PDF picker and a subsequent-files picker.
- Show uploaded files as a checklist; checked files are included in the result.
- Let users move checked files up or down to define merge order.
- Let users drag and drop cards to reorder files directly; keep up/down controls as an accessible alternative.
- Show one card per uploaded PDF with a thumbnail of its first page, filename, file size, and page count, matching the supplied reference image.
- Recognize document type from text on the first page, including: Surat Pengantar, Invoice, BASTB, Rekap SPJ, BAP, BAOP, Lampiran BASTB, Faktur Pajak, Faktur Barang, Rekap Faktur Barang, and Purchase Order.
- Let users set a sort position for each document type and apply automatic ordering to the selected PDFs.
- Let users correct the detected type on a card; keep unrecognized PDFs after recognized files in their current relative order.
- Keep existing limits: 2–10 PDFs, 10 MB per PDF, and 12 MB total upload.
- Reuse the current PDF merge endpoint and editor rather than creating a second processing path.

## Approaches

- Keep merge selection inside the existing Edit PDF page (chosen: avoids duplicate sidebar entries and reuses the current editor and endpoint).
- Create a separate merger page or endpoint (rejected: duplicates existing PDF editor behavior).
- Detect document types from the first page's text using the existing local PDF.js library (chosen: the title page is the best signal and avoids matching references mentioned in later body text).
- Use OCR over every page (rejected for this change: it adds a large dependency and may still misread scans).

## Implementation calls

Use one multi-file upload picker. Render each file as a card with a first-page thumbnail and metadata, and provide a checkbox, detected/correctable document type, drag-and-drop reordering, and accessible up/down controls. Show an editable order number for every listed type, defaulting to the user's listed sequence and saved in browser localStorage. The **Urutkan otomatis** action orders checked files by detected/corrected type rank; ties and unrecognized files retain their current relative order, with unrecognized files after recognized ones. Use the existing PDF.js library in the browser for first-page text extraction and thumbnails. Submit only checked files in their displayed order. Keep merge output behavior and file validation in the existing PDF processing endpoint.

## Screen sketch

```text
[Pilih beberapa PDF sekaligus]

[x] [first page thumbnail]  filename.pdf       [↑] [↓] [Remove]
                           84.47 KB · 1 page
[ ] [first page thumbnail]  another-file.pdf    [↑] [↓] [Remove]
                           1.2 MB · 8 pages
```
