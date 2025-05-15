document.addEventListener('DOMContentLoaded', () => {
  // DOM Elements
  const chat = document.getElementById('chat');
  const form = document.getElementById('chat-form');
  const input = document.getElementById('user-input');
  const sendButton = document.getElementById('send-button');
  const toggleSidebarButton = document.getElementById('toggle-sidebar');
  const sidebar = document.querySelector('.sidebar');
  const newChatButton = document.getElementById('new-chat');
  const conversations = document.querySelectorAll('.conversation');
  const attachmentButton = document.getElementById('attachment-button');
  const searchButton = document.getElementById('search-button');
  const searchOverlay = document.getElementById('search-overlay');
  const closeSearchButton = document.getElementById('close-search');
  const fileUploadModal = document.getElementById('file-upload-modal');
  const closeUploadModalButton = document.getElementById('close-upload-modal');
  const contractFileInput = document.getElementById('contract-file');
  const confirmUploadButton = document.getElementById('confirm-upload');
  const cancelUploadButton = document.getElementById('cancel-upload');
  const uploadPreview = document.getElementById('upload-preview');
  const feedbackModal = document.getElementById('feedback-modal');
  const closeFeedbackModalButton = document.getElementById('close-feedback-modal');
  const submitFeedbackButton = document.getElementById('submit-feedback');
  const ratingButtons = document.querySelectorAll('.rating-btn');
  const voiceButton = document.getElementById('voice-button');
  const onboardingOverlay = document.getElementById('onboarding-overlay');
  const skipTourButton = document.getElementById('skip-tour');
  const nextStepButton = document.getElementById('next-step');
  const plantSelect = document.getElementById('plant-select');
  const languageButtons = document.querySelectorAll('.language-btn');
  const resourceLinks = document.querySelectorAll('.resource-link');
  const sectionHeaders = document.querySelectorAll('.section-header');
  
  let sidebarOverlay;
  
  // State
  let isGenerating = false;
  let currentConversationId = 'default';
  let chatStarted = false;
  let currentOnboardingStep = 1;
  let isRecording = false;
  let selectedRating = null;
  let userPlant = '';
  let currentLanguage = 'en';
  let speechRecognition = null;

  // Feature detection
  const hasWebSpeechAPI = 'webkitSpeechRecognition' in window || 'SpeechRecognition' in window;

  // Initialize the app
  const initApp = () => {
    createWelcomeScreen();
    setupEventListeners();
    checkForFirstTimeUser();
    
    // Set up Web Speech API if available
    if (hasWebSpeechAPI) {
      setupSpeechRecognition();
    } else {
      voiceButton.style.display = 'none';
    }
    
    // Run on load and resize
    window.addEventListener('resize', adjustViewportHeight);
    window.addEventListener('orientationchange', adjustViewportHeight);
    adjustViewportHeight();
  };

  // Check for first-time user and show onboarding
  const checkForFirstTimeUser = () => {
    const hasVisitedBefore = localStorage.getItem('uawUnionBuddyHasVisited');
    
    if (!hasVisitedBefore) {
      // Show onboarding after a short delay
      setTimeout(() => {
        showOnboarding();
      }, 1000);
      
      // Set flag in localStorage
      localStorage.setItem('uawUnionBuddyHasVisited', 'true');
    }
  };

  // Set up Web Speech API
  const setupSpeechRecognition = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    speechRecognition = new SpeechRecognition();
    speechRecognition.continuous = false;
    speechRecognition.interimResults = true;
    speechRecognition.lang = 'en-US';
    
    speechRecognition.onstart = () => {
      isRecording = true;
      voiceButton.classList.add('recording');
      voiceButton.innerHTML = '<i class="fa-solid fa-microphone-lines"></i>';
    };
    
    speechRecognition.onend = () => {
      isRecording = false;
      voiceButton.classList.remove('recording');
      voiceButton.innerHTML = '<i class="fa-solid fa-microphone"></i>';
    };
    
    speechRecognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .map(result => result[0])
        .map(result => result.transcript)
        .join('');
      
      input.value = transcript;
      input.style.height = 'auto';
      input.style.height = Math.min(input.scrollHeight, 120) + 'px';
    };
    
    speechRecognition.onerror = (event) => {
      console.error('Speech recognition error', event.error);
      isRecording = false;
      voiceButton.classList.remove('recording');
      voiceButton.innerHTML = '<i class="fa-solid fa-microphone"></i>';
      
      // Show error toast
      showToast('Could not access microphone. Please check permissions.');
    };
  };

  // Toggle voice recording
  const toggleVoiceRecording = () => {
    if (isRecording) {
      speechRecognition.stop();
    } else {
      speechRecognition.start();
    }
  };

  // Show onboarding tutorial
  const showOnboarding = () => {
    currentOnboardingStep = 1;
    updateOnboardingStep();
    onboardingOverlay.classList.add('active');
  };

  // Update onboarding step content
  const updateOnboardingStep = () => {
    const onboardingStep = document.querySelector('.onboarding-step');
    const onboardingContent = onboardingStep.querySelector('.onboarding-content');
    
    // Clear previous content
    onboardingContent.innerHTML = '';
    
    let stepContent = '';
    
    switch(currentOnboardingStep) {
      case 1:
        stepContent = `
          <h2>Welcome to Union Buddy!</h2>
          <p>Your personal assistant for UAW contract information. Let me show you around.</p>
          <div class="onboarding-actions">
            <button id="skip-tour" class="secondary-btn">Skip</button>
            <button id="next-step" class="primary-btn">Next</button>
          </div>
        `;
        break;
      case 2:
        stepContent = `
          <h2>Ask About Your Contract</h2>
          <p>Simply type your question about benefits, time off, overtime, or any other contract-related topic, and I'll find the answer for you.</p>
          <div class="onboarding-actions">
            <button id="prev-step" class="secondary-btn">Back</button>
            <button id="next-step" class="primary-btn">Next</button>
          </div>
        `;
        break;
      case 3:
        stepContent = `
          <h2>Resource Library</h2>
          <p>Browse common topics in the sidebar to quickly find information about healthcare, retirement, time off, and more.</p>
          <div class="onboarding-actions">
            <button id="prev-step" class="secondary-btn">Back</button>
            <button id="next-step" class="primary-btn">Next</button>
          </div>
        `;
        break;
      case 4:
        stepContent = `
          <h2>Upload Contract Documents</h2>
          <p>Need help with a specific document? Upload it using the paperclip icon, and I'll analyze it for you.</p>
          <div class="onboarding-actions">
            <button id="prev-step" class="secondary-btn">Back</button>
            <button id="next-step" class="primary-btn">Next</button>
          </div>
        `;
        break;
      case 5:
        stepContent = `
          <h2>You're All Set!</h2>
          <p>Start asking questions now, or select from the suggested topics on the home screen.</p>
          <div class="onboarding-actions">
            <button id="prev-step" class="secondary-btn">Back</button>
            <button id="finish-tour" class="primary-btn">Get Started</button>
          </div>
        `;
        break;
    }
    
    onboardingContent.innerHTML = stepContent;
    
    // Add event listeners
    const skipButton = document.getElementById('skip-tour');
    const nextButton = document.getElementById('next-step');
    const prevButton = document.getElementById('prev-step');
    const finishButton = document.getElementById('finish-tour');
    
    if (skipButton) {
      skipButton.addEventListener('click', closeOnboarding);
    }
    
    if (nextButton) {
      nextButton.addEventListener('click', nextOnboardingStep);
    }
    
    if (prevButton) {
      prevButton.addEventListener('click', prevOnboardingStep);
    }
    
    if (finishButton) {
      finishButton.addEventListener('click', closeOnboarding);
    }
  };

  // Move to next onboarding step
  const nextOnboardingStep = () => {
    if (currentOnboardingStep < 5) {
      currentOnboardingStep++;
      updateOnboardingStep();
    }
  };

  // Move to previous onboarding step
  const prevOnboardingStep = () => {
    if (currentOnboardingStep > 1) {
      currentOnboardingStep--;
      updateOnboardingStep();
    }
  };

  // Close onboarding
  const closeOnboarding = () => {
    onboardingOverlay.classList.remove('active');
  };

  // Create the welcome screen
  const createWelcomeScreen = () => {
    // Clear chat
    while (chat.firstChild) {
      chat.removeChild(chat.firstChild);
    }
    
    // Create welcome screen
    const welcomeScreen = document.createElement('div');
    welcomeScreen.className = 'welcome-screen';
    
    // Add welcome title
    const welcomeTitle = document.createElement('h1');
    welcomeTitle.className = 'welcome-title';
    welcomeTitle.textContent = 'Welcome to Union Buddy';
    welcomeScreen.appendChild(welcomeTitle);
    
    // Create example prompts
    const promptsContainer = document.createElement('div');
    promptsContainer.className = 'example-prompts';
    
    // Add example prompts with icons
    const prompts = [
      { text: 'Vacation days', icon: 'fa-umbrella-beach', color: 'orange' },
      { text: 'Overtime policy', icon: 'fa-clock', color: 'blue' },
      { text: 'Sick leave', icon: 'fa-stethoscope', color: 'teal' },
      { text: 'Contract benefits', icon: 'fa-gift', color: 'yellow' },
      { text: 'Healthcare coverage', icon: 'fa-heart-pulse', color: 'red' },
      { text: 'Retirement plan', icon: 'fa-piggy-bank', color: 'purple' }
    ];
    
    prompts.forEach(prompt => {
      const button = document.createElement('button');
      button.className = `example ${prompt.color}`;
      button.setAttribute('aria-label', `Ask about ${prompt.text}`);
      
      // Create the icon span
      const iconSpan = document.createElement('span');
      iconSpan.className = 'icon';
      iconSpan.innerHTML = `<i class="fa-solid ${prompt.icon}"></i>`;
      
      const textSpan = document.createElement('span');
      textSpan.textContent = prompt.text;
      
      button.appendChild(iconSpan);
      button.appendChild(textSpan);
      
      button.addEventListener('click', () => {
        input.value = prompt.text;
        input.focus();
        // Auto-submit after small delay to simulate clicking
        setTimeout(() => {
          handleFormSubmit();
        }, 300);
      });
      
      promptsContainer.appendChild(button);
    });
    
    welcomeScreen.appendChild(promptsContainer);
    chat.appendChild(welcomeScreen);
  };
  
  // Toggle sidebar on mobile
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

  // Open search overlay
  const openSearch = () => {
    searchOverlay.classList.add('active');
    setTimeout(() => {
      document.getElementById('contract-search').focus();
    }, 100);
  };

  // Close search overlay
  const closeSearch = () => {
    searchOverlay.classList.remove('active');
  };

  // Open file upload modal
  const openFileUploadModal = () => {
    fileUploadModal.classList.add('active');
  };

  // Close file upload modal
  const closeFileUploadModal = () => {
    fileUploadModal.classList.remove('active');
    // Reset the file input
    contractFileInput.value = '';
    uploadPreview.innerHTML = '';
    uploadPreview.classList.remove('active');
  };

  // Handle file selection
  const handleFileSelection = (event) => {
    const file = event.target.files[0];
    if (file) {
      uploadPreview.innerHTML = '';
      uploadPreview.classList.add('active');
      
      const fileInfo = document.createElement('div');
      fileInfo.className = 'file-info';
      
      // Determine file icon based on extension
      let fileIcon = 'fa-file';
      const extension = file.name.split('.').pop().toLowerCase();
      if (['pdf'].includes(extension)) {
        fileIcon = 'fa-file-pdf';
      } else if (['doc', 'docx'].includes(extension)) {
        fileIcon = 'fa-file-word';
      } else if (['txt'].includes(extension)) {
        fileIcon = 'fa-file-lines';
      }
      
      fileInfo.innerHTML = `
        <div class="file-preview">
          <i class="fa-solid ${fileIcon}"></i>
        </div>
        <div class="file-details">
          <div class="file-name">${file.name}</div>
          <div class="file-size">${formatFileSize(file.size)}</div>
        </div>
      `;
      
      uploadPreview.appendChild(fileInfo);
    }
  };

  // Format file size for display
  const formatFileSize = (bytes) => {
    if (bytes < 1024) return bytes + ' bytes';
    else if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
    else return (bytes / 1048576).toFixed(1) + ' MB';
  };

  // Handle file upload
  const handleFileUpload = () => {
    const file = contractFileInput.files[0];
    if (file) {
      // In a real implementation, this would upload the file to a server
      // For demo purposes, we'll simulate the process
      closeFileUploadModal();
      
      // Show loading indicator
      showLoading();
      
      // Simulate file processing
      setTimeout(() => {
        const fileType = file.name.split('.').pop().toLowerCase();
        let response;
        
        // Simulate different responses based on file type
        if (fileType === 'pdf') {
          response = "I've analyzed your PDF document. This appears to be section 14.3 of your contract regarding healthcare benefits. Based on this document, you have comprehensive coverage including dental and vision with a $20 co-pay for regular office visits. Would you like me to explain any specific part in more detail?";
        } else if (['doc', 'docx'].includes(fileType)) {
          response = "I've processed your Word document which contains information about retirement benefits. According to this document, after 25 years of service, you're eligible for full pension benefits regardless of age. Would you like me to explain the early retirement options as well?";
        } else {
          response = "I've reviewed your document about paid time off policies. According to this document, you accrue 10 hours of PTO per month, and you can carry over up to 80 hours to the next calendar year. Is there anything specific about your PTO that you'd like to know?";
        }
        
        simulateStreamingResponse(response);
      }, 2000);
    }
  };

  // Open feedback modal
  const openFeedbackModal = (messageId) => {
    // Reset previous selections
    selectedRating = null;
    document.querySelectorAll('.rating-btn').forEach(btn => {
      btn.classList.remove('selected');
    });
    document.getElementById('feedback-text').value = '';
    
    // Store message ID for reference
    feedbackModal.dataset.messageId = messageId;
    
    feedbackModal.classList.add('active');
  };

  // Close feedback modal
  const closeFeedbackModal = () => {
    feedbackModal.classList.remove('active');
  };

  // Handle rating selection
  const handleRatingSelection = (rating) => {
    selectedRating = rating;
    
    // Update UI to highlight selected rating
    document.querySelectorAll('.rating-btn').forEach(btn => {
      btn.classList.remove('selected');
    });
    
    document.querySelector(`.rating-btn[data-rating="${rating}"]`).classList.add('selected');
  };

  // Submit feedback
  const submitFeedback = () => {
    const messageId = feedbackModal.dataset.messageId;
    const feedbackText = document.getElementById('feedback-text').value;
    
    if (selectedRating) {
      // In a real implementation, this would send the feedback to a server
      console.log('Feedback submitted:', {
        messageId,
        rating: selectedRating,
        feedback: feedbackText
      });
      
      // Show success toast
      showToast('Thank you for your feedback!');
      
      // Close modal
      closeFeedbackModal();
    } else {
      // Show error if no rating selected
      showToast('Please select a rating before submitting.');
    }
  };

  // Show toast message
  const showToast = (message) => {
    // Remove any existing toasts
    const existingToast = document.querySelector('.toast');
    if (existingToast) {
      existingToast.remove();
    }
    
    // Create toast element
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = message;
    
    // Add to body
    document.body.appendChild(toast);
    
    // Trigger animation
    setTimeout(() => {
      toast.classList.add('show');
    }, 10);
    
    // Auto remove after 3 seconds
    setTimeout(() => {
      toast.classList.remove('show');
      setTimeout(() => {
        toast.remove();
      }, 300);
    }, 3000);
  };

  // Toggle section collapse
  const toggleSection = (header) => {
    const content = header.nextElementSibling;
    header.classList.toggle('collapsed');
    content.classList.toggle('collapsed');
  };

  // Handle plant selection
  const handlePlantSelection = (event) => {
    userPlant = event.target.value;
    
    // In a real implementation, this would fetch plant-specific information
    if (userPlant) {
      showToast(`Location set to: ${event.target.options[event.target.selectedIndex].text}`);
    }
  };

  // Handle language selection
  const switchLanguage = (lang) => {
    currentLanguage = lang;
    
    // Update UI to highlight selected language
    document.querySelectorAll('.language-btn').forEach(btn => {
      btn.classList.remove('active');
    });
    
    document.querySelector(`.language-btn[data-lang="${lang}"]`).classList.add('active');
    
    // In a real implementation, this would change the interface language
    // For demo, just show a toast
    if (lang === 'es') {
      showToast('¡Idioma cambiado a Español!');
    } else {
      showToast('Language changed to English!');
    }
  };

  // Handle resource topic selection
  const handleResourceSelection = (topic) => {
    // Clear chat
    while (chat.firstChild) {
      chat.removeChild(chat.firstChild);
    }
    
    // Remove welcome screen if present
    const welcomeScreen = document.querySelector('.welcome-screen');
    if (welcomeScreen) {
      chat.removeChild(welcomeScreen);
      chatStarted = true;
    }
    
    // Show loading indicator
    showLoading();
    
    // Simulate response based on topic
    let response;
    switch(topic) {
      case 'healthcare':
        response = "# UAW Healthcare Benefits\n\nYour contract provides comprehensive healthcare coverage through Blue Cross Blue Shield. Here are the key points:\n\n- **Medical Coverage**: $20 co-pay for primary care visits, $35 for specialists\n- **Prescription Plan**: Tiered system with $10/$25/$45 co-pays\n- **Dental Coverage**: 100% preventative, 80% basic, 50% major\n- **Vision Plan**: Annual eye exam covered, $150 allowance for frames/lenses\n\nFor dependents, coverage extends to spouse and children under 26. There's a health savings account option with employer contributions of $500 annually.\n\nWould you like details on any specific aspect of your healthcare benefits?";
        break;
      case 'retirement':
        response = "# UAW Retirement Benefits\n\nYour pension plan provides retirement security based on years of service:\n\n- **Pension Formula**: 1.5% of final average earnings × years of service\n- **Eligibility**: Full benefits at age 62 or 30 years of service\n- **Early Retirement**: Available from age 55 with reduced benefits\n- **401(k) Plan**: Company matches 50% of contributions up to 6% of pay\n\nThere's also a retiree healthcare benefit that bridges coverage until Medicare eligibility.\n\nDo you have questions about planning for retirement or calculating your benefits?";
        break;
      case 'timeoff':
        response = "# UAW Time Off Policies\n\nYour contract provides several types of paid time off:\n\n- **Vacation**: 2 weeks (1-5 years), 3 weeks (5-15 years), 4 weeks (15+ years)\n- **Sick Leave**: 10 days annually, accumulating up to 30 days\n- **Personal Days**: 3 days per year, must be scheduled in advance\n- **Bereavement**: 3 days for immediate family, 1 day for extended family\n- **Holidays**: 11 paid holidays including floating holiday\n\nTime off requests should be submitted at least two weeks in advance for approval.\n\nWould you like information about a specific type of leave?";
        break;
      case 'grievances':
        response = "# Grievance Procedure\n\nYour contract outlines a multi-step grievance process:\n\n1. **Step 1**: Verbal discussion with immediate supervisor (3 working days to file)\n2. **Step 2**: Written grievance to department manager (7 days to respond)\n3. **Step 3**: Appeal to plant manager/HR director (10 days to respond)\n4. **Step 4**: Arbitration if not resolved\n\nYou have the right to union representation throughout the process. Documentation is critical - record all conversations and keep copies of all paperwork.\n\nDo you need help with a specific workplace issue?";
        break;
      case 'safety':
        response = "# Workplace Safety Rights\n\nYour contract guarantees important safety protections:\n\n- **Right to Refuse**: You can refuse unsafe work without retaliation\n- **Safety Committee**: Joint union-management committee meets monthly\n- **Training**: Annual safety training required for all employees\n- **Equipment**: Company must provide all necessary safety equipment\n- **Reporting**: Incidents must be reported within 24 hours\n\nThe contract also specifies ergonomic evaluations every 3 years and hazardous material protocols.\n\nDo you have concerns about a specific safety issue?";
        break;
      default:
        response = "I can help you understand your contract rights and benefits. Please select a specific topic or ask me a question.";
    }
    
    // Simulate streaming response
    setTimeout(() => {
      simulateStreamingResponse(response);
    }, 1000);
    
    // Close sidebar on mobile
    if (window.innerWidth <= 768) {
      closeSidebar();
    }
  };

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

  // Append a message to the chat
  const appendMessage = (sender, text, isStreaming = false) => {
    // Remove welcome screen if present
    const welcomeScreen = document.querySelector('.welcome-screen');
    if (welcomeScreen) {
      chat.removeChild(welcomeScreen);
      chatStarted = true;
    }
    
    // Check if we already have a loading message and remove it
    const loadingEl = document.querySelector('.loading');
    if (loadingEl) {
      chat.removeChild(loadingEl);
    }
    
    // Generate a unique ID for the message
    const messageId = `msg-${Date.now()}-${Math.floor(Math.random() * 1000)}`;
    
    // Create new message or use existing one if streaming
    let msg;
    if (isStreaming && sender === 'assistant') {
      msg = document.querySelector('.message.assistant:last-child');
      if (!msg) {
        msg = document.createElement('div');
        msg.className = `message ${sender}`;
        msg.dataset.id = messageId;
        msg.innerHTML = `
          <div class="message-content">
            <div class="message-text"></div>
          </div>
          <div class="message-actions">
            <button class="message-action-btn copy-btn" title="Copy to clipboard" aria-label="Copy message">
              <i class="fa-regular fa-clipboard"></i>
            </button>
            <button class="message-action-btn feedback-btn" title="Give feedback" aria-label="Rate this response">
              <i class="fa-regular fa-thumbs-up"></i>
            </button>
          </div>
          <div class="message-timestamp">
            ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </div>
        `;
        chat.appendChild(msg);
      }
      
      const content = msg.querySelector('.message-text');
      content.innerHTML = marked.parse(text);
    } else {
      msg = document.createElement('div');
      msg.className = `message ${sender}`;
      msg.dataset.id = messageId;
      
      if (sender === 'user') {
        msg.innerHTML = `
          <div class="message-content">
            <div class="message-text">${text}</div>
          </div>
          <div class="message-timestamp">
            ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </div>
        `;
      } else {
        msg.innerHTML = `
          <div class="message-content">
            <div class="message-text">${marked.parse(text)}</div>
          </div>
          <div class="message-actions">
            <button class="message-action-btn copy-btn" title="Copy to clipboard" aria-label="Copy message">
              <i class="fa-regular fa-clipboard"></i>
            </button>
            <button class="message-action-btn feedback-btn" title="Give feedback" aria-label="Rate this response">
              <i class="fa-regular fa-thumbs-up"></i>
            </button>
          </div>
          <div class="message-timestamp">
            ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </div>
        `;
      }
      chat.appendChild(msg);
    }
    
    // Scroll to bottom
    chat.scrollTop = chat.scrollHeight;
    
    // Add event listeners for buttons
    const copyButtons = msg.querySelectorAll('.copy-btn');
    copyButtons.forEach(btn => {
      btn.addEventListener('click', () => {
        const messageText = btn.closest('.message').querySelector('.message-text').textContent.trim();
        navigator.clipboard.writeText(messageText)
          .then(() => {
            // Show copied feedback
            const originalIcon = btn.innerHTML;
            btn.innerHTML = '<i class="fa-solid fa-check"></i>';
            setTimeout(() => {
              btn.innerHTML = originalIcon;
            }, 2000);
            
            showToast('Message copied to clipboard');
          })
          .catch(err => {
            console.error('Could not copy text: ', err);
            showToast('Failed to copy message');
          });
      });
    });
    
    const feedbackButtons = msg.querySelectorAll('.feedback-btn');
    feedbackButtons.forEach(btn => {
      btn.addEventListener('click', () => {
        const messageId = btn.closest('.message').dataset.id;
        openFeedbackModal(messageId);
      });
    });
  };
  
  // Add loading indicator
  const showLoading = () => {
    // Remove any existing loading indicators
    const existingLoading = document.querySelector('.loading');
    if (existingLoading) {
      existingLoading.remove();
    }
    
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
      sendButton.setAttribute('aria-label', 'Stop generating');
    } else {
      sendButton.innerHTML = '<i class="fa-solid fa-paper-plane"></i>';
      sendButton.title = 'Send message';
      sendButton.setAttribute('aria-label', 'Send message');
    }
  };
  
  // Simulate streaming text (in a real app, you'd use a proper streaming API)
  const simulateStreamingResponse = async (response) => {
    isGenerating = true;
    toggleSendButton(isGenerating);
    
    // Start with empty message
    appendMessage('assistant', '', true);
    
    // Limit streaming by paragraphs for better performance and user experience
    const paragraphs = response.split('\n\n');
    
    // Stream paragraphs
    for (let i = 0; i < paragraphs.length; i++) {
      if (!isGenerating) break; // Allow stopping generation
      
      const paragraph = paragraphs.slice(0, i + 1).join('\n\n');
      appendMessage('assistant', paragraph, true);
      
      // Random delay between paragraphs
      await new Promise(resolve => setTimeout(resolve, 300 + Math.random() * 500));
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
          conversationId: currentConversationId,
          plantLocation: userPlant,
          language: currentLanguage
        })
      });
      
      const data = await res.json();
      
      // For demo purposes, simulate a response if the real one fails
      if (data && data.answer) {
        simulateStreamingResponse(data.answer);
      } else {
        // Mock responses for demo purposes
        const mockResponses = [
          "## Vacation Days Policy\n\nBased on your UAW contract, you're entitled to the following vacation days:\n\n- **1-5 years of service**: 10 days (80 hours) per year\n- **5-15 years of service**: 15 days (120 hours) per year\n- **15+ years of service**: 20 days (160 hours) per year\n\nVacation time accrues at a rate proportional to your annual allocation and can be used after 90 days of employment. Unused vacation days can be carried over up to a maximum of 5 days, which must be used within the first quarter of the following year.\n\nVacation requests must be submitted at least two weeks in advance through the employee portal or to your supervisor, and are approved based on seniority and operational needs.",
          
          "## Birthday Time Off\n\nAccording to your contract, you're eligible for a paid day off on your birthday. Section 12.3 states that employees can take their birthday as a paid personal day, provided they give at least 7 days notice to their supervisor.\n\nIf your birthday falls on a weekend or holiday, you can schedule this day off within the same pay period. This birthday benefit is separate from your regular personal days and vacation time allocations.\n\nWould you like me to explain how to properly submit your birthday time off request?",
          
          "## Overtime Policy\n\nYour UAW contract specifies the following overtime compensation:\n\n- **Hours beyond 8 in a day**: Paid at 1.5× your regular hourly rate\n- **Hours beyond 40 in a week**: Paid at 1.5× your regular rate\n- **Work on Saturdays**: Paid at 1.5× your regular rate\n- **Work on Sundays or holidays**: Paid at 2× your regular rate\n\nAll overtime must be approved by a supervisor before being worked. Overtime assignments are distributed based on a rotation system within each department to ensure fairness.\n\nThe contract also specifies that you cannot be required to work more than 12 hours in a single day or more than 60 hours in a week except in emergency situations.",
          
          "## Healthcare Benefits Summary\n\nYour UAW contract provides comprehensive healthcare coverage that includes:\n\n- **Medical Insurance**: PPO plan with $500 individual/$1,000 family deductible\n- **Prescription Coverage**: $10 generic/$25 brand name/$45 specialty medications\n- **Dental Coverage**: 100% preventative, 80% basic, 50% major procedures, $1,500 annual maximum\n- **Vision Coverage**: Annual eye exam, $150 allowance for frames/lenses every 24 months\n- **Mental Health Services**: 20 visits per year with $25 copay\n\nCoverage extends to spouse and dependents under 26 years of age. There is also a Health Savings Account option with employer contributions of $500 for individual and $1,000 for family coverage annually.\n\nDo you need information about a specific aspect of your health benefits?"
        ];
        
        const randomResponse = mockResponses[Math.floor(Math.random() * mockResponses.length)];
        simulateStreamingResponse(randomResponse);
      }
      
      // Update conversation list in sidebar
      updateConversationsList(text);
      
    } catch (err) {
      console.error('Error:', err);
      appendMessage('assistant', 'I apologize, but I encountered an error while processing your request. Please try again later.');
    }
  };
  
  // Update the conversations list in sidebar
  const updateConversationsList = (text) => {
    // Only update if this is a new conversation
    if (!chatStarted || document.querySelector('.conversations-empty-state')) {
      // Remove empty state if present
      const emptyState = document.querySelector('.conversations-empty-state');
      if (emptyState) {
        emptyState.remove();
      }
      
      // Create a new conversation item
      const conversationsContainer = document.querySelector('.conversations');
      const newConversation = document.createElement('div');
      newConversation.className = 'conversation active';
      newConversation.innerHTML = `
        <i class="fa-regular fa-comment-dots"></i>
        <span>${text.substring(0, 20)}${text.length > 20 ? '...' : ''}</span>
      `;
      
      // Make all conversations inactive
      document.querySelectorAll('.conversation').forEach(conv => {
        conv.classList.remove('active');
      });
      
      // Add to top of list
      if (conversationsContainer.firstChild) {
        conversationsContainer.insertBefore(newConversation, conversationsContainer.firstChild);
      } else {
        conversationsContainer.appendChild(newConversation);
      }
      
      // Add click event listener
      newConversation.addEventListener('click', () => {
        // In a real app, this would load the conversation
        document.querySelectorAll('.conversation').forEach(conv => {
          conv.classList.remove('active');
        });
        newConversation.classList.add('active');
        
        if (window.innerWidth <= 768) {
          closeSidebar();
        }
      });
    }
  };

  // Check viewport height and adjust if needed
  const adjustViewportHeight = () => {
    // Set viewport height
    document.documentElement.style.setProperty(
      '--vh', 
      `${window.innerHeight * 0.01}px`
    );
  };
  
  // Event listeners setup
  const setupEventListeners = () => {
    // Form submission handler
    form.addEventListener('submit', handleFormSubmit);
    
    // Send button click
    sendButton.addEventListener('click', handleFormSubmit);
    
    // Input auto-resize
    input.addEventListener('input', () => {
      input.style.height = 'auto';
      const newHeight = Math.min(input.scrollHeight, 120); // Limit max height
      input.style.height = newHeight + 'px';
    });
    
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
        // Generate new conversation ID
        currentConversationId = Date.now().toString();
        
        // Create welcome screen
        createWelcomeScreen();
        chatStarted = false;
      });
    }
    
    // Attachment button - open file upload modal
    if (attachmentButton) {
      attachmentButton.addEventListener('click', openFileUploadModal);
    }
    
    // Search button
    if (searchButton) {
      searchButton.addEventListener('click', openSearch);
    }
    
    // Close search button
    if (closeSearchButton) {
      closeSearchButton.addEventListener('click', closeSearch);
    }
    
    // File upload modal close button
    if (closeUploadModalButton) {
      closeUploadModalButton.addEventListener('click', closeFileUploadModal);
    }
    
    // Cancel upload button
    if (cancelUploadButton) {
      cancelUploadButton.addEventListener('click', closeFileUploadModal);
    }
    
    // Contract file input change
    if (contractFileInput) {
      contractFileInput.addEventListener('change', handleFileSelection);
    }
    
    // Confirm upload button
    if (confirmUploadButton) {
      confirmUploadButton.addEventListener('click', handleFileUpload);
    }
    
    // Feedback modal close button
    if (closeFeedbackModalButton) {
      closeFeedbackModalButton.addEventListener('click', closeFeedbackModal);
    }
    
    // Rating buttons
    ratingButtons.forEach(button => {
      button.addEventListener('click', () => {
        handleRatingSelection(button.dataset.rating);
      });
    });
    
    // Submit feedback button
    if (submitFeedbackButton) {
      submitFeedbackButton.addEventListener('click', submitFeedback);
    }
    
    // Voice input button
    if (voiceButton && hasWebSpeechAPI) {
      voiceButton.addEventListener('click', toggleVoiceRecording);
    }
    
    // Section headers toggle
    sectionHeaders.forEach(header => {
      header.addEventListener('click', () => {
        toggleSection(header);
      });
    });
    
    // Plant selection
    if (plantSelect) {
      plantSelect.addEventListener('change', handlePlantSelection);
    }
    
    // Language buttons
    languageButtons.forEach(button => {
      button.addEventListener('click', () => {
        switchLanguage(button.dataset.lang);
      });
    });
    
    // Resource links
    resourceLinks.forEach(link => {
      link.addEventListener('click', (e) => {
        e.preventDefault();
        handleResourceSelection(link.dataset.topic);
      });
    });
    
    // Add keyboard shortcuts
    document.addEventListener('keydown', (e) => {
      // Enter to submit (without shift)
      if (e.key === 'Enter' && !e.shiftKey && document.activeElement === input) {
        e.preventDefault();
        handleFormSubmit();
      }
      
      // Escape to close modals
      if (e.key === 'Escape') {
        if (searchOverlay.classList.contains('active')) {
          closeSearch();
        } else if (fileUploadModal.classList.contains('active')) {
          closeFileUploadModal();
        } else if (feedbackModal.classList.contains('active')) {
          closeFeedbackModal();
        } else if (onboardingOverlay.classList.contains('active')) {
          closeOnboarding();
        } else if (sidebar.classList.contains('open') && window.innerWidth <= 768) {
          closeSidebar();
        }
      }
      
      // Ctrl+/ to focus search
      if (e.key === '/' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        openSearch();
      }
      
      // Ctrl+N for new chat
      if (e.key === 'n' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        newChatButton.click();
      }
    });
    
    // File drop handling
    const dropArea = document.querySelector('.file-upload-container');
    if (dropArea) {
      ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropArea.addEventListener(eventName, preventDefaults, false);
      });
      
      function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
      }
      
      ['dragenter', 'dragover'].forEach(eventName => {
        dropArea.addEventListener(eventName, highlight, false);
      });
      
      ['dragleave', 'drop'].forEach(eventName => {
        dropArea.addEventListener(eventName, unhighlight, false);
      });
      
      function highlight() {
        dropArea.classList.add('highlight');
      }
      
      function unhighlight() {
        dropArea.classList.remove('highlight');
      }
      
      dropArea.addEventListener('drop', handleDrop, false);
      
      function handleDrop(e) {
        const dt = e.dataTransfer;
        const files = dt.files;
        
        if (files.length) {
          contractFileInput.files = files;
          handleFileSelection({ target: { files: files } });
        }
      }
    }
  };
  
  // Start the app
  initApp();
  
  // Add CSS for toast
  const style = document.createElement('style');
  style.textContent = `
    .toast {
      position: fixed;
      bottom: 30px;
      left: 50%;
      transform: translateX(-50%) translateY(100px);
      background: rgba(0, 0, 0, 0.8);
      color: white;
      padding: 12px 24px;
      border-radius: 8px;
      font-size: 14px;
      z-index: 1100;
      opacity: 0;
      transition: transform 0.3s ease, opacity 0.3s ease;
      max-width: 80%;
      text-align: center;
    }
    
    .toast.show {
      transform: translateX(-50%) translateY(0);
      opacity: 1;
    }
    
    .file-upload-container.highlight {
      border-color: var(--primary);
      background: rgba(255, 215, 0, 0.1);
    }
    
    .file-preview {
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 2rem;
      color: var(--primary);
      margin-bottom: 10px;
    }
    
    .file-details {
      text-align: center;
    }
    
    .file-name {
      font-weight: 500;
      margin-bottom: 5px;
      word-break: break-word;
    }
    
    .file-size {
      color: var(--fg-muted);
      font-size: 0.9rem;
    }
    
    /* Search result styling */
    .search-result {
      background: var(--input-bg);
      border-radius: var(--radius);
      padding: 16px;
      border-left: 3px solid var(--primary);
    }
    
    .search-result-title {
      font-weight: 600;
      margin-bottom: 8px;
      color: var(--primary);
    }
    
    .search-result-excerpt {
      color: var(--fg-muted);
      font-size: 0.9rem;
      margin-bottom: 8px;
    }
    
    .search-result-section {
      display: inline-block;
      background: rgba(255, 215, 0, 0.1);
      color: var(--primary);
      font-size: 0.8rem;
      padding: 2px 8px;
      border-radius: 12px;
    }
  `;
  document.head.appendChild(style);
});
