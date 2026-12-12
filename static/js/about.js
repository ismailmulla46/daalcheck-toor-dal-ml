/**
 * about.js — Handles FAQ accordion chevron rotation on toggle on the About & Help page.
 */

(function () {
  document.addEventListener('DOMContentLoaded', () => {
    const detailsList = document.querySelectorAll('main details');
    detailsList.forEach((detail) => {
      const syncIcon = () => {
        const icon = detail.querySelector('summary svg, summary i');
        if (icon) {
          icon.classList.toggle('rotate-180', detail.open);
          icon.classList.add('transition-transform', 'duration-state-change');
        }
      };
      syncIcon();
      detail.addEventListener('toggle', syncIcon);
    });
  });
})();
