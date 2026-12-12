/**
 * common.js — Shared navigation, mobile drawer, and helper utilities for all pages.
 */

(function () {
  /**
   * Map alternate .html paths to canonical route paths so active-nav highlighting works everywhere.
   */
  function normalizePath(pathname) {
    const map = {
      '/': '/',
      '/landing_home.html': '/',
      '/upload': '/upload',
      '/upload_capture.html': '/upload',
      '/result': '/result',
      '/result_page_batch_td_2041.html': '/result',
      '/history': '/history',
      '/history.html': '/history',
      '/dashboard': '/dashboard',
      '/analytics_dashboard.html': '/dashboard',
      '/about': '/about',
      '/about_help.html': '/about',
    };
    return map[pathname] || pathname;
  }

  /**
   * Highlight the current page link in both desktop and mobile navigation menus.
   */
  function highlightActiveNav() {
    const current = normalizePath(window.location.pathname);

    const desktopLinks = document.querySelectorAll('header nav[aria-label="Primary navigation"] a');
    desktopLinks.forEach((link) => {
      const href = link.getAttribute('href');
      const isActive = href === current;
      link.classList.remove(
        'bg-primary-container',
        'text-on-primary-container',
        'text-on-surface-muted',
        'hover:text-on-surface',
        'hover:bg-surface-container',
        'transition-colors',
        'duration-state-change'
      );
      if (isActive) {
        link.setAttribute('aria-current', 'page');
        link.classList.add('bg-primary-container', 'text-on-primary-container');
      } else {
        link.removeAttribute('aria-current');
        link.classList.add(
          'text-on-surface-muted',
          'hover:text-on-surface',
          'hover:bg-surface-container',
          'transition-colors',
          'duration-state-change'
        );
      }
    });

    const mobileLinks = document.querySelectorAll('#mobile-nav a');
    mobileLinks.forEach((link) => {
      const href = link.getAttribute('href');
      const isActive = href === current;
      link.classList.remove(
        'bg-primary-container',
        'text-on-primary-container',
        'text-on-surface-muted',
        'hover:bg-surface-container'
      );
      if (isActive) {
        link.setAttribute('aria-current', 'page');
        link.classList.add('bg-primary-container', 'text-on-primary-container');
      } else {
        link.removeAttribute('aria-current');
        link.classList.add('text-on-surface-muted', 'hover:bg-surface-container');
      }
    });
  }

  /**
   * Toggle the mobile navigation drawer when the hamburger button is clicked.
   */
  function initMobileMenu() {
    const mobileBtn = document.getElementById('mobile-menu-btn');
    const mobileNav = document.getElementById('mobile-nav');
    if (!mobileBtn || !mobileNav || mobileBtn.dataset.menuBound === 'true') {
      return;
    }
    mobileBtn.dataset.menuBound = 'true';
    mobileBtn.addEventListener('click', () => {
      const isHidden = mobileNav.classList.contains('hidden');
      mobileNav.classList.toggle('hidden', !isHidden);
      mobileBtn.setAttribute('aria-expanded', String(isHidden));
    });
  }

  /**
   * Escape HTML special characters before inserting user text into DOM.
   */
  function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    return String(text)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  window.DaalCheck = {
    escapeHtml,
  };

  document.addEventListener('DOMContentLoaded', () => {
    highlightActiveNav();
    initMobileMenu();

    // Result page "Analyse Another Sample" button navigates to /upload
    const btnAnother = document.getElementById('btn-another');
    if (btnAnother) {
      btnAnother.addEventListener('click', () => {
        window.location.href = '/upload';
      });
    }

    if (window.lucide && typeof window.lucide.createIcons === 'function') {
      window.lucide.createIcons();
    }
  });
})();
