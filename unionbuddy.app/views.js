// Union Buddy: the screens that are neither the chat, the room nor the
// updates, and getting between them.
//
// Each of these used to carry its own list of what to hide, and every new
// screen meant finding all the others' lists. Here a screen is one line.

const SCREENS = { 'nav-timeoff': 'timeoff', 'nav-stub': 'stub',
                  'nav-contacts': 'contacts', 'nav-privacy': 'privacy' };
// These show themselves, in script.js, updates.js and room.js.
const OTHERS = ['nav-contract', 'nav-room', 'nav-updates'];

const byId = (id) => document.getElementById(id);

function open(nav) {
  ['updates', 'room', ...Object.values(SCREENS)].forEach(
    id => byId(id)?.toggleAttribute('hidden', id !== SCREENS[nav]));
  ['.chat-area', '.chat-input-area'].forEach(
    q => document.querySelector(q)?.setAttribute('hidden', ''));
  document.querySelectorAll('.nav-menu .nav-item').forEach(li =>
    li.classList.toggle('active', !!li.querySelector(`#${nav}`)));
  document.body.classList.remove('sidebar-open');
}

Object.keys(SCREENS).forEach(nav => byId(nav)?.addEventListener('click', e => {
  e.preventDefault();
  open(nav);
}));
OTHERS.forEach(nav => byId(nav)?.addEventListener('click', () => {
  Object.values(SCREENS).forEach(id => byId(id)?.setAttribute('hidden', ''));
}));

// A door to a screen from somewhere else, such as the welcome screen, is
// anything with data-open naming its menu entry.
document.addEventListener('click', (e) => {
  const door = e.target.closest('[data-open]');
  if (door) byId(door.dataset.open)?.click();
});

// unionbuddy.app/#privacy, for anywhere that asks for the address of one.
if (location.hash === '#privacy') byId('nav-privacy').click();

// Put a question in the chat from another screen. If an answer is still
// arriving the button there means "stop", so the question waits in the box.
export function ask(question) {
  byId('nav-contract').click();
  const box = byId('user-input');
  box.value = question;
  box.focus();
  if (!document.querySelector('.message.pending, .message.streaming')) {
    byId('send-button').click();
  }
}
