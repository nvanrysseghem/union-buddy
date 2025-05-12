// Wait for DOM and marked.js to be ready
document.addEventListener('DOMContentLoaded', function() {
    const messagesContainer = document.getElementById('messages');
    const form = document.getElementById('chat-form');
    const input = document.getElementById('message-input');

    const ASSET_BASE = 'https://storage.googleapis.com/unionbuddy.app';

    // Check if marked is available
    if (typeof marked === 'undefined') {
        console.error('Marked.js is not loaded! Tables will not render correctly.');
    } else {
        // Configure marked.js
        marked.setOptions({
            gfm: true,
            breaks: true,
            tables: true,
            headerIds: false,
            mangle: false,
            sanitize: false
        });
        console.log('Marked.js configured in script.js');
    }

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

    // Convert markdown to HTML
    function markdownToHtml(md) {
        try {
            console.log('Converting markdown to HTML:', md);
            
            // Safe fallback if marked is not available
            if (typeof marked === 'undefined') {
                console.error('Marked library not available, using fallback');
                // Basic fallback for tables (very simplified)
                const withLineBreaks = md.replace(/\n/g, '<br>');
                return `<p>${withLineBreaks}</p>`;
            }
            
            // Use marked to convert markdown to HTML
            const renderedHTML = marked.parse(md);
            console.log('Rendered HTML:', renderedHTML);
            return renderedHTML;
        } catch (err) {
            console.error('Markdown parsing error:', err);
            return `<p>Error rendering: ${md}</p>`;
        }
    }

    function addMessage(sender, text) {
        return new Promise(resolve => {
            const el = document.createElement('div');
            el.className = `message ${sender}`;

            const avatarUrl = sender === 'user'
                ? `${ASSET_BASE}/user.png`
                : `${ASSET_BASE}/logo.png`;

            // Process the text if it's from the assistant
            let processedText = text;
            
            // Replace markdown table with HTML table for better visualization if needed
            if (sender === 'assistant' && text.includes('| Years of Service |')) {
                console.log('Message contains a table, rendering as HTML');
            }
            
            // Generate the HTML for the message content
            const htmlContent = markdownToHtml(processedText);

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

    // Add test function to window for debugging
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
});
