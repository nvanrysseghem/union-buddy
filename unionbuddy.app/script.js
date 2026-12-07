document.addEventListener('DOMContentLoaded', () => {
  // DOM Elements
  const chat = document.getElementById('chat');
  const form = document.getElementById('chat-form');
  const input = document.getElementById('user-input');
  const sendButton = document.getElementById('send-button');
  const mobileMenuBtn = document.getElementById('mobile-menu-btn');
  const sidebar = document.getElementById('sidebar');
  const sidebarOverlay = document.getElementById('sidebar-overlay');
  const newChatButton = document.getElementById('new-chat');
  const attachmentButton = document.getElementById('attachment-button');
  const mobileSearchBtn = document.getElementById('mobile-search-btn');
  const mobileSettingsBtn = document.getElementById('mobile-settings-btn');
  const voiceButton = document.getElementById('voice-button');
  const plantSelector = document.getElementById('plant-selector');
  const languageButtons = document.querySelectorAll('.language-btn');
  const resourceLinks = document.querySelectorAll('.resource-link');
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
  const onboardingOverlay = document.getElementById('onboarding-overlay');
  
  // State
  let isGenerating = false;
  let currentConversationId = Date.now().toString();

  // ---------------------------------------------------------------------
  // Local union channels shown in the sidebar.
  // Add your own locals here: name is what members call it, url is the
  // channel page. Nothing else needs changing.
  // ---------------------------------------------------------------------
  // Channels are per plant: a member at Warren Truck has no use for
  // Local 1700's feed. Only add a link you have actually opened — a dead
  // or wrong link in a union app costs more trust than an empty rail.
  // To add one: find the plant's key in the plant-selector options in
  // index.html, then add an entry here under that key.
  const PLANT_CHANNELS = {
    'sterling-heights': [
      { name: 'Local 1700 podcast', url: 'https://youtube.com/@uawlocal-1700', kind: 'youtube' },
      { name: 'Local 1700 website', url: 'https://www.uaw1700.com/', kind: 'link',
        label: 'uaw1700.com' }
    ]
  };

  // Shown to every member whatever their plant.
  const UNION_LINKS = [
    { name: 'UAW Stellantis Dept', url: 'https://uaw.org/stellantis/', kind: 'link',
      label: 'uaw.org' },
    { name: 'The Hub', url: 'http://thehub.fcagroup.com/', kind: 'link',
      label: 'fcagroup.com' }
  ];

  // Conversations kept on this device only. Nothing is sent anywhere.
  // Whether Recent is collapsed, so it stays how the member left it.
  const RECENT_OPEN_KEY = 'unionBuddyRecentOpen';
  const LANG_KEY = 'unionBuddyLang';

  const CHATS_KEY = 'unionBuddyChats';
  const MAX_CHATS = 20;
  let turns = [];
  let chatStarted = false;
  let currentOnboardingStep = 1;
  let isRecording = false;
  let selectedRating = null;
  // Which plant a member works at decides whether their own local agreement
  // is searched, so it has to survive a reload rather than resetting to
  // blank and quietly falling back to the national agreement alone.
  const PLANT_KEY = 'unionBuddyPlant';
  let userPlant = localStorage.getItem(PLANT_KEY) || '';

  // What a member types, and what the model returns, both land in innerHTML
  // below. Markdown needs no angle brackets, so neutralising them keeps
  // every heading, list and table working while stopping a pasted (or
  // model-echoed) tag from becoming live DOM.
  const noTags = (s) => String(s == null ? '' : s)
    .replace(/</g, '&lt;').replace(/>/g, '&gt;');
  let currentLanguage = 'en';
  let speechRecognition = null;

  // The page and the API are served by the same Cloud Run service now, so
  // /chat is a same-origin request. No absolute URL, no CORS.
  const BACKEND_URL = '';
  
  console.log("Backend URL:", BACKEND_URL);

  // Feature detection
  const hasWebSpeechAPI = 'webkitSpeechRecognition' in window || 'SpeechRecognition' in window;

  // Initialize the app
  const initApp = () => {
    createWelcomeScreen();
    renderRecentChats();
    // After setupEventListeners, which resolves the member's plant from
    // storage or the dropdown's default. The channel rail depends on it.
    setupEventListeners();
    renderChannels();
    setupRecentToggle();

    // Restore the member's language so answers keep coming in it.
    try {
      const saved = localStorage.getItem(LANG_KEY);
      if (saved && saved !== currentLanguage) switchLanguage(saved, true);
    } catch (e) { /* private mode */ }
    checkForFirstTimeUser();
    
    // Set up Web Speech API if available
    if (hasWebSpeechAPI) {
      setupSpeechRecognition();
    } else {
      if (voiceButton) voiceButton.style.display = 'none';
    }
    
    // Run on load and resize
    window.addEventListener('resize', adjustViewportHeight);
    window.addEventListener('orientationchange', adjustViewportHeight);
    adjustViewportHeight();
    
    // Initialize mobile menu handlers
    if (mobileMenuBtn) {
      mobileMenuBtn.addEventListener('click', toggleSidebar);
    }
    
    // Initialize submenu toggles
    const menuToggles = document.querySelectorAll('.menu-toggle');
    menuToggles.forEach(toggle => {
      toggle.addEventListener('click', (e) => {
        e.preventDefault();
        const parentItem = toggle.closest('.nav-item');
        const toggleIcon = toggle.querySelector('.toggle-icon');
        if (parentItem) {
          parentItem.classList.toggle('expanded');
          if (toggleIcon) {
            toggleIcon.classList.toggle('rotated');
          }
        }
      });
    });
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
    if (onboardingOverlay) {
      onboardingOverlay.classList.add('active');
    }
  };

  // Update onboarding step content
  const updateOnboardingStep = () => {
    const onboardingStep = document.querySelector('.onboarding-step');
    if (!onboardingStep) return;
    
    const onboardingContent = onboardingStep.querySelector('.onboarding-content');
    if (!onboardingContent) return;
    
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
    if (onboardingOverlay) {
      onboardingOverlay.classList.remove('active');
    }
  };

  // Create the welcome screen
  const createWelcomeScreen = () => {
    if (!chat) return;
    
    // Clear chat
    while (chat.firstChild) {
      chat.removeChild(chat.firstChild);
    }
    
    // Create welcome screen
    const welcomeScreen = document.createElement('div');
    welcomeScreen.className = 'welcome-screen';
    
    // The book's identity first: what this is and what it covers.
    const welcomeTitle = document.createElement('h1');
    welcomeTitle.className = 'welcome-title';
    welcomeTitle.textContent = 'Ask the contract.';
    welcomeScreen.appendChild(welcomeTitle);

    const welcomeMeta = document.createElement('p');
    welcomeMeta.className = 'welcome-meta';
    welcomeMeta.textContent = 'The 2023 UAW\u2013Stellantis national agreement, the Letters, '
      + 'Memoranda and Agreements book, and your plant\u2019s local agreement. Every answer '
      + 'cites which book and which section it came from.';
    welcomeScreen.appendChild(welcomeMeta);

    const promptsContainer = document.createElement('div');
    promptsContainer.className = 'example-prompts';
    
    // Add example prompts with icons
    const prompts = [
      { text: 'How many bereavement days for a grandparent?' },
      { text: 'What are my vacation hours after 15 years?' },
      { text: 'Which days are paid holidays this year?' },
      { text: 'How do I file a grievance?' },
      { text: 'How much notice before my shift changes?' },
      { text: 'What counts as my immediate family?' }
    ];

    
    prompts.forEach(prompt => {
      const button = document.createElement('button');
      button.className = 'example';
      button.setAttribute('aria-label', `Ask about ${prompt.text}`);
      
      const textSpan = document.createElement('span');
      textSpan.textContent = prompt.text;
      
      button.appendChild(textSpan);
      
      button.addEventListener('click', () => {
        if (input) {
          input.value = prompt.text;
          input.focus();
          // Auto-submit after small delay to simulate clicking
          setTimeout(() => {
            handleFormSubmit();
          }, 300);
        }
      });
      
      promptsContainer.appendChild(button);
    });
    
    welcomeScreen.appendChild(promptsContainer);
    chat.appendChild(welcomeScreen);
  };
  
  // Toggle sidebar on mobile
  const toggleSidebar = () => {
    if (sidebar) {
      if (sidebar.classList.contains('active')) {
        closeSidebar();
      } else {
        openSidebar();
      }
    }
  };
  
  // Open sidebar
  const openSidebar = () => {
    if (sidebar) {
      sidebar.classList.add('active');
    }
    if (sidebarOverlay) {
      sidebarOverlay.classList.add('active');
    }
    document.body.classList.add('sidebar-open');
  };
  
  // Close sidebar function
  const closeSidebar = () => {
    if (sidebar) {
      sidebar.classList.remove('active');
    }
    if (sidebarOverlay) {
      sidebarOverlay.classList.remove('active');
    }
    document.body.classList.remove('sidebar-open');
  };

  // Open file upload modal
  const openFileUploadModal = () => {
    if (fileUploadModal) {
      fileUploadModal.classList.add('active');
    }
  };

  // Close file upload modal
  const closeFileUploadModal = () => {
    if (fileUploadModal) {
      fileUploadModal.classList.remove('active');
      // Reset the file input
      if (contractFileInput) {
        contractFileInput.value = '';
      }
      if (uploadPreview) {
        uploadPreview.innerHTML = '';
        uploadPreview.classList.remove('active');
      }
    }
  };

  // Handle file selection
  const handleFileSelection = (event) => {
    const file = event.target.files[0];
    if (file && uploadPreview) {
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
    if (!contractFileInput) return;
    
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
    if (!feedbackModal) return;
    
    // Reset previous selections
    selectedRating = null;
    document.querySelectorAll('.rating-btn').forEach(btn => {
      btn.classList.remove('selected');
    });
    
    const feedbackText = document.getElementById('feedback-text');
    if (feedbackText) {
      feedbackText.value = '';
    }
    
    // Store message ID for reference
    feedbackModal.dataset.messageId = messageId;
    
    feedbackModal.classList.add('active');
  };

  // Close feedback modal
  const closeFeedbackModal = () => {
    if (feedbackModal) {
      feedbackModal.classList.remove('active');
    }
  };

  // Handle rating selection
  const handleRatingSelection = (rating) => {
    selectedRating = rating;
    
    // Update UI to highlight selected rating
    document.querySelectorAll('.rating-btn').forEach(btn => {
      btn.classList.remove('selected');
    });
    
    const selectedBtn = document.querySelector(`.rating-btn[data-rating="${rating}"]`);
    if (selectedBtn) {
      selectedBtn.classList.add('selected');
    }
  };

  // Submit feedback
  const submitFeedback = () => {
    if (!feedbackModal) return;
    
    const messageId = feedbackModal.dataset.messageId;
    const feedbackText = document.getElementById('feedback-text');
    const feedbackValue = feedbackText ? feedbackText.value : '';
    
    if (selectedRating) {
      // In a real implementation, this would send the feedback to a server
      console.log('Feedback submitted:', {
        messageId,
        rating: selectedRating,
        feedback: feedbackValue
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

  // Handle plant selection
  const handlePlantSelection = (event) => {
    userPlant = event.target.value;
    try { localStorage.setItem(PLANT_KEY, userPlant); } catch (e) { /* private mode */ }
    renderChannels();
    
    // In a real implementation, this would fetch plant-specific information
    if (userPlant) {
      showToast(`Location set to: ${event.target.options[event.target.selectedIndex].text}`);
    }
  };

  // Handle language selection
  const switchLanguage = (lang, silent) => {
    currentLanguage = lang;
    
    // Update UI to highlight selected language
    document.querySelectorAll('.language-btn').forEach(btn => {
      btn.classList.remove('active');
    });
    
    const selectedLangBtn = document.querySelector(`.language-btn[data-lang="${lang}"]`);
    if (selectedLangBtn) {
      selectedLangBtn.classList.add('active');
    }
    
    try { localStorage.setItem(LANG_KEY, lang); } catch (e) { /* private mode */ }

    // Say what actually changes. The interface stays in English; the
    // answers come back in the chosen language, and claiming more than
    // that is how the old toast misled anyone who tapped ES.
    // Restoring a saved choice on load is not a change the member made,
    // so it should not announce itself.
    if (silent) return;
    showToast({
      es: 'Las respuestas vendrán en español.',
      fr: 'Les réponses seront en français.'
    }[lang] || 'Answers will come in English.');
  };

  // Handle resource topic selection
  const handleResourceSelection = (topic) => {
    if (!chat) return;
    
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
      case 'timeoff':
        response = "# UAW Time Off Policies\n\nYour contract provides several types of paid time off:\n\n- **Vacation**: 2 weeks (1-5 years), 3 weeks (5-15 years), 4 weeks (15+ years)\n- **Sick Leave**: 10 days annually, accumulating up to 30 days\n- **Personal Days**: 3 days per year, must be scheduled in advance\n- **Bereavement**: 3 days for immediate family, 1 day for extended family\n- **Holidays**: 11 paid holidays including floating holiday\n\nTime off requests should be submitted at least two weeks in advance for approval.\n\nWould you like information about a specific type of leave?";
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

  // Append a message to the chat
  const appendMessage = (sender, text, isStreaming = false) => {
    if (!chat) return;
    
    // Remove welcome screen if present
    const welcomeScreen = document.querySelector('.welcome-screen');
    if (welcomeScreen) {
      chat.removeChild(welcomeScreen);
      chatStarted = true;
    }
    
    // An answer is arriving: retire the working state in place.
    if (sender === 'assistant' && text) {
      const pending = document.querySelector('.message.assistant.pending');
      if (pending) {
        pending.classList.remove('pending');
        const working = pending.querySelector('.working');
        if (working) working.remove();
      }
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
      if (content && typeof marked !== 'undefined') {
        content.innerHTML = marked.parse(noTags(text));
      } else {
        console.error("Marked library not available or message-text element not found");
      }
    } else {
      msg = document.createElement('div');
      msg.className = `message ${sender}`;
      msg.dataset.id = messageId;
      
      if (sender === 'user') {
        msg.innerHTML = `
          <div class="message-content">
            <div class="message-text">${noTags(text)}</div>
          </div>
          <div class="message-timestamp">
            ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </div>
        `;
      } else {
        if (typeof marked !== 'undefined') {
          msg.innerHTML = `
            <div class="message-content">
              <div class="message-text">${marked.parse(noTags(text))}</div>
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
        } else {
          console.error("Marked library not available");
          msg.innerHTML = `
            <div class="message-content">
              <div class="message-text">${noTags(text)}</div>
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
  
  // ---------------------------------------------------------------------
  // Recent conversations, kept in this browser.
  // ---------------------------------------------------------------------
  const readChats = () => {
    try {
      const raw = localStorage.getItem(CHATS_KEY);
      const list = raw ? JSON.parse(raw) : [];
      return Array.isArray(list) ? list : [];
    } catch (e) {
      return [];   // private window, blocked storage, or corrupt entry
    }
  };

  const writeChats = (list) => {
    try {
      localStorage.setItem(CHATS_KEY, JSON.stringify(list.slice(0, MAX_CHATS)));
    } catch (e) {
      /* Storage is a convenience here; the app works without it. */
    }
  };

  const saveCurrentChat = () => {
    if (!turns.length) return;
    const first = turns.find(t => t.role === 'user');
    if (!first) return;

    const list = readChats().filter(c => c.id !== currentConversationId);
    list.unshift({
      id: currentConversationId,
      title: first.text.replace(/\s+/g, ' ').trim().slice(0, 70),
      updated: Date.now(),
      turns: turns
    });
    writeChats(list);
    renderRecentChats();
  };

  const relativeDay = (ms) => {
    const days = Math.floor((Date.now() - ms) / 86400000);
    if (days <= 0) return 'Today';
    if (days === 1) return 'Yesterday';
    if (days < 7) return days + ' days ago';
    return new Date(ms).toLocaleDateString([], { month: 'short', day: 'numeric' });
  };

  const openChat = (id) => {
    const chatRecord = readChats().find(c => c.id === id);
    if (!chatRecord || !chat) return;

    saveCurrentChat();
    currentConversationId = chatRecord.id;
    turns = chatRecord.turns.slice();
    chat.innerHTML = '';
    chatStarted = true;

    turns.forEach(t => appendMessage(t.role, t.text));
    chat.scrollTop = chat.scrollHeight;
    renderRecentChats();
    if (window.innerWidth <= 860) closeSidebar();
  };

  const renderRecentChats = () => {
    const host = document.getElementById('recent-chats');
    if (!host) return;
    const list = readChats();
    host.innerHTML = '';

    if (!list.length) {
      const empty = document.createElement('p');
      empty.className = 'rail-empty';
      empty.textContent = 'Your questions will be listed here.';
      host.appendChild(empty);
      return;
    }

    list.slice(0, 8).forEach(c => {
      const btn = document.createElement('button');
      btn.className = 'rail-item' + (c.id === currentConversationId ? ' current' : '');
      btn.innerHTML = '<span class="rail-title"></span><span class="rail-when"></span>';
      btn.querySelector('.rail-title').textContent = c.title;
      btn.querySelector('.rail-when').textContent = relativeDay(c.updated);
      btn.addEventListener('click', () => openChat(c.id));
      host.appendChild(btn);
    });
  };

  const setRecentOpen = (open) => {
    const rail = document.getElementById('rail-recent');
    const btn = document.getElementById('recent-toggle');
    if (!rail || !btn) return;
    rail.classList.toggle('collapsed', !open);
    btn.setAttribute('aria-expanded', String(open));
    try { localStorage.setItem(RECENT_OPEN_KEY, open ? '1' : '0'); }
    catch (e) { /* private mode */ }
  };

  const setupRecentToggle = () => {
    const btn = document.getElementById('recent-toggle');
    if (!btn) return;
    let open = true;
    try { open = localStorage.getItem(RECENT_OPEN_KEY) !== '0'; } catch (e) {}
    setRecentOpen(open);
    btn.addEventListener('click', () => {
      setRecentOpen(btn.getAttribute('aria-expanded') !== 'true');
    });
  };

  const renderChannels = () => {
    const host = document.getElementById('local-channels');
    if (!host) return;
    host.innerHTML = '';

    const mine = PLANT_CHANNELS[userPlant] || [];

    // Say plainly that we have nothing for this plant, rather than leaving
    // a blank space that reads as "your local does not post anything".
    if (!mine.length) {
      const note = document.createElement('p');
      note.className = 'rail-empty';
      note.textContent = 'No channel on file for your plant yet.';
      host.appendChild(note);
    }

    [...mine, ...UNION_LINKS].forEach(ch => {
      const youtube = ch.kind === 'youtube';
      const a = document.createElement('a');
      a.className = 'rail-item channel';
      a.href = ch.url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.innerHTML =
        (youtube ? '<i class="fa-brands fa-youtube"></i>'
                 : '<i class="fa-solid fa-arrow-up-right-from-square"></i>') +
        '<span class="rail-title"></span><span class="rail-when"></span>';
      a.querySelector('.rail-title').textContent = ch.name;
      a.querySelector('.rail-when').textContent =
        ch.label || (youtube ? 'YouTube' : 'link');
      host.appendChild(a);
    });
  };

  // Add loading indicator: the answer card, before it has an answer.
  const showLoading = () => {
    if (!chat) return;

    const existing = document.querySelector('.message.assistant.pending');
    if (existing) existing.remove();

    const msg = document.createElement('div');
    msg.className = 'message assistant pending';
    msg.innerHTML = `
      <div class="message-content">
        <div class="working" role="status" aria-live="polite">
          <span class="working-label">Reading the agreement</span>
          <span class="working-bar"><i></i></span>
        </div>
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
    chat.scrollTop = chat.scrollHeight;
  };

  // Toggle send button state
  const toggleSendButton = (isGenerating) => {
    if (!sendButton) return;
    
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
  const renderCitations = (citations) => {
    if (!Array.isArray(citations) || !citations.length) return;
    const content = document.querySelector('.message.assistant:last-child .message-content');
    if (!content || content.querySelector('.sources')) return;

    // One chip per section, in the order retrieval ranked them.
    const seen = new Set();
    const items = [];
    citations.forEach(c => {
      const section = ((c && c.citation) || '').split('>').pop().trim();
      if (!section || seen.has(section)) return;
      seen.add(section);
      items.push({ section: section, page: c.page });
    });
    if (!items.length) return;

    const wrap = document.createElement('div');
    wrap.className = 'sources';
    const label = document.createElement('span');
    label.className = 'sources-label';
    label.textContent = items.length === 1 ? 'Source' : 'Sources';
    wrap.appendChild(label);
    items.slice(0, 4).forEach(function (it) {
      const chip = document.createElement('span');
      chip.className = 'source';
      chip.textContent = it.page ? it.section + ' \u00b7 p.' + it.page : it.section;
      wrap.appendChild(chip);
    });
    content.appendChild(wrap);
  };

  const simulateStreamingResponse = async (response, citations) => {
    isGenerating = true;
    toggleSendButton(isGenerating);
    
    // Start with empty message
    appendMessage('assistant', '', true);
    const live = document.querySelector('.message.assistant:last-child');
    if (live) live.classList.add('streaming');
    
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
    
    if (live) live.classList.remove('streaming');
    renderCitations(citations);
    turns.push({ role: 'assistant', text: response });
    saveCurrentChat();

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
    
    if (!input) return;
    
    const text = input.value.trim();
    if (!text) return;
    
    appendMessage('user', text);
    turns.push({ role: 'user', text: text });
    input.value = '';
    
    // Reset input height
    input.style.height = 'auto';
    
    // Show loading indicator
    showLoading();
    
    try {
      // Log the request details
      console.log(`Sending request to ${BACKEND_URL}/chat with query: ${text}`);
      
      // Send request to Cloud Run backend
      const res = await fetch(`${BACKEND_URL}/chat`, {
        method: 'POST',
        headers: { 
          'Content-Type': 'application/json',
          'Accept': 'application/json'
        },
        body: JSON.stringify({ 
          query: text,
          conversationId: currentConversationId,
          plantLocation: userPlant,
          language: currentLanguage
        })
      });
      
      console.log('Response status:', res.status, res.statusText);
      
      // Check if request was successful
      if (!res.ok) {
        console.error(`API error: ${res.status} ${res.statusText}`);
        throw new Error(`API returned ${res.status}: ${res.statusText}`);
      }
      
      const data = await res.json();
      console.log('API response received');
      
      if (data && data.answer) {
        simulateStreamingResponse(data.answer, data.citations);
      } else {
        console.warn('No answer in API response, using fallback response');
        const fallbackResponse = "I apologize, but I couldn't retrieve information from the contract database. Please try again later or contact your union representative for immediate assistance.";
        simulateStreamingResponse(fallbackResponse);
      }
      
    } catch (err) {
      console.error('Error connecting to backend:', err);
      
      // Show error message
      const errorMessage = "I'm having trouble connecting to the contract database right now. This might be due to network issues or system maintenance. Please try again in a few minutes.";
      simulateStreamingResponse(errorMessage);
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
    if (form) {
      form.addEventListener('submit', handleFormSubmit);
    }
    
    // Send button click
    if (sendButton) {
      sendButton.addEventListener('click', handleFormSubmit);
    }
    
    // Input auto-resize
    if (input) {
      input.addEventListener('input', () => {
        input.style.height = 'auto';
        const newHeight = Math.min(input.scrollHeight, 120); // Limit max height
        input.style.height = newHeight + 'px';
      });
    }
    
    // New chat functionality
    if (newChatButton) {
      newChatButton.addEventListener('click', () => {
        saveCurrentChat();
        turns = [];
        currentConversationId = Date.now().toString();

        // Create welcome screen
        createWelcomeScreen();
        chatStarted = false;
        renderRecentChats();
        
        // Close sidebar on mobile
        if (window.innerWidth <= 768) {
          closeSidebar();
        }
      });
    }
    
    // Attachment button - open file upload modal
    if (attachmentButton) {
      attachmentButton.addEventListener('click', openFileUploadModal);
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
    
    // Plant selection
    if (plantSelector) {
      // Restore the saved plant, or adopt whatever the markup defaults to,
      // so the first question of a session is already scoped correctly.
      if (userPlant) {
        plantSelector.value = userPlant;
      }
      if (!plantSelector.value) {
        plantSelector.selectedIndex = 0;
      }
      userPlant = plantSelector.value;
      plantSelector.addEventListener('change', handlePlantSelection);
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
    
    // Sidebar overlay click
    if (sidebarOverlay) {
      sidebarOverlay.addEventListener('click', closeSidebar);
    }
    
    // Add keyboard shortcuts
    document.addEventListener('keydown', (e) => {
      // Enter to submit (without shift)
      if (e.key === 'Enter' && !e.shiftKey && document.activeElement === input) {
        e.preventDefault();
        handleFormSubmit();
      }
      
      // Escape to close modals
      if (e.key === 'Escape') {
        if (fileUploadModal && fileUploadModal.classList.contains('active')) {
          closeFileUploadModal();
        } else if (feedbackModal && feedbackModal.classList.contains('active')) {
          closeFeedbackModal();
        } else if (onboardingOverlay && onboardingOverlay.classList.contains('active')) {
          closeOnboarding();
        } else if (sidebar && sidebar.classList.contains('active') && window.innerWidth <= 768) {
          closeSidebar();
        }
      }
    });
  };
  
  // Make toggleSidebar available globally
  window.toggleSidebar = toggleSidebar;
  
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
  `;
  document.head.appendChild(style);
});
