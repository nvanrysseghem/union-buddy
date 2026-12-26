// Union Buddy: Who do I call?
//
// Everyone here arrives from /contacts, which sorts the Local's own list.
// Nothing about whom a member looks up is sent anywhere or kept.

const BODY = document.getElementById('contacts-body');
const DEPT_KEY = 'unionBuddyDepartment';
const SHIFT_KEY = 'unionBuddyShift';
const picked = { dept: '', shift: '' };
try {
  picked.dept = localStorage.getItem(DEPT_KEY) || '';
  picked.shift = localStorage.getItem(SHIFT_KEY) || '';
} catch { /* private */ }
const keep = (key, value) => {
  try { localStorage.setItem(key, value); } catch { /* private */ }
};

function el(tag, className, ...inside) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...inside.filter(x => x != null && x !== ''));
  return node;
}

const longDate = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(
  'en-US', { month: 'long', day: 'numeric', year: 'numeric' });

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
    el('b', '', who.name), el('span', '', who.role),
    who.teams ? el('span', 'who-teams', el('b', '', who.area),
      ` ${who.teams.replace(/-/g, '\u2011')}`) : '');   // ranges stay whole
  const numbers = [...who.phones, who.ext].filter(Boolean);
  const calls = el('div', 'who-calls', ...numbers.map(n => call(n, big)));
  if (who.hours) row.append(el('span', '', `Office hours ${who.hours}`));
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

function shiftPicker(changed) {
  const set = el('fieldset', 'shifts', el('legend', '', 'Your shift'));
  ['1st', '2nd', '3rd'].forEach(shift => {
    const box = el('input');
    Object.assign(box, { type: 'radio', name: 'who-shift', value: shift,
                         checked: picked.shift === shift });
    box.addEventListener('change', () => {
      picked.shift = shift;
      keep(SHIFT_KEY, shift);
      changed();
    });
    set.append(el('label', '', box, shift));
  });
  return set;
}

function mine(page) {
  const has = page.stewards.length > 0;
  const pick = el('select', 'off-pick', new Option('Pick your department', ''));
  pick.id = 'who-dept';
  const depts = new Map();
  [...page.divisions, ...page.stewards].forEach(p => p.departments.forEach(
    d => { if (!depts.get(d.number)) depts.set(d.number, d.name); }));
  [...depts].sort(([a], [b]) => a.localeCompare(b)).forEach(([number, name]) =>
    pick.append(new Option(name ? `${number} ${name}` : number, number)));
  const label = el('label', '', 'Your department');
  label.htmlFor = pick.id;
  const answer = el('div');
  answer.setAttribute('aria-live', 'polite');

  const show = () => {
    const here = (p) => p.departments.some(d => d.number === pick.value);
    const boss = page.divisions.filter(here);
    const stewards = page.stewards.filter(
      p => here(p) && p.shift === picked.shift);
    // More than one is a department split by team number, or shared.
    const several = stewards.length > 1;
    if (!pick.value) {
      answer.replaceChildren(el('p', 'off-note',
        'Department not listed? Call the hall and ask.'));
    } else if (has && !picked.shift) {
      answer.replaceChildren(el('p', 'off-note',
        'Pick your shift to see your steward.'),
      ...boss.map(p => person(p)));
    } else {
      answer.replaceChildren(
        several && stewards.some(p => p.teams) ? el('p', 'off-note',
          'Your steward depends on your team number.') : '',
        ...stewards.map(p => person(p, !several)),
        has && !stewards.length ? el('p', 'off-note',
          `The Local doesn\u2019t list a ${picked.shift} shift steward for this `
          + `department. ${boss.length ? 'Your committeeman' : 'The hall'} can `
          + 'tell you who it is.') : '',
        ...boss.map(p => person(p, !stewards.length)),
        !stewards.length && !boss.length ? call(page.hall, true) : '');
    }
  };
  pick.value = picked.dept;
  if (pick.selectedIndex < 0) pick.value = '';
  pick.addEventListener('change', () => {
    picked.dept = pick.value;
    keep(DEPT_KEY, pick.value);
    show();
  });
  show();
  return el('section', 'off-card',
    el('h3', '', has ? 'Your steward and committeeman' : 'Your committeeman'),
    has ? shiftPicker(show) : '', label, pick, answer,
    el('p', 'off-note', page.no_stewards || 'Stewards are from the '
      + `Local\u2019s page, last updated ${longDate(page.stewards_as_of)}.`));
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
    }),
    el('p', 'off-note', 'Reps are from the Local\u2019s page, last updated '
      + `${longDate(page.reps_as_of)}.`));
  const hall = el('section', 'off-card', el('h3', '', 'Not sure? Call the hall'),
    call(page.hall, true), fold('Officers and board', '', page.officers));
  BODY.replaceChildren(mine(page), about, hall,
    el('p', 'shelf-note', `Officers and committeemen checked ${longDate(page.as_of)}. `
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
