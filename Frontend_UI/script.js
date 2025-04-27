const messagesContainer = document.getElementById('messages');
const form = document.getElementById('chat-form');
const input = document.getElementById('message-input');

form.addEventListener('submit', async e => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  input.value = '';

  // show user message
  await addMessage('user', text);

  // fetch assistant reply
  try {
    const res = await fetch('https://cloudrun-1031265233885.us-central1.run.app/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text })
    });
    const { answer } = await res.json();
    await addMessage('assistant', answer);
  } catch (err) {
    console.error(err);
    await addMessage('assistant', '😞 Sorry, something went wrong.');
  }
});

function addMessage(sender, text) {
  return new Promise(resolve => {
    const el = document.createElement('div');
    el.className = `message ${sender}`;
    const avatar = sender === 'user'
      ? 'https://storage.googleapis.com/unionbuddy.app/user.png'
      : 'https://storage.googleapis.com/unionbuddy.app/logo.png';

    el.innerHTML = `
      <div class="avatar"><img src="${avatar}" alt="${sender}"/></div>
      <div class="text">${text}</div>
    `;
    messagesContainer.appendChild(el);
    messagesContainer.scrollTo({ top: messagesContainer.scrollHeight, behavior: 'smooth' });
    // wait for CSS animation to complete
    el.addEventListener('animationend', () => resolve(), { once: true });
  });
}
