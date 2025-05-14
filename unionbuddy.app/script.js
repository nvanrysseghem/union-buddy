document.addEventListener('DOMContentLoaded', () => {
  const chat = document.getElementById('chat');
  const form = document.getElementById('chat-form');
  const input = document.getElementById('user-input');
  const exampleButtons = document.querySelectorAll('.example');

  const appendMessage = (sender, text) => {
    const msg = document.createElement('div');
    msg.className = `message ${sender}`;
    msg.innerHTML = `<strong>${sender}:</strong> ${marked.parse(text)}`;
    chat.appendChild(msg);
    chat.scrollTop = chat.scrollHeight;
  };

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;

    appendMessage('You', text);
    input.value = '';

    try {
      const res = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: text })
      });
      const data = await res.json();
      appendMessage('Union Buddy', data.answer || 'No response.');
    } catch (err) {
      appendMessage('Union Buddy', 'Error getting response.');
    }
  });

  exampleButtons.forEach(button =>
    button.addEventListener('click', () => {
      input.value = button.textContent;
      input.focus();
    })
  );
});
