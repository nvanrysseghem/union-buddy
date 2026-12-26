// Union Buddy: Who do I call?
//
// Everyone here arrives from /contacts, which sorts the Local's own list.
// Nothing about whom a member looks up is sent anywhere or kept.

const BODY = document.getElementById('contacts-body');
const DEPT_KEY = 'unionBuddyDepartment';
const picked = { value: '' };
try { picked.value = localStorage.getItem(DEPT_KEY) || ''; } catch { /* private */ }

function el(tag, className, ...inside) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...inside.filter(x => x != null && x !== ''));
  return node;
}

// "313-893-0300", or "313-893-0300 ext. 14", which dials the extension too.
function call(number, big) {
  const [main, ext] = number.split(/\s*ext\.?\s*/);
  const a = el('a', big ? 'call call-big' : 'call',
    el('i', 'fa-solid fa-phone'), number);
  a.firstChild.setAttribute('aria-hidden', 'true');
  a.href = `tel:+1${main.replace(/\D/g, '')}${ext ? `,${ext}` : ''}`;
  return a;
}

function person(who, big) {
  const row = el('div', big ? 'who who-big' : 'who',
    el('b', '', who.name), el('span', '', who.role));
  const numbers = [...who.phones, who.ext].filter(Boolean);
  const calls = el('div', 'who-calls', ...numbers.map(n => call(n, big)));
  row.append(numbers.length ? calls
    : el('small', '', 'No number listed. Ask through the hall.'));
  return row;
}

function fold(title, hint, people) {
  const box = el('details', 'off-fold who-fold');
  box.append(el('summary', '', el('span', '', title,
    hint ? el('small', '', hint) : '')), ...people.map(p => person(p)));
  return box;
}

function committee(page) {
  const pick = el('select', 'off-pick', new Option('Pick your department', ''));
  pick.id = 'who-dept';
  page.divisions.flatMap(d => d.departments.map(x => [x, d]))
    .sort(([a], [b]) => a.number.localeCompare(b.number))
    .forEach(([x]) => pick.append(new Option(
      `${x.number}${x.name ? ` ${x.name}` : ''}`, x.number)));
  const label = el('label', '', 'Your department');
  label.htmlFor = pick.id;
  const answer = el('div');
  answer.setAttribute('aria-live', 'polite');

  const show = () => {
    const mine = page.divisions.find(
      d => d.departments.some(x => x.number === pick.value));
    answer.replaceChildren(...(mine ? [person(mine, true)] : [
      el('p', 'off-note', 'Department not listed? Call the hall and ask.')]));
  };
  pick.value = picked.value;
  if (pick.selectedIndex < 0) pick.value = '';
  pick.addEventListener('change', () => {
    picked.value = pick.value;
    try { localStorage.setItem(DEPT_KEY, pick.value); } catch { /* private */ }
    show();
  });
  show();
  return el('section', 'off-card', el('h3', '', 'Your committeeman'),
    label, pick, answer);
}

function crisis() {
  const line = el('p', 'who-now', el('b', '', 'Thinking about hurting yourself? '),
    'Call or text ');
  const a = el('a', '', '988');
  a.href = 'tel:988';
  line.append(a, '. It\u2019s free, any time, day or night.');
  return line;
}

function draw(page) {
  const about = el('section', 'off-card', el('h3', '', 'What\u2019s it about?'),
    ...page.groups.map(g => {
      const box = fold(g.title, g.hint, g.people);
      if (g.key === 'eap') box.firstChild.after(crisis());
      if (g.key === 'attendance') {
        box.firstChild.after(el('div', 'who', el('b', '', 'Call off work'),
          el('span', '', page.not_a_rep),
          el('div', 'who-calls', call(page.call_off, true))));
      }
      return box;
    }));
  const hall = el('section', 'off-card', el('h3', '', 'Not sure? Call the hall'),
    call(page.hall, true), fold('Officers and board', '', page.officers));
  const when = new Date(`${page.as_of}T12:00:00`).toLocaleDateString('en-US',
    { month: 'long', day: 'numeric', year: 'numeric' });
  BODY.replaceChildren(committee(page), about, hall,
    el('p', 'shelf-note', `From Local 1700\u2019s own list, checked ${when}. `
      + 'Reps change, so if a number is wrong, call the hall.'));
}

const note = (...words) => BODY.replaceChildren(el('p', 'shelf-note', ...words));

let asked = 0;
async function load() {
  const mine = ++asked;
  const plant = document.getElementById('plant-selector').value;
  if (!BODY.children.length) note('Getting the list\u2026');
  try {
    const res = await fetch(`/contacts?plant=${encodeURIComponent(plant)}`,
      { headers: window.UnionBuddyCount?.headers() || {} });
    const page = await res.json();
    if (!res.ok) throw new Error(page.error);
    if (mine !== asked) return;
    if (page.divisions) draw(page);
    else {
      note('We only have Local 1700\u2019s list so far, and your plant isn\u2019t '
        + 'theirs. Start with your steward, or call your own local\u2019s hall.');
      BODY.append(crisis());
    }
  } catch {
    if (mine !== asked) return;
    const again = el('button', 'off-ask', 'Try again');
    again.type = 'button';
    again.addEventListener('click', load);
    note('Couldn\u2019t get the list just now. Check your signal. ', again);
  }
}

document.getElementById('nav-contacts').addEventListener('click', load);
// The plant can be changed at the top while this is open.
document.addEventListener('change', (e) => {
  if (e.target.matches('#plant-selector, .plant-copy')
      && !document.getElementById('contacts').hidden) {
    BODY.replaceChildren();
    load();
  }
});
