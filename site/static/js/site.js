/* BloodModel site interactions:
 * - Two-state dark/light theme override (following Modern Web Guidance)
 * - Responsive popover navigation fallback
 * - Declarative copy-to-clipboard buttons (Invoker Commands + click fallback)
 */
(() => {
  'use strict';

  const STORAGE_KEY = 'bm-color-scheme';
  const metaScheme = document.querySelector('meta[name="color-scheme"]');

  function systemScheme() {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function getStoredScheme() {
    try {
      const val = localStorage.getItem(STORAGE_KEY);
      return val === 'light' || val === 'dark' ? val : null;
    } catch {
      return null;
    }
  }

  function applyScheme(value) {
    if (!metaScheme) return;
    metaScheme.content = value === 'light' || value === 'dark' ? value : 'light dark';
  }

  function toggleTheme() {
    const stored = getStoredScheme();
    const sys = systemScheme();
    const rendered = stored || sys;
    const target = rendered === 'dark' ? 'light' : 'dark';
    try {
      if (target === sys) {
        localStorage.removeItem(STORAGE_KEY);
        applyScheme(null);
      } else {
        localStorage.setItem(STORAGE_KEY, target);
        applyScheme(target);
      }
    } catch {
      applyScheme(target);
    }
  }

  const themeBtn = document.querySelector('[data-theme-toggle]');
  if (themeBtn) {
    themeBtn.addEventListener('click', toggleTheme);
  }

  window.addEventListener('storage', (event) => {
    if (event.key === STORAGE_KEY) {
      applyScheme(getStoredScheme());
    }
  });

  // Mobile navigation popover fallback for browsers without native Popover API
  const menuBtn = document.getElementById('mobile-menu-btn');
  const menuList = document.getElementById('site-menu');
  if (menuBtn && menuList) {
    const hasNativePopover = Object.hasOwn(HTMLElement.prototype, 'popover');
    if (!hasNativePopover) {
      menuBtn.addEventListener('click', () => {
        const open = menuList.classList.toggle('is-open');
        menuBtn.setAttribute('aria-expanded', String(open));
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && menuList.classList.contains('is-open')) {
          menuList.classList.remove('is-open');
          menuBtn.setAttribute('aria-expanded', 'false');
          menuBtn.focus();
        }
      });
    } else {
      menuList.addEventListener('toggle', (e) => {
        menuBtn.setAttribute('aria-expanded', String(e.newState === 'open'));
      });
    }

    // Keep popover closed when resizing to desktop width
    const mq = window.matchMedia('(min-width: 1152px)');
    const syncNav = () => {
      if (mq.matches) {
        menuList.classList.remove('is-open');
        if (hasNativePopover && menuList.matches(':popover-open')) {
          try { menuList.hidePopover(); } catch { /* ignore */ }
        }
        menuList.removeAttribute('popover');
      } else {
        menuList.setAttribute('popover', 'auto');
      }
    };
    syncNav();
    mq.addEventListener('change', syncNav);
  }

  // Copy buttons (Invoker Commands + click fallback, VoiceOver repeat handling)
  const copyTimers = new WeakMap();
  let lastAnnouncement = '';

  function reportCopy(button, ok) {
    const tip = button.nextElementSibling;
    const isZh = document.documentElement.lang.toLowerCase().startsWith('zh');
    let msg = ok
      ? (isZh ? '已复制' : 'Copied')
      : (isZh ? '复制失败' : 'Copy failed');
    if (msg === lastAnnouncement) msg += '\u00A0';
    lastAnnouncement = msg;

    clearTimeout(copyTimers.get(button));
    button.removeAttribute('data-copied');
    button.removeAttribute('data-failed');
    if (tip) tip.textContent = '';
    void button.offsetWidth;
    button.setAttribute(ok ? 'data-copied' : 'data-failed', '');
    requestAnimationFrame(() => {
      if (tip) tip.textContent = msg;
    });
    copyTimers.set(button, setTimeout(() => {
      button.removeAttribute('data-copied');
      button.removeAttribute('data-failed');
      if (tip) tip.textContent = '';
    }, 2000));
  }

  function legacyCopy(text) {
    const prev = document.activeElement;
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;inset-block-start:0;opacity:0';
    document.body.append(ta);
    ta.select();
    try {
      return document.execCommand('copy');
    } finally {
      ta.remove();
      if (prev && typeof prev.focus === 'function') {
        prev.focus({ preventScroll: true });
      }
    }
  }

  async function runCopy(button, target) {
    if (!target) return;
    const text = target.matches('input, textarea')
      ? target.value
      : (target.innerText || target.textContent || '').trim();
    if (!text) return;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else if (!legacyCopy(text)) {
        throw new Error('Copy failed');
      }
      reportCopy(button, true);
    } catch {
      if (legacyCopy(text)) {
        reportCopy(button, true);
      } else {
        reportCopy(button, false);
      }
    }
  }

  if ('CommandEvent' in window) {
    document.addEventListener('command', (event) => {
      if (event.command === '--copy') {
        runCopy(event.source, event.target);
      }
    }, true);
  } else {
    document.addEventListener('click', (event) => {
      if (event.defaultPrevented) return;
      const button = event.target.closest('button[command="--copy"]');
      if (!button) return;
      const target = document.getElementById(button.getAttribute('commandfor'));
      runCopy(button, target);
    });
  }
})();
