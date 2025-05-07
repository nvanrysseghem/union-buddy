const messagesContainer = document.getElementById('messages');
const form = document.getElementById('chat-form');
const input = document.getElementById('message-input');

// Confirmed bucket asset base URL
const ASSET_BASE = 'https://storage.googleapis.com/unionbuddy.app';

form.addEventListener('submit', async e => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  input.value = '';

  // Display the user's message
  await addMessage('user', text);

  // Fetch assistant reply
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

function addMessage(sender, text) {
  return new Promise(resolve => {
    const el = document.createElement('div');
    el.className = `message ${sender}`;

    // Use the confirmed public URLs
    const avatarUrl = sender === 'user'
      ? `${ASSET_BASE}/user.png`
      : `${ASSET_BASE}/logo.png`;

    el.innerHTML = `
      <div class="avatar">
        <img src="${avatarUrl}" alt="${sender} avatar" />
      </div>
      <div class="text">${text}</div>
    `;

    messagesContainer.appendChild(el);
    messagesContainer.scrollTo({ top: messagesContainer.scrollHeight, behavior: 'smooth' });

    // Wait for CSS animation to finish before resolving
    el.addEventListener('animationend', () => resolve(), { once: true });
  });
}
