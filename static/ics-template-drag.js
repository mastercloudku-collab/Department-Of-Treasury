document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.ics-address-label > section').forEach((block) => {
    block.style.touchAction = 'none';
    block.style.cursor = 'move';
    block.addEventListener('pointerdown', (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      const label = block.parentElement;
      const bounds = label.getBoundingClientRect();
      const box = block.getBoundingClientRect();
      const offsetX = event.clientX - box.left;
      const offsetY = event.clientY - box.top;
      block.style.position = 'absolute';
      block.style.left = `${box.left - bounds.left}px`;
      block.style.top = `${box.top - bounds.top}px`;
      block.style.width = `${box.width}px`;
      block.style.zIndex = '2';
      block.setPointerCapture(event.pointerId);
      const move = (e) => {
        const x = Math.max(0, Math.min(label.clientWidth - block.offsetWidth, e.clientX - bounds.left - offsetX));
        const y = Math.max(0, Math.min(label.clientHeight - block.offsetHeight, e.clientY - bounds.top - offsetY));
        block.style.left = `${x}px`;
        block.style.top = `${y}px`;
      };
      const finish = () => {
        block.removeEventListener('pointermove', move);
        block.removeEventListener('pointerup', finish);
        block.removeEventListener('pointercancel', finish);
      };
      block.addEventListener('pointermove', move);
      block.addEventListener('pointerup', finish);
      block.addEventListener('pointercancel', finish);
    });
  });
});
