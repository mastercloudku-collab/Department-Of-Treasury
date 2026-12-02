document.getElementById('print-file').addEventListener('click', () => window.print());
if (document.currentScript.hasAttribute('data-auto-print')) {
  window.addEventListener('load', () => window.print(), {once: true});
}
