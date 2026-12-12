/**
 * home.js — Page script for the landing page.
 * Ensures hero navigation and page icons initialize cleanly.
 */

(function () {
  document.addEventListener('DOMContentLoaded', () => {
    if (window.lucide && typeof window.lucide.createIcons === 'function') {
      window.lucide.createIcons();
    }
  });
})();
