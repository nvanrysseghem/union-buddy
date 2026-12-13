"""The question must sit at the top and stay there while the answer streams.

Needs playwright and chromium, which the Cloud Shell does not have by
default, so this is not part of the ordinary test run:

    pip install playwright && playwright install chromium
    python3 tests/scroll_check.py

It loads the real functions out of script.js rather than a retyped copy,
so it fails if the behaviour there changes. Against the old code -- which
set scrollTop = scrollHeight on every append -- the view takes thirteen
different positions while one answer streams in, which is what made it
feel like jumping.
"""
import re, pathlib
from playwright.sync_api import sync_playwright

src = pathlib.Path("/home/claude/union-buddy/unionbuddy.app/script.js").read_text()
start = src.index("  const SCROLL_PAD = 12;")
end = src.index("  const appendMessage =")
LOGIC = src[start:end]          # the real functions, not a retyped copy

PAGE = """
<style>
  *, *::before, *::after { box-sizing: border-box; }
  body { margin: 0; }
  #shell { display: flex; flex-direction: column; height: 600px; }
  #chat {
    flex: 1; overflow-y: auto;
    padding: 16px 20px calc(24px + var(--tail-pad, 0px));
  }
  .message { padding: 10px; margin: 8px 0; background: #eee; }
  .message.user { background: #cde; }
</style>
<div id="shell"><div id="chat"></div></div>
<script>
const chat = document.getElementById('chat');
__LOGIC__
window.add = (who, text) => {
  let msg = who === 'assistant'
    ? chat.querySelector('.message.assistant:last-child') : null;
  if (!msg) {
    msg = document.createElement('div');
    msg.className = 'message ' + who;
    chat.appendChild(msg);
  }
  msg.textContent = text;
  if (who === 'user') anchorLatestQuestion(); else sizeTailPad();
};
window.state = () => {
  const q = chat.querySelectorAll('.message.user');
  const anchor = q[q.length - 1];
  return {
    scrollTop: Math.round(chat.scrollTop),
    qOffset: Math.round(anchor.offsetTop),
    qOnScreen: Math.round(anchor.getBoundingClientRect().top
                          - chat.getBoundingClientRect().top),
    pad: getComputedStyle(chat).getPropertyValue('--tail-pad').trim(),
    bubbles: chat.querySelectorAll('.message.assistant').length,
  };
};
</script>
""".replace("__LOGIC__", LOGIC)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 500, "height": 700})
    pg.set_content(PAGE)
    pg.add_style_tag(content="#chat { scroll-behavior: auto; }")  # no animation in test

    for i in range(3):
        pg.evaluate(f"add('user', 'older question {i}')")
        pg.evaluate(f"add('assistant', '{'old answer. ' * 40}')")
    before = pg.evaluate("chat.querySelectorAll('.message.assistant').length")

    pg.evaluate("add('user', 'How many bereavement days do I get?')")
    asked = pg.evaluate("state()")

    seen = []
    for n in range(1, 13):
        pg.evaluate(f"add('assistant', '{'answer text. ' * (n * 12)}')")
        seen.append(pg.evaluate("state()"))

    ok = []
    ok.append(("question lands at top of view", abs(asked["qOnScreen"]) <= 20,
               f"{asked['qOnScreen']}px from top"))
    moved = {s["scrollTop"] for s in seen} | {asked["scrollTop"]}
    ok.append(("view never moves while streaming", len(moved) == 1,
               f"scrollTop values: {sorted(moved)}"))
    ok.append(("question still on screen at the end",
               abs(seen[-1]["qOnScreen"]) <= 20,
               f"{seen[-1]['qOnScreen']}px from top"))
    ok.append(("one bubble for the whole stream",
               seen[-1]["bubbles"] - before == 1,
               f"{seen[-1]['bubbles'] - before} new"))
    ok.append(("padding collapses once the answer is long",
               seen[-1]["pad"] in ("0px", ""), f"pad={seen[-1]['pad']}"))

    # short answer: padding should hold the question at the top
    pg.evaluate("add('user', 'short one?')")
    pg.evaluate("add('assistant', 'Three days.')")
    short = pg.evaluate("state()")
    ok.append(("short answer keeps its question at the top",
               abs(short["qOnScreen"]) <= 20, f"{short['qOnScreen']}px, pad={short['pad']}"))

    for name, passed, detail in ok:
        print(f"  {'ok  ' if passed else 'FAIL'} {name}  ({detail})")
    b.close()
    raise SystemExit(0 if all(p for _, p, _ in ok) else 1)
