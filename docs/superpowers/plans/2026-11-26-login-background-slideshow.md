# Login Background Slideshow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the existing login slides as a darkened full-page background, advancing every 4 seconds in a loop.

**Architecture:** Reuse the current login gallery's image loading, fallbacks, and active-slide state. Mirror the active image to a decorative page-level layer; use CSS for cover sizing, darkening, and transitions.

**Tech Stack:** Flask/Jinja templates, vanilla JavaScript, CSS.

**Spec:** `docs/superpowers/specs/2026-11-26-login-background-slideshow-design.md`

## Global Constraints

- Rotate every 4 seconds and loop through available images.
- Keep the background decorative, darkened, and non-interactive.
- Do not show the page background outside login mode.
- Respect `prefers-reduced-motion`.
- Reuse existing images and fallback behavior.

## Review Focus

- Failed images and fallback images: background must follow the active usable slide.
- Fewer than two usable images: background remains stable without a timer loop.
- Reduced motion enabled: do not animate slide transitions.
- Setup/reset modes: no login slideshow background appears.
- Form/card interaction: the background must not capture pointer or keyboard input.

---

### Task 1: Mirror the login carousel onto the page background

**Files:**
- Modify: `static/login-carousel.js`
- Modify: `static/auth.css`
- Modify: `templates/auth.html` only if a dedicated decorative background element is needed

**Interfaces:**
- Consumes: existing `.auth-hero-slide.is-ready` gallery state and `activate(slide)` behavior.
- Produces: a page-level decorative layer whose image tracks the active slide.

- [ ] Update the active-slide interval from 3000 ms to exactly 4000 ms.
- [ ] Add or reuse a decorative layer that follows the active image, preserves current fallback handling, and is hidden outside login mode.
- [ ] Style the layer to cover the viewport behind the login layout with a dark overlay, no pointer events, and reduced-motion-aware transitions.
- [ ] Review the changes in a browser at desktop and narrow viewport widths; confirm 4-second looping, readable form contrast, and no background on setup/reset screens.
