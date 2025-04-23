// Frontend UI script: Frontend_UI/script.js // Assumes you have an HTML form with id="chat-form" and an input with id="message-input"

document.getElementById('chat-form').addEventListener('submit', function (e) { e.preventDefault(); const input = document.getElementById('message-input'); const message = input.value.trim(); if (!message) return;

// Display the user's message
addMessage('user', message);
input.value = '';

// Send the message to the backend server
fetch('https://cloudrun-1031265233885.us-central1.run.app/chat', {
    method: 'POST',
    headers: {
        'Content-Type': 'application/json'
    },
    body: JSON.stringify({ message: message })
})
.then(response => response.json())
.then(data => {
    // Display the assistant's reply
    addMessage('assistant', data.answer);
})
.catch(err => {
    console.error('Chat error:', err);
    addMessage('assistant', 'Sorry, something went wrong.');
});

});

// Helper function to append messages to the chat window the const messagesContainer = document.getElementById('messages'); function addMessage(sender, text) { const messageElement = document.createElement('div'); messageElement.className = message ${sender};

// Choose the avatar based on sender
let avatarSrc = sender === 'user'
    ? 'https://storage.googleapis.com/unionbuddy.app/user.png'
    : 'https://storage.googleapis.com/unionbuddy.app/logo.png';

messageElement.innerHTML = `
    <img class="avatar" src="${avatarSrc}" alt="${sender}" />
    <div class="text">${text}</div>
`;
messagesContainer.appendChild(messageElement);
messagesContainer.scrollTop = messagesContainer.scrollHeight;

}
