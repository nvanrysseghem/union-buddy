// Union Buddy — plant update summaries, as something to read through.
//
// The chat can answer about any episode and should stay the quickest way
// in: a member who learns they can simply ask has learned something that
// works for the books too. But asking is a poor way to go back through
// four months of meetings, and the chat scroll is a worse one. So this
// is the shelf: every reviewed episode, newest first, open one and read
// it.
//
// Reads /podcast, which serves only episodes a person at the Local has
// checked against the recording. A draft never reaches this file, which
// is why nothing here filters for one — the gate is on the server, where
// it cannot be skipped by a stale page.

const BODY = document.getElementById('updates-body');
const VIEW = document.getElementById('updates');

// How many points an episode opens with. Matches PODCAST_SHORT_BULLETS
// on the server so the two surfaces agree about what an episode is
// mostly about; a member who asks in the chat and then opens the screen
// should not be shown a different five.
const SHORT = 5;

const CHANNEL = 'https://youtube.com/@uawlocal-1700';

let loaded = null;   // the fetch promise, so switching views twice is one call

/* ---------- small helpers ------------------------------------------------ */

// "32:36" -> 1956. Returns null for anything it cannot read, and a
// timestamp it cannot read is printed as plain text rather than linked:
// a link to the wrong minute of a fifty-minute video wastes more of a
// member's time than no link at all. Same rule as the server's.
function seconds(stamp) {
  const parts = String(stamp || '').trim().split(':');
  if (parts.length < 2 || parts.length > 3) return null;
  if (!parts.every(p => /^\d+$/.test(p))) return null;
  const nums = parts.map(Number);
  if (nums.slice(1).some(n => n > 59)) return null;
  return nums.reduce((acc, n) => acc * 60 + n, 0);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

// 2026-12-18 -> "18 December 2026". Done here rather than on the server
// because the server sends the date a machine sorts by, and this is the
// one a person reads.
function readableDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
  if (!m) return iso || '';
  const months = ['January', 'February', 'March', 'April', 'May', 'June',
                  'July', 'August', 'September', 'October', 'November',
                  'December'];
  const name = months[Number(m[2]) - 1];
  if (!name) return iso;
  return `${Number(m[3])} ${name} ${m[1]}`;
}

/* ---------- one episode -------------------------------------------------- */

function bulletRow(b, url) {
  const row = el('li', 'shelf-point');
  const secs = seconds(b.at);
  if (b.at && secs !== null && url) {
    const a = el('a', 'shelf-at', b.at);
    a.href = `${url}${url.includes('?') ? '&' : '?'}t=${secs}s`;
    // Opens YouTube without taking the app with it: a member who taps a
    // timestamp to check one thing should come back to where they were.
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    row.appendChild(a);
  } else if (b.at) {
    row.appendChild(el('span', 'shelf-at shelf-at-plain', b.at));
  }
  row.appendChild(el('span', 'shelf-said', b.point || ''));
  return row;
}

function pointsFor(ep) {
  const all = (ep.bullets || []).filter(b => (b.point || '').trim());
  const keyed = all.filter(b => b.key === true);
  // A human can mark what matters. Until someone has, the opening points
  // stand in — and the wording below says "first", not "main", because
  // nobody has made that judgement yet.
  const lead = keyed.length ? keyed.slice(0, SHORT) : all.slice(0, SHORT);
  return { all, lead, picked: keyed.length > 0 };
}

function renderEpisode(ep) {
  const item = el('article', 'shelf-item');
  const { all, lead, picked } = pointsFor(ep);

  const head = el('button', 'shelf-open');
  head.type = 'button';
  head.setAttribute('aria-expanded', 'false');
  head.appendChild(el('span', 'shelf-when', readableDate(ep.published)));
  head.appendChild(el('span', 'shelf-name', ep.title || 'Plant update'));
  head.appendChild(el('span', 'shelf-count',
                      `${all.length} point${all.length === 1 ? '' : 's'}`));
  item.appendChild(head);

  const panel = el('div', 'shelf-panel');
  panel.hidden = true;
  const list = el('ul', 'shelf-points');
  panel.appendChild(list);

  let showingAll = all.length <= lead.length;

  const paint = () => {
    list.replaceChildren();
    (showingAll ? all : lead).forEach(b => list.appendChild(
      bulletRow(b, ep.url)));
  };

  if (!showingAll) {
    const more = el('button', 'shelf-more');
    more.type = 'button';
    more.textContent = picked
      ? `Show all ${all.length} points`
      : `Show all ${all.length} points (these are the first ${lead.length})`;
    more.addEventListener('click', () => {
      showingAll = true;
      paint();
      more.remove();
    });
    panel.appendChild(more);
  }

  if (ep.url) {
    const watch = el('a', 'shelf-watch', 'Watch the episode');
    watch.href = ep.url;
    watch.target = '_blank';
    watch.rel = 'noopener noreferrer';
    panel.appendChild(watch);
  }

  paint();
  item.appendChild(panel);

  head.addEventListener('click', () => {
    const open = head.getAttribute('aria-expanded') === 'true';
    head.setAttribute('aria-expanded', open ? 'false' : 'true');
    panel.hidden = open;
  });

  return item;
}

/* ---------- the shelf ---------------------------------------------------- */

function renderAll(episodes) {
  BODY.replaceChildren();
  if (!episodes.length) {
    const note = el('p', 'shelf-note');
    note.textContent =
      'No summaries yet. Episodes are on the Local 1700 YouTube channel; ' +
      'a summary shows up here once someone at the Local has checked it ' +
      'against the recording.';
    BODY.appendChild(note);
    return;
  }
  episodes.forEach(ep => BODY.appendChild(renderEpisode(ep)));

  const foot = el('p', 'shelf-note');
  foot.textContent =
    'These are summaries of what was said at the Local, not contract ' +
    'language, so they carry no citation. For anything that turns on the ' +
    'exact words, watch the episode or ask your committeeperson.';
  BODY.appendChild(foot);

  // The channel link, and the fact that the chat can answer about any of
  // these. Both used to live on a rail entry that this screen replaced,
  // and dropping that entry would otherwise have taken them with it --
  // the asking especially, which is worth knowing because it works for
  // the books too.
  const more = el('p', 'shelf-note');
  more.append('Older episodes, and the recordings themselves, are on the ');
  const chan = el('a', 'shelf-channel', 'Local 1700 YouTube channel');
  chan.href = CHANNEL;
  chan.target = '_blank';
  chan.rel = 'noopener noreferrer';
  more.append(chan, '. You can also ask in the chat \u2014 try "what did '
                    + 'the podcast say about benefits?"');
  BODY.appendChild(more);
}

function load() {
  if (loaded) return loaded;
  loaded = fetch('/podcast')
    .then(r => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then(data => data.episodes || [])
    .catch(err => {
      // The fetch is retried on the next visit rather than cached as a
      // failure: a member who lost signal in the plant and came back
      // should not have to reload the app to see a summary.
      loaded = null;
      throw err;
    });
  return loaded;
}

export function showUpdates(on) {
  VIEW.hidden = !on;
  document.querySelector('.chat-area')?.toggleAttribute('hidden', on);
  document.querySelector('.chat-input-area')?.toggleAttribute('hidden', on);
  // Hide the member chat when opening, and leave it alone when closing:
  // closing happens by way of another view's nav entry, and that view
  // decides what should be on screen. toggleAttribute(name, undefined)
  // TOGGLES rather than clears, which showed the room view on the way
  // out of here until this was spelled out.
  if (on) document.getElementById('room')?.setAttribute('hidden', '');
  if (!on) return;

  BODY.replaceChildren(
    el('p', 'shelf-note shelf-loading', 'Loading summaries…'));
  load().then(renderAll).catch(() => {
    BODY.replaceChildren(el('p', 'shelf-note',
      'Could not load the summaries just now. Check your signal and ' +
      'try again — the episodes themselves are on the Local 1700 ' +
      'YouTube channel either way.'));
  });
}

// Which nav entry is lit. With two views nobody noticed that the class
// never moved: "Contract benefits" stayed highlighted in the member
// chat too. With three it reads as a bug, and an interface that says
// you are somewhere you are not is worse than one that says nothing.
function markActive(id) {
  document.querySelectorAll('.nav-menu .nav-item').forEach(li => {
    li.classList.toggle('active', !!li.querySelector(`#${id}`));
  });
}

document.getElementById('nav-updates')?.addEventListener('click', (e) => {
  e.preventDefault();
  showUpdates(true);
  markActive('nav-updates');
  document.body.classList.remove('sidebar-open');
});

// These put something in the chat, so the chat has to be on screen. From
// any other view they used to work behind it and look like nothing happened.
document.addEventListener('click', (e) => {
  if (e.target.closest('#new-chat, .resource-link, #recent-chats .rail-item')
      && document.querySelector('.chat-area')?.hidden) {
    document.getElementById('nav-contract')?.click();
  }
}, true);

// Leaving for either of the other two views. room.js owns its own nav
// entry and shows its own view; this closes ours and moves the light.
['nav-contract', 'nav-room'].forEach(id => {
  document.getElementById(id)?.addEventListener('click', () => {
    VIEW.hidden = true;
    markActive(id);
  });
});

// Getting back to the books must not depend on room.js.
//
// It did, and the browser test found it: "Contract benefits" worked
// only because room.js's handler called showRoom(false), which happens
// to un-hide the chat. room.js imports Firebase from a CDN, so if that
// import fails -- blocked network, bad signal in the plant, an outage
// -- its listeners never attach, and a member who had opened any other
// view could not get back to the one thing this app is for.
//
// Two handlers now restore the chat and they do not conflict: both
// want it visible.
document.getElementById('nav-contract')?.addEventListener('click', (e) => {
  e.preventDefault();
  document.getElementById('room')?.setAttribute('hidden', '');
  document.querySelector('.chat-area')?.removeAttribute('hidden');
  document.querySelector('.chat-input-area')?.removeAttribute('hidden');
  document.body.classList.remove('sidebar-open');
});
