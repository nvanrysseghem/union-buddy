const messagesContainer = document.getElementById('messages');
const form = document.getElementById('chat-form');
const input = document.getElementById('message-input');

form.addEventListener('submit', async e => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  input.value = '';

  // display the user's message
  await addMessage('user', text);

  // send to backend and display reply
  try {
    const res = await fetch('https://cloudrun-1031265233885.us-central1.run.app/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text })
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

    // point at your bucket assets
    const base = 'https://storage.googleapis.com/frontend_ui';
    const avatar = sender === 'user'
      ? `${base}/user.png`
      : `${base}/logo.png`;

    el.innerHTML = `
      <div class="avatar"><img src="${avatar}" alt="${sender}" /></div>
      <div class="text">${text}</div>
    `;
    messagesContainer.appendChild(el);
    messagesContainer.scrollTo({ top: messagesContainer.scrollHeight, behavior: 'smooth' });

    // wait for entry animation to finish before resolving
    el.addEventListener('animationend', () => resolve(), { once: true });
  });
}
