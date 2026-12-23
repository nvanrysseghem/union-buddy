// Union Buddy: reading an FCA weekly pay statement out of its PDF.
//
// This all happens in the member's browser. The file has their name,
// address, employee ID and part of a bank account number in it, and none of
// that is any of ours, so the file is never sent. Only the boxes are, and
// only when the member taps Check.
//
// The PDF holds real text with a position for every piece, so nothing here
// is guessed. A figure belongs to the label on its line and to the column
// heading it sits under. Anything that does not fit is left blank for the
// member to fill in, because a wrong number here becomes a wrong claim
// about somebody's pay.

const LIB = '/pdfjs/pdf.min.js';
const WORKER = '/pdfjs/pdf.worker.min.js';
const MAX_BYTES = 10 * 1024 * 1024;

/* A problem worded for the member. Anything else is a bug and gets the
   general message instead. */
export class CannotRead extends Error {}

const TYPE_IT = 'You can still type the numbers in below.';

/* ---------- from positioned text to boxes --------------------------------- */

const sameLine = (a, b) => Math.abs(a.y - b.y) < 2.5;
const plain = (s) => s.toLowerCase().replace(/\s+/g, ' ').replace(/:$/, '')
  .trim();

// "$1,234.56" -> "1234.56"; "-$5.00", "($5.00)" and "$5.00-" -> "-5.00".
// null for anything else.
export function figure(text) {
  let t = String(text).replace(/[$,\s]/g, '');
  let sign = '';
  const wrapped = /^\((.+)\)$/.exec(t) || /^-(.+)$/.exec(t)
    || /^(.+)-$/.exec(t);
  if (wrapped) { sign = '-'; [, t] = wrapped; }
  return /^(\d+(\.\d*)?|\.\d+)$/.test(t) ? sign + t : null;
}

const LINES = {
  'actual pay': ['actual_hours', 'actual_amount'],
  'excess pay': ['excess_hours', 'excess_amount'],
  'cola': [null, 'cola'],
  'shift premium': [null, 'shift_premium'],
  'total': [null, 'total'],
};
// Extra lines that are not time off. With only these, or none, no paid time
// off was on the stub and that box can say 0.
const NOT_TIME_OFF = /adjustment|award|bonus|profit sharing/i;

function readEarnings(items) {
  const title = items.find(i => plain(i.str) === 'earnings');
  if (!title) return null;
  const heads = {};
  for (const name of ['hours', 'amount', 'ytd']) {
    heads[name] = items.find(i => sameLine(i, title) && i.x > title.x
                                  && plain(i.str) === name);
    if (!heads[name]) return null;
  }
  // Figures are right-aligned, so a figure goes with the heading whose right
  // edge is nearest. The far side of the page is another table.
  const edge = heads.ytd.right + 40;
  const column = (i) => Object.keys(heads).reduce((best, name) =>
    Math.abs(heads[name].right - i.right) < Math.abs(heads[best].right - i.right)
      ? name : best);

  const labels = items.filter(i => i.y < title.y - 2.5
                                   && Math.abs(i.x - title.x) < 4)
    .sort((a, b) => b.y - a.y);
  const lines = [];
  for (const label of labels) {
    const line = { name: label.str.trim() };
    for (const i of items) {
      if (i !== label && sameLine(i, label) && i.x > label.x
          && i.right < edge) line[column(i)] = i.str;
    }
    const last = lines[lines.length - 1];
    if (last && !line.hours && !line.amount && !line.ytd) {
      last.name += ` ${line.name}`;   // "Presence at Work" / "Award"
      continue;
    }
    lines.push(line);
    if (plain(line.name) === 'total') return lines;
  }
  return null;   // no total: this is not the table we know
}

// The value printed next to a label, or undefined.
function beside(items, name, from = 0) {
  const label = items.find(i => i.x > from && plain(i.str) === name
                                && /:$/.test(i.str.trim()));
  return label && items.filter(i => sameLine(i, label) && i.x > label.x)
    .sort((a, b) => a.x - b.x)[0]?.str;
}

function readHoursBox(items, box, missing) {
  const rows = { 'double time': 'double', 'straight time': 'straight',
                 'time & one half': 'time_and_half' };
  for (const [name, key] of Object.entries(rows)) {
    const label = items.find(i => plain(i.str) === name);
    const ytd = label && items.filter(i => plain(i.str) === 'ytd'
        && i.x > label.x && i.y > label.y && i.y - label.y < 60)
      .sort((a, b) => a.y - b.y)[0];
    // Without the year to date heading there is no telling the two columns
    // apart, and a year of hours in one week is not a mistake to make for someone.
    const now = ytd && items.filter(i => sameLine(i, label) && i.x > label.x
                                         && i.right < ytd.x - 5);
    const value = now?.length === 1 ? figure(now[0].str) : null;
    if (value !== null) box[key] = value;
    else if (label && ytd && !now.length) box[key] = '';
    else missing.push(label?.str || name);
  }
}

/* items: [{str, x, right, y}], y upwards as a PDF counts it. Returns
   {boxes, other, period, missing, adds}. */
export function readStatement(items) {
  items = items.filter(i => i.str.trim());
  const lines = readEarnings(items);
  if (!lines) {
    throw new CannotRead("This doesn't look like the FCA weekly pay "
      + `statement we know how to read. ${TYPE_IT}`);
  }

  const boxes = {}, other = [], missing = [];
  let sum = 0;
  for (const line of lines) {
    const known = LINES[plain(line.name)];
    if (known && known[1] in boxes) {
      throw new CannotRead(`This statement has ${line.name} on it more than `
        + "once, and we can't check that kind yet. Your payroll office can "
        + 'explain how the lines were split.');
    }
    const amount = line.amount === undefined ? '' : figure(line.amount);
    const hours = line.hours === undefined ? '' : figure(line.hours);
    if (amount === null || hours === null) missing.push(line.name);
    if (plain(line.name) !== 'total') sum += Number(amount || 0);
    if (known) {
      if (known[0]) boxes[known[0]] = hours ?? '';
      boxes[known[1]] = amount ?? '';
    } else if (amount !== '') {
      other.push({ name: line.name, amount: amount ?? '' });
    }
  }
  if (!('actual_amount' in boxes) || boxes.actual_amount === '') {
    throw new CannotRead('This statement has no Actual Pay for the week, so '
      + "there are no worked hours for us to check.");
  }

  const middle = items.find(i => plain(i.str) === 'earnings').x + 200;
  for (const [key, name] of [['rate', 'rate/salary'], ['cola_rate', 'cola']]) {
    const value = figure(beside(items, name, middle) ?? '');
    if (value === null) missing.push(name === 'cola' ? 'COLA rate'
                                                     : 'Rate/Salary');
    boxes[key] = value ?? '';
  }
  readHoursBox(items, boxes, missing);
  boxes.counted_absence = other.every(o => NOT_TIME_OFF.test(o.name)) ? '0'
                                                                      : '';

  return {
    boxes, other, missing,
    period: readPeriod(items),
    // The statement's own arithmetic is a check on this reading of it.
    adds: Math.abs(sum - Number(boxes.total || 0)) < 0.02,
  };
}

// "December 7, 2026 - December 13," / "2026"
function readPeriod(items) {
  const label = items.find(i => plain(i.str) === 'benefit period');
  if (!label) return '';
  const said = items.filter(i => i.x > label.right && i.y <= label.y + 2.5
                                 && label.y - i.y < 13)
    .sort((a, b) => b.y - a.y || a.x - b.x).map(i => i.str.trim()).join(' ');
  const m = /^(\w+ \d+), \d{4} - (\w+ \d+, \d{4})/.exec(said);
  return m ? `${m[1]} to ${m[2]}` : '';
}

/* ---------- from a file to positioned text -------------------------------- */

let library = null;
let tries = 0;
function load() {
  // Some browsers remember that an import failed and never fetch it again,
  // so a second try has to ask for a different address.
  library ??= import(tries ? `${LIB}?try=${tries}` : LIB).then(lib => {
    lib.GlobalWorkerOptions.workerSrc = WORKER;
    return lib;
  }).catch(() => {
    library = null;   // so a lost signal can be tried again
    tries += 1;
    throw new CannotRead("Couldn't load the PDF reader. Check your signal "
      + `and try again. ${TYPE_IT}`);
  });
  return library;
}

export async function readFile(file) {
  if (file.size > MAX_BYTES) {
    throw new CannotRead(`That file is too big to be a pay stub. ${TYPE_IT}`);
  }
  const data = new Uint8Array(await file.arrayBuffer());
  if (!new TextDecoder('latin1').decode(data.subarray(0, 1024))
    .includes('%PDF-')) {
    throw new CannotRead("That file isn't a PDF. We can't read photos or "
      + `screenshots yet. ${TYPE_IT}`);
  }
  const lib = await load();
  const task = lib.getDocument({ data });
  try {
    const pdf = await task.promise;
    let any = false, problem = null;
    // One page in practice. A few, in case someone prints a month at once.
    for (let n = 1; n <= Math.min(pdf.numPages, 5); n += 1) {
      const text = await (await pdf.getPage(n)).getTextContent();
      const items = text.items.filter(i => i.str?.trim()).map(i => ({
        str: i.str, x: i.transform[4], right: i.transform[4] + i.width,
        y: i.transform[5] }));
      if (!items.length) continue;
      any = true;
      try {
        return { ...readStatement(items), more: pdf.numPages > n };
      } catch (e) {
        if (!(e instanceof CannotRead)) throw e;
        problem ??= e;
      }
    }
    if (any) throw problem;
    throw new CannotRead('This PDF is a picture of a stub, so there are no '
      + `numbers in it we can read. ${TYPE_IT}`);
  } catch (e) {
    if (e instanceof CannotRead) throw e;
    if (e?.name === 'PasswordException') {
      throw new CannotRead("This PDF has a password on it, so we can't open "
        + `it. ${TYPE_IT}`);
    }
    throw new CannotRead(`We couldn't read that PDF. ${TYPE_IT}`);
  } finally {
    task.destroy();
  }
}
