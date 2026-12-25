// Union Buddy: what each book is called and what colour its cover is.
//
// Members know these by colour: it is how you pick one off the shelf. The
// colours are sampled from the covers, so a source here and the book
// in your hand match. Keyed on the name each book is stored under, which is
// the list in load-benefit-books.sh.
//
// A book with no colour here gets an outline rather than a guess. Schedule
// "A" is yellow (#FFCF00) and Office & Clerical / Engineering is black, if
// they are ever loaded.
//
// A plain script, not a module, because script.js is one.
(function () {
  const BOOKS = {
    'National Agreement': { color: '#9F003A' },
    'LMA Book': { name: 'Letters, Memoranda and Agreements (LMA)',
                  color: '#03536B' },
    'Exhibit B (Health Care)': {
      name: 'Exhibit B: Life, Disability and Health Care', color: '#577692' },
    'Exhibits C-F (SUB, Profit Sharing, Legal)': {
      name: 'Exhibits C\u2013F: SUB, Profit Sharing, Legal', color: '#FA951F' },
    'Pension Agreement': { color: '#9E9FA1' },
    'Savings Plan': { color: '#9795B6' },
    // All but the same red as the national. The gold frame on its cover is
    // how you tell them apart, so the frame comes too.
    'Local 1700 Agreement': { color: '#98012D', trim: '#A29161' },
  };

  const named = (source) => (BOOKS[source] && BOOKS[source].name) || source;

  // The book's name with a small cover beside it. The name is always there:
  // colour is a shortcut for people who can use it, never the only sign.
  const tag = (source, after) => {
    const el = document.createElement('span');
    el.className = 'book-tag';
    el.textContent = named(source) + (after || '');
    paint(el, source);
    return el;
  };
  // The cover alone, for where the name is said some other way.
  const cover = (source) => {
    const el = document.createElement('span');
    el.className = 'book-cover';
    paint(el, source);
    return el;
  };
  const paint = (el, source) => {
    const { color, trim } = BOOKS[source] || {};
    if (color) el.style.setProperty('--book-cover', color);
    if (trim) el.style.setProperty('--book-trim', trim);
  };

  window.unionBooks = { named, tag, cover, paint };
}());
