// Union Buddy: the My time off page.
//
// Everything about the contract on this page arrives from /time-off, which
// reads the holiday and hours tables out of the agreement. What is written
// here is only how to show it. A part the server could not read whole comes
// as null, and the page says so instead of showing what it has of it.

import { ask } from './views.js?v=20261225c';

const BODY = document.getElementById('timeoff-body');
const BAND_KEY = 'unionBuddySeniority';

function el(tag, className, ...inside) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...inside.filter(x => x != null && x !== ''));
  return node;
}

/* ---------- dates --------------------------------------------------------- */

// Noon, so no clock change can move a date to the day before.
const at = (iso) => new Date(`${iso}T12:00:00`);
const say = (iso, options) => at(iso).toLocaleDateString('en-US', options);
const short = (iso) => say(iso, { weekday: 'short', month: 'short',
                                  day: 'numeric' });
const long = (iso) => say(iso, { month: 'long', day: 'numeric',
                                 year: 'numeric' });
const daysBetween = (a, b) => Math.round((at(b) - at(a)) / 86400000);

// Days of one holiday in a row, weekends between them allowed, as one entry.
// The Christmas period is seven lines in the book and one thing to a member.
function runs(days) {
  const out = [];
  days.forEach(d => {
    const last = out[out.length - 1];
    if (last && last.name === d.name
        && daysBetween(last.dates[last.dates.length - 1], d.date) <= 4) {
      last.dates.push(d.date);
    } else out.push({ name: d.name, dates: [d.date] });
  });
  return out;
}

// "Dec 24, 25, 28, 29, 30, 31 and Jan 1"
function eachDay(dates) {
  let month = '';
  const parts = dates.map(iso => {
    const m = say(iso, { month: 'short' });
    const day = String(at(iso).getDate());
    const text = m === month ? day : `${m} ${day}`;
    month = m;
    return text;
  });
  const last = parts.pop();
  return parts.length ? `${parts.join(', ')} and ${last}` : last;
}

const when = (dates) => (dates.length === 1 ? short(dates[0])
  : `${short(dates[0])} to ${short(dates[dates.length - 1])}`);

/* ---------- the cards ------------------------------------------------------ */

function card(title, ...inside) {
  return el('section', 'off-card', el('h3', '', title), ...inside);
}
const source = (page, number, at) => {
  const line = el('p', 'off-source');
  line.appendChild(window.unionBooks.tag(page.book,
    `, Section (${number})${at ? `, p. ${at}` : ''}`));
  return line;
};
const unread = (what, question) => el('p', 'off-unread',
  `We couldn't read ${what} completely, so it isn't shown here. `,
  askButton(question, 'Ask the contract instead'));

function askButton(question, text) {
  const b = el('button', 'off-ask', text || question);
  b.type = 'button';
  b.addEventListener('click', () => ask(question));
  return b;
}

function holidayCard(page) {
  const h = page.holidays;
  if (!h) {
    return card('Paid holidays', unread('the holiday list',
      'Which holidays are still to come?'));
  }
  const list = runs(h.days);
  if (!list.length) {
    return card('Paid holidays', el('p', '',
      `The last holiday in this agreement was ${long(h.last)}. The next `
      + 'agreement sets the ones after that.'), source(page, 95, h.page));
  }

  const next = list[0];
  const wait = daysBetween(page.today, next.dates[0]);
  const hero = el('div', 'off-next',
    el('span', 'off-label', wait === 0 ? 'Today is a contract holiday'
      : 'Next holiday'),
    el('strong', '', next.name),
    el('span', '', when(next.dates)
      + (wait === 0 ? '' : wait === 1 ? ', tomorrow' : `, in ${wait} days`)));
  if (next.dates.length > 1) {
    hero.appendChild(el('span', 'off-days', eachDay(next.dates)));
  }

  const rest = el('div', 'off-list');
  let year = page.today.slice(0, 4);
  list.slice(1).forEach(run => {
    const y = run.dates[0].slice(0, 4);
    if (y !== year || !rest.children.length) {
      rest.appendChild(el('h4', '', y));
      rest.appendChild(el('ul'));
      year = y;
    }
    const li = el('li', '', el('span', 'off-when', when(run.dates)),
      el('span', '', run.name));
    if (run.dates.length > 1) {
      li.lastChild.append(el('small', '', eachDay(run.dates)));
    }
    rest.lastChild.appendChild(li);
  });
  return card('Paid holidays', hero, rest,
    el('p', 'off-note', `The list runs through ${long(h.last)}. Being on it `
      + 'is not the whole rule: there are conditions for getting paid, and '
      + 'a state or local holiday can move a date.'),
    source(page, 95, h.page));
}

const amount = (n) => String(n);
const asDays = (n) => {
  const d = n / 8;
  return `${Number.isInteger(d) ? d : d.toFixed(1)} eight-hour days`;
};

function hoursCard(page) {
  const h = page.hours;
  if (!h) {
    return card('Vacation and PAA', unread('the hours table',
      'How many vacation and PAA hours do I get?'));
  }
  const pick = el('select', 'off-pick');
  pick.id = 'off-band';
  pick.appendChild(new Option('Pick your seniority', ''));
  h.rows.forEach(r => pick.appendChild(new Option(r.band, r.band)));
  const label = el('label', '', h.counted);
  label.htmlFor = 'off-band';

  const mine = el('div', 'off-mine');
  mine.setAttribute('aria-live', 'polite');
  const table = el('table', 'off-table',
    el('thead', '', el('tr', '', el('th', '', 'Seniority'),
      el('th', '', 'Vacation'), el('th', '', 'PAA'))));
  const body = el('tbody');
  const rows = h.rows.map(r => {
    const tr = el('tr', '', el('td', '', r.band),
      el('td', '', `${amount(r.vacation)} hours`),
      el('td', '', `${amount(r.paa)} hours`));
    body.appendChild(tr);
    return tr;
  });
  table.appendChild(body);

  const show = () => {
    const n = h.rows.findIndex(r => r.band === pick.value);
    rows.forEach((tr, i) => tr.classList.toggle('mine', i === n));
    mine.replaceChildren();
    if (n < 0) return;
    [['Vacation', h.rows[n].vacation], ['PAA', h.rows[n].paa]].forEach(
      ([name, hours]) => mine.appendChild(el('div', '',
        el('span', 'off-label', name),
        el('strong', '', `${amount(hours)} hours`),
        el('span', '', asDays(hours)))));
  };
  // A convenience on this phone only. If the bands change with the next
  // contract the old one matches nothing and the list starts unpicked.
  try {
    const kept = localStorage.getItem(BAND_KEY);
    if (h.rows.some(r => r.band === kept)) pick.value = kept;
  } catch { /* private mode */ }
  pick.addEventListener('change', () => {
    try { localStorage.setItem(BAND_KEY, pick.value); } catch { /* same */ }
    show();
  });
  show();

  const parts = [label, pick, mine, table];
  if (page.shares) {
    const s = page.shares.rows;
    const steps = el('ul', 'off-steps');
    s.forEach(r => steps.appendChild(el('li', '',
      el('span', '', `${r.periods} pay periods`), el('span', '', r.percent))));
    parts.push(el('p', 'off-note', `These are the full amounts, for `
      + `${s[0].periods} pay periods worked in the vacation eligibility `
      + 'year. Fewer pay periods earn a percentage of them.'),
      fold('If you worked fewer pay periods', steps));
  } else {
    parts.push(unread('the table for a shorter year',
      'What percentage of vacation do I get if I worked fewer pay periods?'));
  }
  if (page.year) {
    const y = page.year;
    parts.push(el('p', 'off-note', `This vacation eligibility year runs `
      + `${long(y.eligibility[0])} to ${long(y.eligibility[1])}. Its payment `
      + `year runs ${long(y.payment[0])} to ${long(y.payment[1])}.`));
  }
  parts.push(source(page, 104, h.page));
  return card('Vacation and PAA', ...parts);
}

function fold(title, ...inside) {
  return el('details', 'off-fold', el('summary', '', title), ...inside);
}

function rulesCard(page) {
  const c = card('The rules, word for word');
  page.sections.forEach(s => {
    const text = el('p', 'off-text');
    text.textContent = s.text;     // contract text, exactly as the book has it
    const f = fold(`(${s.number}) ${s.title}${s.page ? `, p. ${s.page}` : ''}`,
      s.tables_above ? el('p', 'off-note', 'The tables in this section are '
        + 'the ones shown above.') : null, text);
    window.unionBooks.paint(f, page.book);
    c.appendChild(f);
  });
  return c;
}

function askCard() {
  return card('Ask about it',
    askButton('When do I have to put in for vacation?'),
    askButton('What happens to PAA I don\u2019t use?'),
    askButton('What do I have to do to get paid for a holiday?'));
}

function draw(page) {
  BODY.replaceChildren(holidayCard(page), hoursCard(page), rulesCard(page),
    askCard(),
    el('p', 'shelf-note', 'Unofficial. From the UAW\u2013Stellantis '
      + 'production, maintenance and parts agreement. Office, clerical and '
      + 'engineering have their own, and it isn\u2019t loaded here. For your '
      + 'own balance, check your pay stub or ask your committeeperson.'));
}

/* ---------- getting it ----------------------------------------------------- */

let asked = 0;
async function load() {
  const mine = ++asked;
  if (!BODY.querySelector('.off-card')) {
    BODY.replaceChildren(el('p', 'shelf-note shelf-loading',
      'Opening the contract\u2026'));
  }
  try {
    const res = await fetch('/time-off',
      { headers: window.UnionBuddyCount?.headers() || {} });
    const page = await res.json();
    if (!res.ok) throw new Error(page.error);
    if (mine === asked) draw(page);
  } catch {
    if (mine !== asked) return;
    const again = el('button', 'off-ask', 'Try again');
    again.type = 'button';
    again.addEventListener('click', load);
    BODY.replaceChildren(el('p', 'shelf-note',
      'Couldn\u2019t open the contract just now. Check your signal. ', again));
  }
}

// Every time it opens, because "still to come" depends on the day.
document.getElementById('nav-timeoff').addEventListener('click', load);
