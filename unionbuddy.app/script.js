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
  let currentConversationId = 'default';
  let chatStarted = false;
  let currentOnboardingStep = 1;
  let isRecording = false;
  let selectedRating = null;
  let userPlant = '';
  let currentLanguage = 'en';
  let speechRecognition = null;

  // *** IMPORTANT FIX: Use production backend URL instead of localhost ***
  // This is the key change needed for production deployment
  const BACKEND_URL = window.location.origin; // Use same domain as frontend
  
  // For debugging - log the backend URL
  console.log("Backend URL:", BACKEND_URL);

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

  // ... [rest of your existing functions] ...

  // *** UPDATED: Form submission handler with improved cloud-ready error handling ***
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
      // Log the request for debugging
      console.log(`Sending request to ${BACKEND_URL}/chat`);
      
      // Send request to cloud backend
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
      
      // Log response status for debugging
      console.log('Response status:', res.status, res.statusText);
      
      // Check for errors
      if (!res.ok) {
        console.error(`API error: ${res.status} ${res.statusText}`);
        
        // Try to get error details
        let errorText;
        try {
          errorText = await res.text();
          console.error('Error response:', errorText);
        } catch (e) {
          console.error('Could not read error response');
        }
        
        throw new Error(`API returned ${res.status}: ${res.statusText}`);
      }
      
      // Process successful response
      const data = await res.json();
      console.log('API response received');
      
      if (data && data.answer) {
        simulateStreamingResponse(data.answer);
      } else {
        console.warn('No answer in API response, using fallback');
        const fallbackResponse = "I apologize, but I couldn't retrieve information from the contract database. Please try again later or contact your union representative for immediate assistance.";
        simulateStreamingResponse(fallbackResponse);
      }
      
    } catch (err) {
      console.error('Error connecting to backend:', err);
      
      // Show user-friendly error message
      const errorMessage = "I'm having trouble connecting to the contract database right now. This might be due to network issues or system maintenance. Please try again in a few minutes.";
      simulateStreamingResponse(errorMessage);
    }
  };

  // ... [rest of your existing functions] ...

  // Start the app
  initApp();
});
