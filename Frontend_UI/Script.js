document.getElementById('chat-form').addEventListener('submit', function (e) {
    e.preventDefault();
    const input = document.getElementById('message-input');
    const message = input.value;
    if (message) {
        addMessage('user', message);
        input.value = '';

        // Send the message to the backend server
        fetch('https://your-cloud-run-url.run.app/chat', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ prompt: message })
        })
        .then(response => response.json())
        .then(data => {
            addMessage('Union Buddy', data.choices[0].text);
        })
        .catch(error => {
            console.error('Error:', error);
            addMessage('Union Buddy', 'Sorry, there was an error processing your request.');
        });
    }
});

function addMessage(sender, text) {
    const messages = document.getElementById('messages');
    const messageElement = document.createElement('div');
    messageElement.className = 'message';
    
    let avatarSrc = sender === 'user' 
        ? 'https://storage.googleapis.com/unionbuddy.app/user.png' 
        : 'https://storage.googleapis.com/unionbuddy.app/logo.png';
    
    messageElement.innerHTML = `
        <div class="avatar"><img src="${avatarSrc}" alt="${sender}"></div>
        <div class="text">${text}</div>
    `;
    messages.appendChild(messageElement);
    messages.scrollTop = messages.scrollHeight;
}
