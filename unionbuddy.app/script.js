document.addEventListener('DOMContentLoaded', () => {
  // DOM Elements
  const chat = document.getElementById('chat');
  const form = document.getElementById('chat-form');
  const input = document.getElementById('user-input');
  const exampleButtons = document.querySelectorAll('.example');
  const sendButton = document.getElementById('send-button');
  const toggleSidebarButton = document.getElementById('toggle-sidebar');
  const sidebar = document.querySelector('.sidebar');
  const newChatButton = document.getElementById('new-chat');
  const conversations = document.querySelectorAll('.conversation');
  let sidebarOverlay;

  // Create overlay for sidebar
  const createOverlay = () => {
    if (!document.querySelector('.sidebar-overlay')) {
      sidebarOverlay = document.createElement('div');
      sidebarOverlay.className = 'sidebar-overlay';
      document.body.appendChild(sidebarOverlay);
      
      // Close sidebar when clicking overlay
      sidebarOverlay.addEventListener('click', () => {
        closeSidebar();
      });
    } else {
      sidebarOverlay = document.querySelector('.sidebar-overlay');
    }
  };
  
  // Create close button for sidebar
  const createCloseButton = () => {
    if (!sidebar.querySelector('.close-sidebar')) {
      const closeBtn = document.createElement('button');
      closeBtn.className = 'close-sidebar';
      closeBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';
      closeBtn.setAttribute('aria-label', 'Close sidebar');
      sidebar.appendChild(closeBtn);
      
      closeBtn.addEventListener('click', () => {
        closeSidebar();
      });
    }
  };
  
  // Open sidebar function
  const openSidebar = () => {
    createOverlay();
    createCloseButton();
    sidebar.classList.add('open');
    sidebarOverlay.classList.add('active');
    document.body.classList.add('sidebar-open');
  };
  
  // Close sidebar function
  const closeSidebar = () => {
    sidebar.classList.remove('open');
    if (sidebarOverlay) {
      sidebarOverlay.classList.remove('active');
    }
    document.body.classList.remove('sidebar-open');
  };

  // State
  let isGenerating = false;
  let currentConversationId = 'default';
  
  // Toggle sidebar on mobile
  if (toggleSidebarButton) {
    toggleSidebarButton.addEventListener('click', () => {
      if (sidebar.classList.contains('open')) {
        closeSidebar();
      } else {
        openSidebar();
      }
    });
  }
  
  // Close sidebar when clicking on conversation items (mobile only)
  conversations.forEach(conversation => {
    conversation.addEventListener('click', () => {
      if (window.innerWidth <= 768) {
        closeSidebar();
      }
    });
  });
  
  // New chat functionality
  if (newChatButton) {
    newChatButton.addEventListener('click', () => {
      // Clear chat
      while (chat.firstChild) {
        chat.removeChild(chat.firstChild);
      }
      
      // Add welcome message
      appendMessage('assistant', 'Hello! I\'m Union Buddy, your assistant for questions about your contract. How can I help you today?');
      
      // Generate new conversation ID
      currentConversationId = Date.now().toString();
      
      // Update sidebar (in a real app, this would add a new conversation to the list)
      const conversations = document.querySelector('.conversations');
      const newConversation = document.createElement('div');
      newConversation.className = 'conversation active';
      newConversation.innerHTML = `
        <i class="fa-regular fa-comment-dots"></i>
        <span>New conversation</span>
      `;
      
      // Make all conversations inactive
      document.querySelectorAll('.conversation').forEach(conv => {
        conv.classList.remove('active');
      });
      
      conversations.prepend(newConversation);
      
      // Close sidebar on mobile
      if (window.innerWidth <= 768) {
        closeSidebar();
      }
      
      // Add click event to the new conversation
      newConversation.addEventListener('click', () => {
        if (window.innerWidth <= 768) {
          closeSidebar();
        }
      });
    });
  }

  // Append a message to the chat
  const appendMessage = (sender, text, isStreaming = false) => {
    // Check if we already have a loading message and remove it
    const loadingEl = document.querySelector('.loading');
    if (loadingEl) {
      chat.removeChild(loadingEl);
    }
    
    // Create new message or use existing one if streaming
    let msg;
    if (isStreaming && sender === 'assistant') {
      msg = document.querySelector('.message.assistant:last-child');
      if (!msg) {
        msg = document.createElement('div');
        msg.className = `message ${sender}`;
        msg.innerHTML = `
          <div class="message-content">
            <p>${text}</p>
          </div>
          <div class="message-actions">
            <button class="message-action-btn copy-btn" title="Copy to clipboard">
              <i class="fa-regular fa-clipboard"></i>
            </button>
          </div>
        `;
        chat.appendChild(msg);
      } else {
        const content = msg.querySelector('.message-content p');
        content.textContent += text;
      }
    } else {
      msg = document.createElement('div');
      msg.className = `message ${sender}`;
      
      if (sender === 'user') {
        msg.innerHTML = `
          <div class="message-content">
            <p>${text}</p>
          </div>
        `;
      } else {
        msg.innerHTML = `
          <div class="message-content">
            <p>${marked.parse(text)}</p>
          </div>
          <div class="message-actions">
            <button class="message-action-btn copy-btn" title="Copy to clipboard">
              <i class="fa-regular fa-clipboard"></i>
            </button>
          </div>
        `;
      }
      chat.appendChild(msg);
    }
    
    // Scroll to bottom
    chat.scrollTop = chat.scrollHeight;
    
    // Add event listeners for copy buttons
    const copyButtons = document.querySelectorAll('.copy-btn');
    copyButtons.forEach(btn => {
      btn.addEventListener('click', () => {
        const messageText = btn.closest('.message').querySelector('.message-content').textContent.trim();
        navigator.clipboard.writeText(messageText)
          .then(() => {
            // Show copied feedback
            const originalIcon = btn.innerHTML;
            btn.innerHTML = '<i class="fa-solid fa-check"></i>';
            setTimeout(() => {
              btn.innerHTML = originalIcon;
            }, 2000);
          })
          .catch(err => console.error('Could not copy text: ', err));
      });
    });
  };
  
  // Add loading indicator
  const showLoading = () => {
    const loadingEl = document.createElement('div');
    loadingEl.className = 'loading';
    loadingEl.innerHTML = `
      <div class="dot"></div>
      <div class="dot"></div>
      <div class="dot"></div>
    `;
    chat.appendChild(loadingEl);
    chat.scrollTop = chat.scrollHeight;
  };
  
  // Toggle send button state
  const toggleSendButton = (isGenerating) => {
    if (isGenerating) {
      sendButton.innerHTML = '<i class="fa-solid fa-stop"></i>';
      sendButton.title = 'Stop generating';
    } else {
      sendButton.innerHTML = '<i class="fa-solid fa-paper-plane"></i>';
      sendButton.title = 'Send message';
    }
  };
  
  // Simulate streaming text (in a real app, you'd use a proper streaming API)
  const simulateStreamingResponse = async (response) => {
    isGenerating = true;
    toggleSendButton(isGenerating);
    
    // Start with empty message
    appendMessage('assistant', '', true);
    
    // Split response into words
    const words = response.split(' ');
    
    // Stream words with random delays
    for (let i = 0; i < words.length; i++) {
      if (!isGenerating) break; // Allow stopping generation
      
      const word = words[i] + (i < words.length - 1 ? ' ' : '');
      appendMessage('assistant', word, true);
      
      // Random delay between 10-50ms
      await new Promise(resolve => setTimeout(resolve, Math.random() * 40 + 10));
    }
    
    isGenerating = false;
    toggleSendButton(isGenerating);
  };
  
  // Form submission handler
  const handleFormSubmit = async (e) => {
    if (e) e.preventDefault();
    
    // If currently generating, stop generation
    if (isGenerating) {
      isGenerating = false;
      toggleSendButton(isGenerating);
      return;
    }
    
    const text = input.value.trim();
    if (!text) return;
    
    appendMessage('user', text);
    input.value = '';
    
    // Reset input height
    input.style.height = 'auto';
    
    // Show loading indicator
    showLoading();
    
    try {
      // In a real implementation, this would connect to your backend
      const res = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
          query: text,
          conversationId: currentConversationId
        })
      });
      
      const data = await res.json();
      
      // For demo purposes, simulate a response if the real one fails
      if (data.answer) {
        simulateStreamingResponse(data.answer);
      } else {
        // Mock response for demo purposes
        const mockResponses = [
          "Based on your union contract, you're entitled to 15 vacation days per year, which accrue at a rate of 1.25 days per month. After 5 years of service, this increases to 20 days per year.",
          "According to your contract, you're not required to work on your birthday. Section 12.3 states that employees can take their birthday as a paid personal day, provided they give at least 7 days notice to their supervisor.",
          "Regarding overtime, your contract specifies that hours worked beyond 8 hours in a day or 40 hours in a week are paid at 1.5x your regular rate. Work on Sundays or holidays is paid at 2x your regular rate. All overtime must be approved by a supervisor.",
          "I've looked into that question, but I don't have specific information about it in your contract. I recommend checking with your union representative for clarification on this matter."
        ];
        
        const randomResponse = mockResponses[Math.floor(Math.random() * mockResponses.length)];
        simulateStreamingResponse(randomResponse);
      }
    } catch (err) {
      console.error('Error:', err);
      appendMessage('assistant', 'I apologize, but I encountered an error while processing your request. Please try again later.');
    }
  };
  
  // Form submission handler
  if (form instanceof HTMLElement) {
    form.addEventListener('click', (e) => {
      if (e.target === sendButton || e.target.closest('#send-button')) {
        handleFormSubmit();
      }
    });
  }
  
  // Also handle Enter key for submission
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleFormSubmit();
    }
  });
  
  // Example button handlers
  exampleButtons.forEach(button =>
    button.addEventListener('click', () => {
      input.value = button.textContent;
      input.focus();
    })
  );
  
  // Auto-resize input field as user types
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    const newHeight = Math.min(input.scrollHeight, 80); // Limit max height
    input.style.height = newHeight + 'px';
  });
  
  // Check viewport height and adjust if needed
  const adjustViewportHeight = () => {
    // Set viewport height
    document.documentElement.style.setProperty(
      '--vh', 
      `${window.innerHeight * 0.01}px`
    );
  };
  
  // Run on load and resize
  window.addEventListener('resize', adjustViewportHeight);
  window.addEventListener('orientationchange', adjustViewportHeight);
  adjustViewportHeight();
});
