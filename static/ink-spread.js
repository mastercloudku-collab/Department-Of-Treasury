(() => {
  'use strict';
  const selector = 'button, a:is(.primary, .outline, .delete), [role="button"]';
  const held = new WeakMap();
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function buttonFor(target, includeDisabled = false) {
    const button = target instanceof Element ? target.closest(selector) : null;
    return button && (includeDisabled || !button.matches(':disabled, [aria-disabled="true"]') && !button.closest('[inert]')) ? button : null;
  }
  function clear(button) {
    const entry = held.get(button);
    if (!entry) return;
    held.delete(button);
    button.classList.remove('sig-ink-active');
    const fade = entry.layer.animate([{opacity: 1}, {opacity: 0}], {duration: reducedMotion.matches ? 0 : 160, fill: 'forwards'});
    fade.onfinish = () => { entry.animation.cancel(); entry.layer.remove(); };
  }
  function spread(button, clientX, clientY, hold = false) {
    if (hold && held.has(button)) return;
    if (getComputedStyle(button).position === 'static') button.classList.add('sig-ink-positioned');
    button.classList.add('sig-ink-button');
    const bounds = button.getBoundingClientRect();
    // Convert viewport coordinates back to local coordinates for scaled buttons.
    const x = clientX == null ? button.offsetWidth / 2 : (clientX - bounds.left) * button.offsetWidth / bounds.width;
    const y = clientY == null ? button.offsetHeight / 2 : (clientY - bounds.top) * button.offsetHeight / bounds.height;
    const radius = Math.hypot(Math.max(x, button.offsetWidth - x), Math.max(y, button.offsetHeight - y));
    const layer = document.createElement('span');
    layer.className = 'sig-ink-layer';
    layer.setAttribute('aria-hidden', 'true');
    const drop = document.createElement('span');
    drop.className = 'sig-ink-drop';
    if (!hold && held.has(button)) drop.style.background = '#fff';
    Object.assign(drop.style, {width: `${radius * 2}px`, height: `${radius * 2}px`, left: `${x - radius}px`, top: `${y - radius}px`});
    layer.append(drop);
    button.append(layer);
    // Bound rapid presses without accumulating animation elements.
    const layers = button.querySelectorAll(':scope > .sig-ink-layer');
    if (layers.length > 3) [...layers].find(layer => layer !== held.get(button)?.layer)?.remove();
    const animation = drop.animate(hold ? [
      {transform: 'scale(0)', opacity: 1},
      {transform: 'scale(1)', opacity: 1}
    ] : [
      {transform: 'scale(0)', opacity: .55, offset: 0},
      {transform: 'scale(1)', opacity: .45, offset: .65},
      {transform: 'scale(1)', opacity: 0, offset: 1}
    ], {duration: reducedMotion.matches ? 0 : hold ? 620 : 720, easing: 'cubic-bezier(.2,.7,.3,1)', fill: 'forwards'});
    if (hold) { held.set(button, {layer, animation}); button.classList.add('sig-ink-active'); }
    else animation.onfinish = () => layer.remove();
  }
  document.addEventListener('pointerover', event => {
    const button = buttonFor(event.target);
    if (button && event.pointerType === 'mouse' && !button.contains(event.relatedTarget)) spread(button, event.clientX, event.clientY, true);
  }, true);
  document.addEventListener('pointerout', event => {
    const button = buttonFor(event.target, true);
    if (button && !button.contains(event.relatedTarget) && !button.matches(':focus-visible')) clear(button);
  }, true);
  document.addEventListener('pointerdown', event => {
    const button = buttonFor(event.target);
    if (button && event.button === 0) spread(button, event.clientX, event.clientY);
  }, true);
  document.addEventListener('pointercancel', event => {
    const button = buttonFor(event.target, true);
    if (button) clear(button);
  }, true);
  document.addEventListener('focusin', event => {
    const button = buttonFor(event.target);
    if (button?.matches(':focus-visible')) spread(button, null, null, true);
  });
  document.addEventListener('focusout', event => {
    const button = buttonFor(event.target, true);
    if (button) clear(button);
  });
  document.addEventListener('keydown', event => {
    const button = buttonFor(event.target);
    if (button && !event.repeat && (event.key === 'Enter' || event.key === ' ')) spread(button);
  }, true);
})();
