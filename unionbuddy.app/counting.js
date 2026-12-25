// Union Buddy: counting visits, and the switch that stops it.
//
// Two counts. Our own daily totals (usage.py), which hold no row for a
// question or a person, and Google Analytics, which is told which screen was
// opened and that a question was answered. It is never told the question,
// the answer, the plant, anything about pay, or that somebody opened the
// member chat.
//
// Not called analytics.js because ad blockers block that name. Nothing else
// may depend on this file having loaded.
(function () {
  // From the script tag in index.html. Empty means Analytics is not set up,
  // and then nothing is loaded from Google.
  const ID = document.currentScript.dataset.google || '';
  const KEY = 'unionBuddyNotCounted';
  const HOME = 'https://unionbuddy.app';
  const NAMES = {
    'nav-contract': ['Contract answers', '/'],
    'nav-updates': ['Plant updates', '/plant-updates'],
    'nav-timeoff': ['My time off', '/my-time-off'],
    'nav-stub': ['Check my pay stub', '/check-my-pay-stub'],
    'nav-privacy': ['Privacy', '/privacy'],
  };

  let off = false;
  try { off = localStorage.getItem(KEY) === '1'; } catch (e) { /* private mode */ }
  let started = false;

  const allowed = () => ID && !off
    && navigator.globalPrivacyControl !== true
    && location.origin === HOME;

  function gtag() { window.dataLayer.push(arguments); }

  function start() {
    if (!allowed()) return;
    window[`ga-disable-${ID}`] = false;
    if (started) return;
    started = true;
    window.dataLayer = window.dataLayer || [];
    gtag('consent', 'default', {
      ad_storage: 'denied', ad_user_data: 'denied',
      ad_personalization: 'denied', analytics_storage: 'granted',
    });
    gtag('js', new Date());
    let from = '';
    try { from = new URL(document.referrer).origin; } catch (e) { /* none */ }
    gtag('config', ID, {
      send_page_view: false,
      allow_google_signals: false,
      allow_ad_personalization_signals: false,
      // Written out, not read from the address bar, so nothing that is ever
      // put in a link can reach Google.
      page_location: `${HOME}/`,
      page_referrer: from,
    });
    const script = document.createElement('script');
    script.async = true;
    script.src = `https://www.googletagmanager.com/gtag/js?id=${ID}`;
    document.head.append(script);
    screen('nav-contract');
  }

  function event(name, about) {
    if (started && allowed()) gtag('event', name, about || {});
  }

  function screen(nav) {
    const [title, path] = NAMES[nav] || [];
    if (title) event('page_view', { page_title: title, page_location: HOME + path });
  }

  function stop() {
    if (ID) window[`ga-disable-${ID}`] = true;
    document.cookie.split(';').map(c => c.split('=')[0].trim())
      .filter(name => /^_ga(_|$)/.test(name))
      .forEach(name => ['', '; domain=.unionbuddy.app'].forEach(where => {
        document.cookie = `${name}=; path=/; max-age=0${where}`;
      }));
  }

  window.UnionBuddyCount = {
    event,
    // Goes with each request, so our own totals leave this browser out too.
    headers: () => (off ? { 'X-Not-Counted': '1' } : {}),
  };

  const google = document.getElementById('privacy-google');
  if (google) google.hidden = !ID;
  const box = document.getElementById('count-me');
  if (box) {
    box.checked = !off;
    box.addEventListener('change', () => {
      off = !box.checked;
      try {
        if (off) localStorage.setItem(KEY, '1');
        else localStorage.removeItem(KEY);
      } catch (e) { /* lasts until the page closes */ }
      if (off) stop(); else start();
    });
  }
  document.addEventListener('click', (e) => {
    const link = e.target.closest('a[id^="nav-"]');
    if (link) screen(link.id);
  });
  start();
}());
