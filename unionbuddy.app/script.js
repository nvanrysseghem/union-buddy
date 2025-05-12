const messagesContainer = document.getElementById('messages');
const form = document.getElementById('chat-form');
const input = document.getElementById('message-input');

const ASSET_BASE = 'https://storage.googleapis.com/unionbuddy.app';

// Configure marked.js options before using it
marked.setOptions({
  gfm: true,
  tables: true,
  breaks: true,
  pedantic: false,
  sanitize: false,
  smartLists: true,
  smartypants: false
});

form.addEventListener('submit', async e => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  input.value = '';

  await addMessage('user', text);

  try {
    const res = await fetch('https://cloudrun-1031265233885.us-central1.run.app/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: text })
    });
    const { answer } = await res.json();
    await addMessage('assistant', answer);
  } catch (err) {
    console.error('Chat error:', err);
    await addMessage('assistant', '😞 Sorry, something went wrong.');
  }
});

// Properly convert markdown to HTML with marked.js
const markdownToHtml = (md) => {
  try {
    const renderedHTML = marked.parse(md);
    console.log('Original markdown:', md);
    console.log('Rendered HTML:', renderedHTML);
    return renderedHTML;
  } catch (err) {
    console.error('Markdown parsing error:', err);
    return `<p>Error rendering markdown: ${md}</p>`;
  }
};

function addMessage(sender, text) {
  return new Promise(resolve => {
    const el = document.createElement('div');
    el.className = `message ${sender}`;

    const avatarUrl = sender === 'user'
      ? `${ASSET_BASE}/user.png`
      : `${ASSET_BASE}/logo.png`;

    // Generate the HTML for the message content
    const htmlContent = markdownToHtml(text);

    el.innerHTML = `
      <div class="avatar">
        <img src="${avatarUrl}" alt="${sender} avatar" />
      </div>
      <div class="text">${htmlContent}</div>
    `;

    messagesContainer.appendChild(el);
    messagesContainer.scrollTo({ top: messagesContainer.scrollHeight, behavior: 'smooth' });
    resolve();
  });
}
