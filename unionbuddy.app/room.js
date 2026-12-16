// Union Buddy — member chat.
//
// Talks to Firestore directly rather than through the Flask app: messages
// arrive live, no polling, and authorization is enforced by security rules
// on Google's side rather than by anything in this file. Treat everything
// here as untrusted by the server, because it is.

import { initializeApp } from 'https://www.gstatic.com/firebasejs/13.1.0/firebase-app.js';
import {
  getAuth, GoogleAuthProvider, signInWithPopup, signOut, onAuthStateChanged
} from 'https://www.gstatic.com/firebasejs/13.1.0/firebase-auth.js';
import {
  getFirestore, doc, getDoc, setDoc, updateDoc, onSnapshot,
  collection, query, orderBy, limit, addDoc, deleteDoc, serverTimestamp, where
} from 'https://www.gstatic.com/firebasejs/13.1.0/firebase-firestore.js';

const firebaseConfig = {
  apiKey: 'AIzaSyD94IYO-Hx3q7NDN30OK43A0Oj2xL-iRLQ',
  authDomain: 'animated-spider-427401-f6.firebaseapp.com',
  projectId: 'animated-spider-427401-f6',
  storageBucket: 'animated-spider-427401-f6.firebasestorage.app',
  messagingSenderId: '1031265233885',
  appId: '1:1031265233885:web:1f87a536e284db5c84a434'
};

const RETENTION_DAYS = 30;
const MAX_CHARS = 2000;

const app = initializeApp(firebaseConfig);
const auth = getAuth(app);
const db = getFirestore(app);

const el = {
  room:   document.getElementById('room'),
  gate:   document.getElementById('room-gate'),
  body:   document.getElementById('room-body'),
  log:    document.getElementById('room-log'),
  form:   document.getElementById('room-form'),
  input:  document.getElementById('room-input'),
  count:  document.getElementById('room-count'),
  admin:  document.getElementById('room-admin'),
  sub:    document.getElementById('room-sub'),
  out:    document.getElementById('room-signout')
};

let me = null;          // firebase user
let profile = null;     // members/{uid} data
let stopMessages = null;
let stopProfile = null;
let stopRoster = null;

/* ---------- small helpers ---------------------------------------------- */

function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

function node(tag, className, text) {
  const n = document.createElement(tag);
  if (className) n.className = className;
  if (text != null) n.textContent = text;   // never innerHTML: this is user input
  return n;
}

function when(ts) {
  if (!ts) return '';
  const d = ts.toDate ? ts.toDate() : new Date(ts);
  return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

function gateMessage(title, detail, actionLabel, onAction) {
  el.body.hidden = true;
  el.admin.hidden = true;
  clear(el.gate);
  el.gate.hidden = false;
  el.gate.appendChild(node('h3', 'gate-title', title));
  el.gate.appendChild(node('p', 'gate-detail', detail));
  if (actionLabel) {
    const b = node('button', 'primary-btn', actionLabel);
    b.type = 'button';
    b.addEventListener('click', onAction);
    el.gate.appendChild(b);
  }
}

/* ---------- auth -------------------------------------------------------- */

async function signIn() {
  try {
    await signInWithPopup(auth, new GoogleAuthProvider());
  } catch (err) {
    if (err.code === 'auth/popup-closed-by-user') return;
    gateMessage(
      'Sign-in did not finish',
      'Check that pop-ups are allowed for this site, then try again.',
      'Try again', signIn
    );
  }
}

// A first sign-in creates the member's own record. The rules pin status to
// pending and role to member, so this grants nothing by itself.
async function ensureProfile(user) {
  const ref = doc(db, 'members', user.uid);
  const snap = await getDoc(ref);
  if (snap.exists()) return;
  await setDoc(ref, {
    uid: user.uid,
    email: user.email || '',
    displayName: user.displayName || 'Member',
    status: 'pending',
    role: 'member',
    createdAt: serverTimestamp()
  });
}

onAuthStateChanged(auth, async (user) => {
  if (stopProfile) { stopProfile(); stopProfile = null; }
  if (stopMessages) { stopMessages(); stopMessages = null; }
  if (stopRoster) { stopRoster(); stopRoster = null; }

  me = user;
  profile = null;
  if (el.out) el.out.hidden = !user;

  if (!user) {
    gateMessage(
      'Members only',
      'Sign in to see the room. New accounts are reviewed before they can read or post.',
      'Sign in with Google', signIn
    );
    if (el.sub) el.sub.textContent = '';
    return;
  }

  gateMessage('Checking your access', 'One moment.');

  try {
    await ensureProfile(user);
  } catch (err) {
    gateMessage('Could not set up your account', String(err.message || err), 'Sign out', () => signOut(auth));
    return;
  }

  // Live, so an approval lands without the member refreshing.
  stopProfile = onSnapshot(doc(db, 'members', user.uid), (snap) => {
    profile = snap.exists() ? snap.data() : null;
    applyProfile();
  }, (err) => {
    gateMessage('Could not read your access', String(err.message || err), 'Sign out', () => signOut(auth));
  });
});

// Listeners are torn down on sign-out, but access can also be taken away
// while the page is open. Without this, a banned member keeps a live
// listener that Firestore then rejects, and they see a load error rather
// than being told their access was removed.
function stopRoomListeners() {
  if (stopMessages) { stopMessages(); stopMessages = null; }
  if (stopRoster) { stopRoster(); stopRoster = null; }
}

function applyProfile() {
  if (!profile) {
    stopRoomListeners();
    gateMessage('Account not found', 'Sign out and in again.', 'Sign out', () => signOut(auth));
    return;
  }

  if (profile.status === 'banned') {
    stopRoomListeners();
    gateMessage('Access removed', 'Your access to the room has been removed. Speak to whoever runs this site.');
    return;
  }

  if (profile.status !== 'approved') {
    stopRoomListeners();
    gateMessage(
      'Waiting on approval',
      'Your request is in. Someone will approve it, and this page will open on its own when they do.',
      'Sign out', () => signOut(auth)
    );
    return;
  }

  el.gate.hidden = true;
  el.body.hidden = false;
  if (el.sub) {
    el.sub.textContent = `Signed in as ${profile.displayName}` +
      (profile.role === 'admin' ? ' · admin' : '');
  }
  watchMessages();
  if (profile.role === 'admin') {
    watchRoster();
  } else {
    // Demotion mid-session: drop the roster listener too, not just the panel.
    if (stopRoster) { stopRoster(); stopRoster = null; }
    el.admin.hidden = true;
  }
}

/* ---------- messages ---------------------------------------------------- */

function watchMessages() {
  if (stopMessages) return;
  const q = query(collection(db, 'messages'), orderBy('createdAt', 'desc'), limit(100));
  // includeMetadataChanges so a post that has not reached the server yet
  // can be shown as unsent. Firestore displays it the moment it is typed,
  // which on a dead spot in the plant looks exactly like success: tested
  // on 15 December in airplane mode, the message appeared with a blank
  // time and only got one on reconnect. There is no local persistence
  // configured, so the queue is in memory -- close the tab before the
  // signal returns and the post is gone, with no error and no trace.
  stopMessages = onSnapshot(q, { includeMetadataChanges: true }, (snap) => {
    const rows = [];
    snap.forEach(d => rows.push({
      id: d.id, ...d.data(), pending: d.metadata.hasPendingWrites
    }));
    rows.reverse();                       // oldest at top, newest at the bottom
    renderMessages(rows);
  }, (err) => {
    gateMessage('Could not load the room', String(err.message || err));
  });
}

function renderMessages(rows) {
  const atBottom = el.log.scrollHeight - el.log.scrollTop - el.log.clientHeight < 80;
  clear(el.log);

  if (!rows.length) {
    el.log.appendChild(node('li', 'room-empty', 'Nothing posted yet.'));
    return;
  }

  let lastUid = null;
  for (const m of rows) {
    const li = node('li', 'post'
      + (m.uid === me?.uid ? ' mine' : '')
      + (m.pending ? ' pending' : ''));
    if (m.uid !== lastUid) {
      const head = node('div', 'post-head');
      head.appendChild(node('span', 'post-who', m.displayName || 'Member'));
      head.appendChild(node('span', 'post-when',
        m.pending ? 'Sending…' : when(m.createdAt)));
      li.appendChild(head);
    }
    li.appendChild(node('p', 'post-text', m.text));

    // A pending post that opens a run says "Sending…" where its time
    // goes. One that continues a run has no header to say it in, and
    // dimming alone is ambiguous -- grey reads as old just as easily
    // as unsent. Say it in words either way.
    if (m.pending && m.uid === lastUid) {
      li.appendChild(node('span', 'post-pending', 'Sending…'));
    }

    if (profile?.role === 'admin') {
      const del = node('button', 'post-del', 'Delete');
      del.type = 'button';
      del.addEventListener('click', async () => {
        del.disabled = true;
        try { await deleteDoc(doc(db, 'messages', m.id)); }
        catch (e) { del.disabled = false; alert('Could not delete: ' + e.message); }
      });
      li.appendChild(del);
    }

    el.log.appendChild(li);
    lastUid = m.uid;
  }

  if (atBottom) el.log.scrollTop = el.log.scrollHeight;
}

el.form?.addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = el.input.value.trim();
  if (!text || !profile || profile.status !== 'approved') return;
  if (text.length > MAX_CHARS) return;

  el.input.value = '';
  updateCount();

  const expiresAt = new Date(Date.now() + RETENTION_DAYS * 86400 * 1000);
  try {
    await addDoc(collection(db, 'messages'), {
      uid: me.uid,
      displayName: profile.displayName || 'Member',
      text,
      createdAt: serverTimestamp(),
      expiresAt
    });
  } catch (err) {
    el.input.value = text;                // give the words back
    updateCount();
    alert('Could not post: ' + err.message);
  }
});

function updateCount() {
  if (!el.count) return;
  const n = el.input.value.length;
  el.count.textContent = n > MAX_CHARS - 200 ? `${n} / ${MAX_CHARS}` : '';
}

el.input?.addEventListener('input', updateCount);
el.input?.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    el.form.requestSubmit();
  }
});

/* ---------- admin: the approval queue ----------------------------------- */

function watchRoster() {
  if (stopRoster) return;
  el.admin.hidden = false;
  const q = query(collection(db, 'members'), where('status', '==', 'pending'));
  stopRoster = onSnapshot(q, (snap) => {
    const rows = [];
    snap.forEach(d => rows.push({ id: d.id, ...d.data() }));
    renderRoster(rows);
  }, () => { /* a non-admin losing the role simply stops seeing this */ });
}

function renderRoster(rows) {
  clear(el.admin);
  if (!rows.length) { el.admin.hidden = true; return; }
  el.admin.hidden = false;
  el.admin.appendChild(node('h3', 'admin-head', `${rows.length} waiting for approval`));

  for (const r of rows) {
    const row = node('div', 'admin-row');
    const who = node('div', 'admin-who');
    who.appendChild(node('span', 'admin-name', r.displayName || 'Member'));
    who.appendChild(node('span', 'admin-mail', r.email || ''));
    row.appendChild(who);

    const act = node('div', 'admin-act');
    for (const [label, status, cls] of [['Approve', 'approved', 'ok'], ['Reject', 'banned', 'no']]) {
      const b = node('button', 'admin-btn ' + cls, label);
      b.type = 'button';
      b.addEventListener('click', async () => {
        b.disabled = true;
        try { await updateDoc(doc(db, 'members', r.id), { status }); }
        catch (e) { b.disabled = false; alert('Failed: ' + e.message); }
      });
      act.appendChild(b);
    }
    row.appendChild(act);
    el.admin.appendChild(row);
  }
}

/* ---------- view switching ---------------------------------------------- */

export function showRoom(on) {
  el.room.hidden = !on;
  document.querySelector('.chat-area')?.toggleAttribute('hidden', on);
  document.querySelector('.chat-input-area')?.toggleAttribute('hidden', on);
}

document.getElementById('nav-room')?.addEventListener('click', (e) => {
  e.preventDefault();
  showRoom(true);
  document.body.classList.remove('sidebar-open');
});

document.getElementById('nav-contract')?.addEventListener('click', (e) => {
  e.preventDefault();
  showRoom(false);
  document.body.classList.remove('sidebar-open');
});

document.getElementById('room-signout')?.addEventListener('click', () => signOut(auth));
