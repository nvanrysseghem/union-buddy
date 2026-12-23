// Union Buddy: the pay stub checker's page.
//
// The arithmetic and the contract rules are all in stub_check.py. This
// collects what a member types, sends it once, and draws what comes back.
// Nothing is kept: no localStorage, because phones get shared, and the
// form empties when the page closes.

import { CannotRead, readFile } from './stub-pdf.js?v=20261223b';

const VIEW = document.getElementById('stub');
const FORM = document.getElementById('stub-form');
const RESULT = document.getElementById('stub-result');
const ERROR = document.getElementById('stub-error');
const GO = document.getElementById('stub-go');
const OTHER = document.getElementById('stub-other');
const FILE = document.getElementById('stub-file');
const READ = document.getElementById('stub-read');
const MAX_OTHER = 12;   // the same limit the server reads

// What the statement calls each line. Anything not here is shown as the
// server named it, which is how a line the member typed keeps its name.
const NAMES = {
  'hours': 'Hours',
  'actual pay': 'Actual Pay',
  'excess pay': 'Excess Pay',
  'hours over forty': 'Hours over 40',
  'Sunday, Saturday and holiday hours': 'Overtime by day',
  'shift premium': 'Shift Premium',
  'total': 'Total',
};
const BLANKS = {
  time_and_half: 'Time & One Half', double: 'Double Time',
  excess_hours: 'Excess Pay hours', excess_amount: 'Excess Pay amount',
  cola: 'COLA', shift_premium: 'Shift Premium',
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}
const named = (check) => NAMES[check] || check;
const sentence = (t) => {
  const s = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.?!]$/.test(s) ? s : `${s}.`;
};
const dollars = (n) => `$${Math.abs(n).toLocaleString('en-US',
  { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/* ---------- the form ----------------------------------------------------- */

function addLine() {
  const row = el('div', 'stub-row stub-other');
  const name = el('input');
  name.placeholder = 'Line name';
  name.setAttribute('aria-label', 'Name of the earnings line');
  name.maxLength = 60;
  name.autocomplete = 'off';
  const amount = el('input');
  amount.placeholder = 'Amount';
  amount.setAttribute('aria-label', 'Amount for that line');
  // Not 'decimal': an adjustment can be negative, and the iPhone's decimal
  // keypad has no minus sign.
  amount.setAttribute('inputmode', 'text');
  amount.autocomplete = 'off';
  const drop = el('button', 'stub-drop', '✕');
  drop.type = 'button';
  drop.setAttribute('aria-label', 'Remove this line');
  drop.addEventListener('click', () => { row.remove(); count(); });
  row.append(name, amount, drop);
  OTHER.appendChild(row);
  count();
  return name;
}
function count() {
  document.getElementById('stub-add').hidden =
    OTHER.children.length >= MAX_OTHER;
}

function read() {
  const form = { days: {}, holidays: [], other: [] };
  FORM.querySelectorAll('[data-box]').forEach(i => {
    if (i.dataset.day) form.days[i.dataset.day] = i.value;
    else form[i.dataset.box] = i.value;
  });
  form.schedule = document.getElementById('stub-schedule').value;
  FORM.querySelectorAll('[data-holiday]').forEach(i => {
    if (i.checked) form.holidays.push(i.dataset.holiday);
  });
  OTHER.querySelectorAll('.stub-other').forEach(row => {
    const [name, amount] = row.querySelectorAll('input');
    form.other.push({ name: name.value, amount: amount.value });
  });
  return form;
}

function clearErrors() {
  ERROR.hidden = true;
  FORM.querySelectorAll('.stub-bad').forEach(n => n.remove());
  FORM.querySelectorAll('[aria-invalid]').forEach(
    n => n.removeAttribute('aria-invalid'));
}

function showErrors(errors) {
  const boxes = Object.entries(errors).map(([box, why]) => {
    const line = /^other-(\d+)$/.exec(box);
    const input = line
      ? OTHER.children[Number(line[1])]?.querySelectorAll('input')[1]
      : FORM.querySelector(`[data-box="${CSS.escape(box)}"]`);
    if (!input) return null;
    input.setAttribute('aria-invalid', 'true');
    const row = input.closest('.stub-row');
    if (!row.querySelector('.stub-bad')) {
      row.appendChild(el('p', 'stub-bad', why));
    }
    return input;
  }).filter(Boolean);
  // First on the page, not first in the reply.
  boxes.sort((a, b) =>
    a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
  fail(boxes.length === 1 ? 'One box needs another look.'
                          : `${boxes.length} boxes need another look.`);
  boxes[0]?.focus();
}

function fail(message) {
  ERROR.textContent = message;
  ERROR.hidden = false;
}

/* ---------- from the PDF ------------------------------------------------- */

function say(text, bad = false) {
  READ.textContent = text;
  READ.classList.toggle('bad', bad);
}

function fillIn(got) {
  // A new stub is a new week, so nothing from the last one can be left
  // behind to be checked against it. Shift and schedule are the member's,
  // not the week's, and stay.
  clearErrors();
  FORM.querySelectorAll('[data-box]:not([data-box="start"])').forEach(i => {
    i.value = got.boxes[i.dataset.box] ?? '';
  });
  FORM.querySelectorAll('[data-holiday]').forEach(i => { i.checked = false; });
  OTHER.replaceChildren();
  got.other.slice(0, MAX_OTHER).forEach(line => {
    const name = addLine();
    name.value = line.name.slice(0, 60);
    name.nextElementSibling.value = line.amount;
  });
  count();

  const parts = [got.period ? `Filled in from your stub for ${got.period}.`
                            : 'Filled in from your stub.'];
  if (got.more) parts.push('This PDF has more pages, and we read one stub.');
  if (got.missing.length) {
    parts.push(`We couldn't read ${got.missing.join(', ')}, so copy that `
      + 'yourself.');
  }
  if (!got.adds) {
    parts.push("The lines we read don't add up to the total, so check each "
      + 'one against your stub.');
  }
  parts.push('Look the numbers over, then fill in "Your week" at the bottom.');
  say(parts.join(' '), got.missing.length > 0 || !got.adds);
}

let reading = 0;   // the latest pick wins, and Clear cancels it
FILE.addEventListener('change', async () => {
  const file = FILE.files[0];
  if (!file) return;
  const mine = ++reading;
  say('Reading your stub…');
  try {
    const got = await readFile(file);
    if (mine === reading) fillIn(got);
  } catch (e) {
    if (mine !== reading) return;
    say(e instanceof CannotRead ? e.message
      : "We couldn't read that PDF. You can still type the numbers in below.",
      true);
  } finally {
    // Let the file go, and let the same one be picked again.
    if (mine === reading) FILE.value = '';
  }
});

/* ---------- the result --------------------------------------------------- */

function headline(r) {
  if (!r.findings.length) {
    return r.skipped.length ? 'What we could check adds up'
                            : 'Everything adds up';
  }
  return r.findings.length === 1 ? "One thing doesn't match"
                                 : `${r.findings.length} things don't match`;
}

function summary(r) {
  if (!r.findings.length) return '';
  const parts = [];
  if (r.short_by > 0) {
    parts.push(`Your stub shows ${dollars(r.short_by)} less than we worked `
      + 'out.');
  }
  if (r.over_by > 0) {
    parts.push(`${r.short_by > 0 ? 'It also' : 'Your stub'} shows `
      + `${dollars(r.over_by)} more than we worked out on `
      + `${r.short_by > 0 ? 'other lines' : 'some lines'}.`);
  }
  if (r.unpriced) parts.push("Some of this we can't put a dollar amount on.");
  parts.push('Check what you typed first. If it matches your stub, take this '
    + 'to your steward.');
  return parts.join(' ');
}

const FINE = 'Unofficial. This compares your stub with the contract\'s pay '
  + 'rules. It can\'t see corrections already on the way or special '
  + 'agreements, so it isn\'t proof that your pay is wrong.';

function draw(r) {
  RESULT.replaceChildren();
  RESULT.appendChild(el('h3', '', headline(r)));
  const sum = summary(r);
  if (sum) RESULT.appendChild(el('p', '', sum));

  if (r.findings.length) {
    const list = el('ul', 'stub-found');
    r.findings.forEach(f => {
      const li = el('li');
      li.append(el('strong', '', named(f.check)), sentence(f.says));
      if (f.citation) li.appendChild(el('cite', '', f.citation));
      list.appendChild(li);
    });
    RESULT.appendChild(list);
  }
  if (r.blanks.length) {
    RESULT.appendChild(el('p', 'stub-fine stub-blanks',
      `You left these blank, so we counted them as zero: `
      + `${r.blanks.map(b => BLANKS[b] || b).join(', ')}.`));
  }
  if (r.skipped.length) {
    RESULT.appendChild(el('h4', '', "What we couldn't check"));
    const list = el('ul', 'stub-skipped');
    r.skipped.forEach(k => {
      const li = el('li');
      li.append(el('strong', '', named(k.check)), sentence(k.why));
      if (k.needs) li.append(` To check it, we'd need ${k.needs}.`);
      list.appendChild(li);
    });
    RESULT.appendChild(list);
  }
  if (r.checked.length) {
    RESULT.appendChild(el('h4', '', 'What we checked'));
    const list = el('ul', 'stub-matched');
    r.checked.forEach(c => list.appendChild(el('li', '', named(c))));
    RESULT.appendChild(list);
  }
  RESULT.appendChild(el('p', 'stub-fine stub-disclaimer', FINE));

  const actions = el('div', 'stub-actions');
  const button = (text, act) => {
    const b = el('button', '', text);
    b.type = 'button';
    b.addEventListener('click', () => act(b));
    actions.appendChild(b);
  };
  button('Change my numbers', () => show('form'));
  if (navigator.clipboard) {
    button('Copy results', async (b) => {
      try {
        await navigator.clipboard.writeText(asText(r));
        b.textContent = 'Copied';
      } catch { b.textContent = "Couldn't copy"; }
      setTimeout(() => { b.textContent = 'Copy results'; }, 2000);
    });
  }
  button('Clear everything', () => {
    FORM.reset();
    reading += 1;
    say('');
    OTHER.replaceChildren();
    count();
    clearErrors();
    RESULT.replaceChildren();
    show('form');
  });
  RESULT.appendChild(actions);
}

function asText(r) {
  const out = ['Pay stub check (Union Buddy)', headline(r), summary(r)];
  r.findings.forEach(f => out.push(`- ${named(f.check)}: ${sentence(f.says)}`
    + (f.citation ? ` ${f.citation}` : '')));
  if (r.checked.length) {
    out.push(`Matches: ${r.checked.map(named).join(', ')}`);
  }
  if (r.skipped.length) {
    out.push(`Not checked: ${r.skipped.map(k => named(k.check)).join(', ')}`);
  }
  out.push(FINE);
  return out.filter(Boolean).join('\n');
}

function show(which) {
  FORM.hidden = which !== 'form';
  RESULT.hidden = which !== 'result';
  document.getElementById('stub-scroll').scrollTop = 0;
  if (which === 'result') RESULT.focus({ preventScroll: true });
}

FORM.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (GO.disabled) return;
  clearErrors();
  GO.disabled = true;
  GO.textContent = 'Checking…';
  try {
    const res = await fetch('/stub-check', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(read()),
    });
    const data = await res.json().catch(() => ({}));
    if (data.errors) showErrors(data.errors);
    else if (!res.ok) fail(data.error || 'Something went wrong. Try again.');
    else { draw(data); show('result'); }
  } catch {
    fail("Couldn't reach the site. Your numbers are still here, so check "
      + 'your signal and try again.');
  } finally {
    GO.disabled = false;
    GO.textContent = 'Check my stub';
  }
});
document.getElementById('stub-add').addEventListener(
  'click', () => addLine().focus());

/* ---------- getting here and leaving ------------------------------------- */

document.getElementById('nav-stub').addEventListener('click', (e) => {
  e.preventDefault();
  ['updates', 'room'].forEach(
    id => document.getElementById(id)?.setAttribute('hidden', ''));
  ['.chat-area', '.chat-input-area'].forEach(
    q => document.querySelector(q)?.setAttribute('hidden', ''));
  VIEW.hidden = false;
  document.querySelectorAll('.nav-menu .nav-item').forEach(li =>
    li.classList.toggle('active', !!li.querySelector('#nav-stub')));
  document.body.classList.remove('sidebar-open');
});
// The view being opened shows itself; this one only has to get out of the way.
['nav-contract', 'nav-room', 'nav-updates'].forEach(id =>
  document.getElementById(id)?.addEventListener(
    'click', () => { VIEW.hidden = true; }));
