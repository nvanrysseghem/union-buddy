const messagesContainer = document.getElementById('messages');
const form = document.getElementById('chat-form');
const input = document.getElementById('message-input');

const ASSET_BASE = 'https://storage.googleapis.com/unionbuddy.app';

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
    return marked.parse(md);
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

    el.innerHTML = `
      <div class="avatar">
        <img src="${avatarUrl}" alt="${sender} avatar" />
      </div>
      <div class="text">${markdownToHtml(text)}</div>
    `;

    messagesContainer.appendChild(el);
    messagesContainer.scrollTo({ top: messagesContainer.scrollHeight, behavior: 'smooth' });
    resolve();
  });
}

// If you want to test with an initial message
// window.addEventListener('DOMContentLoaded', async () => {
//   setTimeout(async () => {
//     await addMessage('assistant', 'Hello! I\'m Union Buddy, here to help with UAW-Stellantis contract questions. What would you like to know?');
//   }, 500);
// });
