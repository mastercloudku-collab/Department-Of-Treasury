# Bank PDF scan OCR engine design

## Intent

Keep scanned bank PDFs readable while preventing an OCR engine crash from
terminating the Flask server. The current RapidOCR/ONNX Runtime call runs in
the server process; Windows logged Python crashing in `MSVCP140.dll` with an
access violation immediately after RapidOCR initialized.

## Goals

- Keep the application's OCR flow and existing field parsing/storage behavior.
- Move OCR execution out of the Flask process.
- Keep Python as the application's integration language.

## Non-goals and constraints

- This does not promise a pure-Python OCR engine or remove every native
  dependency. Mature OCR engines use native code.
- Tesseract must be installed separately and may still require a native runtime.
- Do not send bank PDFs to a hosted OCR service.

## Approaches

- **Python wrapper around a separate Tesseract process (selected):** use
  `pytesseract` to invoke the Tesseract executable. A Tesseract crash is
  isolated from Flask. This keeps the Python application interface but adds an
  external engine installation requirement and does not guarantee removal of
  Visual C++ runtime needs.
- **Browser JavaScript/WebAssembly OCR:** retains local processing and avoids
  the app's Windows native runtime dependency, but adds a substantial browser
  OCR engine and changes where OCR runs.
- **Digital PDFs only:** removes image OCR dependencies, but no longer scans
  image-only PDFs.

## Proposed implementation

Replace RapidOCR/ONNX Runtime with `pytesseract` calls against the rendered
page images. Keep PDF parsing, progress updates, row parsing, and database
storage intact. Detect a missing Tesseract executable and show a specific
setup message. Update the upload error text so a generic network error does
not claim that Visual C++ is necessarily the cause.

## Approval needed

Approve the selected Python wrapper approach with its separate native
Tesseract installation requirement, or choose browser OCR / digital-PDF-only
instead.
