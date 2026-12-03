const menu = document.querySelector('.menu');
const mobileMenu = document.querySelector('#mobile-menu');
function closeMenu() {
  mobileMenu.hidden = true;
  menu.setAttribute('aria-expanded', 'false');
  menu.setAttribute('aria-label', 'Open menu');
}
menu.addEventListener('click', () => {
  if (!mobileMenu.hidden) return closeMenu();
  mobileMenu.hidden = false;
  menu.setAttribute('aria-expanded', 'true');
  menu.setAttribute('aria-label', 'Close menu');
});
mobileMenu.querySelectorAll('a').forEach(link => link.addEventListener('click', closeMenu));
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && !mobileMenu.hidden) {
    closeMenu();
    menu.focus();
  }
});

const dialog = document.querySelector('#booking-dialog');
const notice = document.querySelector('#notice');
const context = document.querySelector('#booking-context');
function openPreview(service, fromBar = false) {
  context.textContent = service ? 'Service: ' + service + '. This is a non-booking preview.' : 'Try the first step of a reservation. This preview does not book a ride.';
  notice.textContent = '';
  if (fromBar) {
    ['from', 'to', 'date'].forEach((id, i) => {
      document.getElementById(['pickup-preview', 'destination-preview', 'date-preview'][i]).value = document.getElementById(id).value;
    });
  }
  dialog.showModal();
}
document.querySelector('#reserve').addEventListener('submit', e => {
  e.preventDefault();
  openPreview(null, true);
});
document.querySelectorAll('[data-reserve]').forEach(el => el.addEventListener('click', () => openPreview(el.dataset.service)));
dialog.querySelector('.dismiss').addEventListener('click', () => dialog.close());
dialog.querySelector('form').addEventListener('submit', e => {
  e.preventDefault();
  notice.textContent = 'This is a design preview. No information was sent and no ride was booked.';
});
const pause = document.querySelector('.motion');
pause.addEventListener('click', () => {
  const paused = document.querySelector('.hero').classList.toggle('paused');
  pause.setAttribute('aria-pressed', String(paused));
  pause.setAttribute('aria-label', paused ? 'Play hero motion' : 'Pause hero motion');
  pause.querySelector('path').setAttribute('d', paused ? 'M6 4l6 4-6 4z' : 'M6 4v8M10 4v8');
});

document.querySelector('.credits-link').addEventListener('click', () => {
  document.querySelector('#photo-credits').open = true;
});
