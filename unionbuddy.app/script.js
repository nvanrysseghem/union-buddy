const messagesContainer = document.getElementById('messages');
const form = document.getElementById('chat-form');
const input = document.getElementById('message-input');

const ASSET_BASE = 'https://storage.googleapis.com/unionbuddy.app';

// Configure marked.js options
marked.setOptions({
  gfm: true,
  breaks: true,
  tables: true,
  headerIds: false,
  mangle: false,
  sanitize: false,
  smartLists: true,
  smartypants: false
});

console.log('Marked options set in script.js');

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
    console.log('Received answer:', answer); // Log the answer for debugging
    await addMessage('assistant', answer);
  } catch (err) {
    console.error('Chat error:', err);
    await addMessage('assistant', '😞 Sorry, something went wrong.');
  }
});

// Convert markdown to HTML with marked.js
const markdownToHtml = (md) => {
  try {
    console.log('Original markdown:', md);
    // Force marked to treat the content as GFM with tables
    const renderedHTML = marked.parse(md, { gfm: true, tables: true });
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

// Temporary debugging function - Add this to easily test the Markdown rendering
window.testMarkdown = function() {
  const testMarkdown = `
## Vacation Time Entitlement

| Years of Service | Hours | Days |
|------------------|-------|------|
| 0 but < 1 year   | 40    | 5    |
| 1 but < 3 years  | 40    | 5    |
| 3 but < 5 years  | 60    | 7.5  |
| 5 but < 10 years | 80    | 10   |
| 10 but < 15 years| 100   | 12.5 |
| 15 but < 20 years| 120   | 15   |
| 20 or more years | 160   | 20   |

Would you like more information about vacation scheduling?
  `;
  
  addMessage('assistant', testMarkdown);
  console.log('Test markdown added');
};

// Uncomment to run test when page loads
// window.addEventListener('DOMContentLoaded', () => {
//   setTimeout(() => window.testMarkdown(), 1000);
// });
