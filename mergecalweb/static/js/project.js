const toastOptions = { delay: 5000 };

function createToast(message) {
  const container = document.getElementById('toasts');
  if (!container) {
    console.warn('No toast container on this page:', message.message);
    return;
  }

  const element = document.createElement('div');
  element.className = `toast align-items-center border-0 ${message.tags}`;
  element.setAttribute('role', 'alert');
  element.setAttribute('aria-live', 'assertive');
  element.setAttribute('aria-atomic', 'true');
  element.innerHTML = `
    <div class="d-flex">
      <div class="toast-body"></div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto"
              data-bs-dismiss="toast" aria-label="Close"></button>
    </div>`;
  element.querySelector('.toast-body').textContent = message.message;
  container.appendChild(element);

  new bootstrap.Toast(element, toastOptions).show();
}

htmx.findAll('.toast').forEach((element) => {
  new bootstrap.Toast(element, toastOptions).show();
});


const tooltipTriggerList = document.querySelectorAll(
  '[data-bs-toggle="tooltip"]',
);
const tooltipList = [...tooltipTriggerList].map(
  (tooltipTriggerEl) => new bootstrap.Tooltip(tooltipTriggerEl),
);
