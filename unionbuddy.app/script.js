document.addEventListener('DOMContentLoaded', () => {
  // DOM Elements
  const chat = document.getElementById('chat');
  const form = document.getElementById('chat-form');
  const input = document.getElementById('user-input');
  const sendButton = document.getElementById('send-button');
  const mobileMenuBtn = document.getElementById('mobile-menu-btn');
  const sidebar = document.getElementById('sidebar');
  const sidebarOverlay = document.getElementById('sidebar-overlay');
  const newChatButtons = document.querySelectorAll('.start-new');
  const voiceButton = document.getElementById('voice-button');
  const plantSelector = document.getElementById('plant-selector');
  const languageButtons = document.querySelectorAll('.language-btn');
  const resourceLinks = document.querySelectorAll('.resource-link');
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
      // The podcast used to sit here, asking the chat for the latest
      // episode. "Plant updates" in the nav does that job and more --
      // every episode rather than the newest, openable and readable --
      // so two doors to one room was all this had become. The chat
      // still answers about any episode when asked.
      //
      // No host label: "uaw1700.com" beside "Local 1700 website" tells a
      // member nothing the name hasn't, and it was squeezing the name into
      // an ellipsis. A host label earns its place only where the
      // destination isn't obvious, as fcagroup.com does behind "The Hub".
      { name: 'Local 1700 website', url: 'https://www.uaw1700.com/', kind: 'link' },
      // Food trucks belong here rather than under Resources. Resources
      // puts questions to the books; this is a place to go, so it needs no
      // explaining of why it arrives without a citation. It is also per
      // plant, as the schedule is: Sterling Heights' trucks tell a member
      // at Warren Truck nothing.
      { name: 'Food truck schedule', kind: 'truck',
        url: 'https://www.uaw1700.com/index.cfm?zone=/unionactive/private_view_page.cfm&page=FOOD20SCHEDULES',
        label: 'uaw1700.com' }
    ]
  };

  // The Resources menu asks these. Each is phrased the way a member would
  // say it out loud, so retrieval has something to match against.
  // Health Benefits and Education answer thinly until Exhibit B and the
  // training materials are loaded; the answer says so rather than guessing.
  const RESOURCE_QUESTIONS = {
    collective: 'What is the grievance procedure and what are the steps?',
    healthcare: 'What health care coverage does the contract provide?',
    timeoff: 'How much vacation time am I entitled to, and how is it scheduled?',
    safety: 'What are my rights to refuse unsafe work?',
    education: 'What tuition assistance or training does the contract provide?'
  };

  // Shown to every member whatever their plant.
  const UNION_LINKS = [
    { name: 'The Hub', url: 'http://thehub.fcagroup.com/', kind: 'link',
      label: 'fcagroup.com' }
  ];

  // Conversations kept on this device only. Nothing is sent anywhere.
  // Whether Recent is collapsed, so it stays how the member left it.
  const RECENT_OPEN_KEY = 'unionBuddyRecentOpen';
  const LANG_KEY = 'unionBuddyLang';

  const CHATS_KEY = 'unionBuddyChats';
  const MAX_CHATS = 20;
  // Six turns is enough to resolve "this" and "what about..." without
  // dragging an earlier topic into the current search.
  const HISTORY_TURNS = 6;
  let turns = [];
  let lastCitations = [];
  let pendingFeedback = { question: '', answer: '' };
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
    // First, because it resolves the member's plant from storage or the
    // dropdown's default, and what is drawn next depends on it.
    setupEventListeners();
    createWelcomeScreen();
    renderRecentChats();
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
          const open = parentItem.classList.toggle('expanded');
          toggle.setAttribute('aria-expanded', String(open));
          if (toggleIcon) {
            toggleIcon.classList.toggle('rotated', open);
          }
        }
      });
    });
  };

  // Check for first-time user and show onboarding
  const checkForFirstTimeUser = () => {
    // Private browsing throws on both calls; a member who cannot be
    // remembered should still get the site, not a dead script.
    let seen = true;
    try { seen = !!localStorage.getItem('uawUnionBuddyHasVisited'); } catch (e) { return; }

    if (!seen) {
      setTimeout(showOnboarding, 1000);
      try { localStorage.setItem('uawUnionBuddyHasVisited', 'true'); } catch (e) { /* private mode */ }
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
    
    // Three screens, not five. A member on break wants to type a question,
    // and each screen here has to earn the delay: what this is and what it
    // is not, why an answer can be trusted, and the one setting that
    // changes the answers they get.
    switch(currentOnboardingStep) {
      case 1:
        stepContent = `
          <h2>This is not official</h2>
          <p>Union Buddy reads the agreements and answers questions about them.
          It is not the union and it is not the company. For anything urgent,
          or anything you are about to act on, go to your committeeperson.</p>
          <div class="onboarding-actions">
            <button id="skip-tour" class="secondary-btn">Skip</button>
            <button id="next-step" class="primary-btn">Next</button>
          </div>
        `;
        break;
      case 2:
        stepContent = `
          <h2>Every answer names its source</h2>
          <p>Answers come back with the book and the section they came from, so
          you can look it up yourself and take the page number with you. If an
          answer has no citation, it found nothing &mdash; it will say so rather
          than guess.</p>
          <div class="onboarding-actions">
            <button id="prev-step" class="secondary-btn">Back</button>
            <button id="next-step" class="primary-btn">Next</button>
          </div>
        `;
        break;
      case 3:
        stepContent = `
          <h2>Set your plant</h2>
          <p>Local agreements differ, so pick yours and the answers will be
          yours rather than someone else&rsquo;s. You can change it any time.</p>
          <select id="tour-plant" class="select-input" aria-label="Your plant"></select>
          <div class="onboarding-actions">
            <button id="prev-step" class="secondary-btn">Back</button>
            <button id="finish-tour" class="primary-btn">Start asking</button>
          </div>
        `;
        break;
    }
    
    onboardingContent.innerHTML = stepContent;
    copyPlantList(document.getElementById('tour-plant'));
    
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
    if (currentOnboardingStep < 3) {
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
    // This is the only copy of these words. index.html used to carry a
    // second static welcome screen that this function overwrote on load,
    // which is how the line went on naming three books for the weeks after
    // there were seven.
    welcomeMeta.textContent = 'The 2023 UAW\u2013Stellantis national agreement, the Letters, '
      + 'Memoranda and Agreements book, '
      + (hasLocal() ? 'your plant\u2019s local agreement, ' : '')
      + 'and the benefit books \u2014 health care, SUB pay and profit sharing, savings and '
      + 'pension. Every answer names the book, the section, and the page printed in it, and '
      + 'you can open the clause it came from.'
      + (hasLocal() ? '' : ' Your plant\u2019s own local agreement isn\u2019t loaded yet, so '
         + 'for anything local, ask your committeeperson.');
    welcomeScreen.appendChild(welcomeMeta);

    // The two things here that are not a question. Both are in the menu,
    // which a member with a question never opens. views.js does the rest.
    const doors = document.createElement('div');
    doors.className = 'doors';
    [['nav-timeoff', 'fa-regular fa-calendar', 'My time off'],
     ['nav-stub', 'fa-solid fa-receipt', 'Check my pay stub']]
      .forEach(([nav, icon, text]) => {
        const door = document.createElement('button');
        door.type = 'button';
        door.className = 'door';
        door.dataset.open = nav;
        const i = document.createElement('i');
        i.className = icon;
        i.setAttribute('aria-hidden', 'true');
        door.append(i, text);
        doors.appendChild(door);
      });
    welcomeScreen.appendChild(doors);

    const promptsContainer = document.createElement('div');
    promptsContainer.className = 'example-prompts';
    
    // Add example prompts with icons
    const prompts = [
      { text: 'How many bereavement days for a grandparent?' },
      { text: 'What are my vacation hours after 15 years?' },
      { text: 'Which days are paid holidays this year?' },
      { text: 'How do I file a grievance?' },
      { text: 'How much notice before a shift preference move?' },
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
    // Centres the block in the leftover height; dropped once a conversation starts.
    // Tail padding from the previous conversation would push it off centre.
    chat.style.removeProperty('--tail-pad');
    chat.classList.add('is-welcome');
    chat.appendChild(welcomeScreen);
  };
  
  // Toggle sidebar on mobile
  const toggleSidebar = () => {
    if (sidebar) {
      // What the page actually shows. The nav entries close the menu by
      // dropping this class alone, and going by "active" made the next tap
      // on the menu button close a menu that was already closed.
      if (document.body.classList.contains('sidebar-open')) {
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

  // Open feedback modal
  const openFeedbackModal = (exchange) => {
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
    const reasons = document.getElementById('feedback-reasons');
    if (reasons) {
      reasons.hidden = true;
      reasons.querySelectorAll('input').forEach(i => { i.checked = false; });
    }
    
    pendingFeedback = exchange || { question: '', answer: '' };
    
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
    // Only an answer that was wrong has a reason it was wrong.
    const reasons = document.getElementById('feedback-reasons');
    if (reasons) reasons.hidden = rating !== '1';
  };

  // Submit feedback
  const submitFeedback = async () => {
    if (!feedbackModal) return;

    if (!selectedRating) {
      showToast('Pick \u201cNot right\u201d or \u201cThis helped\u201d first.');
      return;
    }

    const box = document.getElementById('feedback-text');
    // The reasons go in front of the comment, so they are read wherever
    // comments already are.
    const picked = selectedRating === '1'
      ? [...document.querySelectorAll('#feedback-reasons input:checked')]
        .map(i => i.value) : [];
    const body = {
      rating: selectedRating === '2' ? 'up' : 'down',
      comment: (picked.length ? `[${picked.join('; ')}] ` : '')
        + (box ? box.value : ''),
      question: pendingFeedback.question,
      answer: pendingFeedback.answer,
      plant: userPlant || '',
      language: currentLanguage
    };

    // Closed straight away: a member who has said their piece should not be
    // made to wait on a round trip to find out it landed.
    closeFeedbackModal();

    try {
      const res = await fetch(`${BACKEND_URL}/feedback`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      if (!res.ok) throw new Error(`feedback returned ${res.status}`);
      window.UnionBuddyCount?.event('answer_rated',
        { helped: body.rating === 'up' ? 'yes' : 'no' });
      showToast('Sent. Thanks \u2014 this is how the answers get better.');
    } catch (err) {
      console.error('Feedback failed:', err);
      showToast('Could not send that just now. Try again in a minute.');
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
    showPlant();
    renderChannels();
    // The welcome screen says whether this plant's own agreement is loaded.
    if (chat && chat.classList.contains('is-welcome')) createWelcomeScreen();

    // The plant rides along on every question: retrieve() uses it to keep
    // one local's language out of another local's answers.
    showToast(hasLocal()
      ? `Answers will include the local agreement for ${plantName()}.`
      : `${plantName()} is set. Its local agreement isn\u2019t loaded yet, so `
        + 'answers come from the national books.');
  };

  const plantOption = () =>
    plantSelector && plantSelector.options[plantSelector.selectedIndex];
  const plantName = () => (plantOption() ? plantOption().text.trim() : '');
  // Whether this plant's own agreement is in the index, which is how the
  // list in index.html is already grouped.
  const hasLocal = () => !!(plantOption()
    && plantOption().closest('optgroup[data-local]'));

  // Every copy of the plant list says the same thing. Local 1700 is the
  // default, and it used to be shown only at the bottom of the menu: a
  // member at Warren who never looked there got Sterling Heights' local
  // rules and nothing on screen to say so.
  const showPlant = () => {
    document.querySelectorAll('#plant-selector, .plant-copy').forEach(
      sel => { sel.value = userPlant; });
    const name = document.getElementById('plant-now-name');
    if (name) name.textContent = plantName();
  };
  const copyPlantList = (sel) => {
    if (!sel || !plantSelector) return;
    sel.innerHTML = plantSelector.innerHTML;
    sel.classList.add('plant-copy');
    sel.value = userPlant;
    sel.addEventListener('change', handlePlantSelection);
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
  //
  // A topic is a question put to the books, not a page of stored text.
  // It takes the same road as everything else a member asks: retrieval,
  // then an answer that names the book and section. A contract tool must
  // never hold an answer of its own, because the books get renegotiated
  // and a stored answer does not.
  const handleResourceSelection = (topic) => {
    const question = RESOURCE_QUESTIONS[topic];
    if (!question || !input) return;

    input.value = question;
    handleFormSubmit();

    // Close sidebar on mobile
    if (window.innerWidth <= 768) {
      closeSidebar();
    }
  };

  // Append a message to the chat

  // Reading a long answer should not mean scrolling back up to find its
  // start. Chasing the bottom as text streams in does exactly that: the
  // view jumps with every chunk and settles at the end, which is the one
  // place the member has not read yet.
  //
  // So the question is the anchor. On asking, it moves to the top of the
  // view and stays there while the answer fills the space below it, read
  // from the first word without the page moving under them. A spacer
  // makes that possible for the newest turn, which would otherwise have
  // nothing beneath it to scroll against; it is only as tall as the gap
  // left over, so a long answer leaves no dead space.
  const SCROLL_PAD = 12;

  // Padding on the container, not a spacer element: the streaming code
  // finds the bubble it is filling with '.message.assistant:last-child',
  // and a trailing div would break that into a new bubble per chunk.
  const lastQuestion = () => {
    if (!chat) return null;
    const all = chat.querySelectorAll('.message.user');
    return all.length ? all[all.length - 1] : null;
  };

  // Measuring costs a scroll position. Zeroing our own padding collapses
  // scrollHeight, the browser clamps scrollTop to what is left that
  // instant, and putting the padding back does not put the scroll back --
  // so the question slid down the screen as its answer grew. Save it,
  // restore it, and keep the restore out of the smooth scrolling so it is
  // not animated into another visible jump.
  const withoutAnimation = (fn) => {
    const prev = chat.style.scrollBehavior;
    chat.style.scrollBehavior = 'auto';
    try { fn(); } finally { chat.style.scrollBehavior = prev; }
  };

  const sizeTailPad = () => {
    if (!chat) return;
    const anchor = lastQuestion();
    if (!anchor) { chat.style.removeProperty('--tail-pad'); return; }
    withoutAnimation(() => {
      const keep = chat.scrollTop;
      chat.style.setProperty('--tail-pad', '0px');
      const room = chat.clientHeight;
      // scrollHeight rather than summing offsetHeight: it counts the
      // margins between bubbles, which offsetHeight leaves out.
      const below = chat.scrollHeight - anchor.offsetTop;
      chat.style.setProperty('--tail-pad',
        Math.max(0, room - below - SCROLL_PAD) + 'px');
      chat.scrollTop = keep;
    });
  };

  const anchorLatestQuestion = () => {
    const anchor = lastQuestion();
    if (!chat || !anchor) return;
    sizeTailPad();
    chat.scrollTop = Math.max(0, anchor.offsetTop - SCROLL_PAD);
  };

  const scrollToEnd = () => {
    if (!chat) return;
    chat.style.removeProperty('--tail-pad');
    chat.scrollTop = chat.scrollHeight;
  };

  // Rotating the phone or opening the keyboard changes how much room is
  // left under the question, so the padding has to be recomputed or the
  // anchor drifts.
  window.addEventListener('resize', () => sizeTailPad());

  // A timestamp in a podcast summary goes to YouTube. Followed in place it
  // takes the whole app with it and loses the conversation, so every link
  // inside an answer leaves in its own tab.
  const outward = (root) => {
    if (!root) return;
    root.querySelectorAll('a[href]').forEach(a => {
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
    });
  };

  // Under every answer. Words, not only icons: the thumbs-up opened a form
  // for saying an answer was wrong, which nobody could have guessed.
  // Share is there only where the phone has somewhere to share to.
  const ACTIONS = `
            <button type="button" class="message-action-btn copy-btn">
              <i class="fa-regular fa-clipboard" aria-hidden="true"></i><span>Copy</span>
            </button>
            ${navigator.share ? `<button type="button" class="message-action-btn share-btn">
              <i class="fa-solid fa-share" aria-hidden="true"></i><span>Share</span>
            </button>` : ''}
            <button type="button" class="message-action-btn feedback-btn">
              <i class="fa-regular fa-flag" aria-hidden="true"></i><span>Was this right?</span>
            </button>`;

  // An answer with its citations written out again and any clause opened
  // among the words taken away. On screen "p. 8" is a button; in a text to
  // a committeeperson it has to say which book.
  const written = (shown) => {
    const root = shown.cloneNode(true);
    root.querySelectorAll('.note-text').forEach(n => n.remove());
    root.querySelectorAll('.notes').forEach(n => n.replaceWith(n.dataset.full));
    return root;
  };

  // An answer as a text message. textContent ran a table's cells together
  // down the page with nothing saying which hours were which, and that is
  // the part a member most wants to send somebody.
  const asText = (shown) => {
    const root = written(shown);
    const flat = (n) => n.textContent.replace(/\s+/g, ' ').trim();
    const out = [];
    const walk = (node) => {
      for (const n of node.children) {
        if (n.tagName === 'TABLE') {
          const heads = [...n.querySelectorAll('thead th')].map(flat);
          out.push([...n.querySelectorAll('tbody tr')].map(tr => {
            const [first, ...rest] = [...tr.children].map(flat);
            return `- ${first}: ` + rest.map((cell, i) =>
              // One value needs no label; two or more do.
              rest.length > 1 && heads[i + 1] ? `${heads[i + 1]} ${cell}` : cell)
              .join(', ');
          }).join('\n'));
        } else if (n.tagName === 'UL' || n.tagName === 'OL') {
          out.push([...n.children].map((li, i) =>
            `${n.tagName === 'OL' ? `${i + 1}.` : '-'} ${flat(li)}`).join('\n'));
        } else if (n.querySelector('table, ul, ol')) {
          walk(n);
        } else if (flat(n)) {
          out.push(flat(n));
        }
      }
    };
    walk(root);
    // No elements means the markdown library never loaded and this is
    // already plain text.
    return out.length ? out.join('\n\n') : root.textContent.trim();
  };

  // The question an answer belongs to: the member's message just above it.
  const questionFor = (msg) => {
    let prev = msg.previousElementSibling;
    while (prev && !prev.classList.contains('user')) {
      prev = prev.previousElementSibling;
    }
    return prev ? prev.querySelector('.message-text').textContent.trim() : '';
  };

  const toSend = (msg) => {
    const asked = questionFor(msg);
    const day = new Date().toLocaleDateString('en-US',
      { month: 'long', day: 'numeric', year: 'numeric' });
    return (asked ? `Question: ${asked}\n\n` : '')
      + asText(msg.querySelector('.message-text'))
      + `\n\nFrom Union Buddy (unionbuddy.app), ${day}`;
  };

  // One listener for every answer there will ever be. They used to be added
  // to the buttons each time a paragraph arrived, so an eight-paragraph
  // answer copied itself eight times on one tap.
  const handleAnswerAction = async (e) => {
    const btn = e.target.closest('.message-action-btn');
    const msg = btn && btn.closest('.message');
    if (!msg) return;

    if (btn.classList.contains('feedback-btn')) {
      openFeedbackModal({
        question: questionFor(msg),
        answer: written(msg.querySelector('.message-text')).textContent.trim()
      });
    } else if (btn.classList.contains('share-btn')) {
      try {
        await navigator.share({ text: toSend(msg) });
      } catch (err) {
        // Closing the share sheet lands here too, and is not a problem.
        if (err.name !== 'AbortError') showToast('Could not share that. Try Copy.');
      }
    } else {
      try {
        await navigator.clipboard.writeText(toSend(msg));
        showToast('Copied with the question and page numbers.');
      } catch (err) {
        showToast('Could not copy that.');
      }
    }
  };

  // Citations go through the markdown as single private-use characters
  // around a number, and come out as buttons. Matched before the markdown
  // is rendered, so nothing it does to the text can hide one.
  const markNotes = (text, notes) => notes.reduce((t, n, i) =>
    t.split(n.text).join(`\uE000${i}\uE001`), text);
  const placeNotes = (root, notes) => {
    if (!notes.length) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) {
      if (walker.currentNode.data.includes('\uE000')) nodes.push(walker.currentNode);
    }
    nodes.forEach(node => {
      const parts = node.data.split(/\uE000(\d+)\uE001/);
      node.replaceWith(...parts.map((part, i) => {
        if (i % 2 === 0) return part;
        const span = document.createElement('span');
        span.className = 'notes';
        span.dataset.full = notes[part].text;
        notes[part].notes.forEach(n => {
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'note';
          b.dataset.of = n.of.join(' ');
          b.dataset.page = (/\d+/.exec(n.label) || [''])[0];
          b.setAttribute('aria-expanded', 'false');
          b.setAttribute('aria-label',
            `${window.unionBooks.named(n.source)}, ${n.label}. Read the section`);
          b.append(window.unionBooks.cover(n.source), n.label);
          span.appendChild(b);
        });
        return span;
      }));
    });
  };

  // The clause opens under the sentence it backs up, so checking it does
  // not cost a member their place. One at a time, and a second tap shuts it.
  const handleNote = (e) => {
    const note = e.target.closest('.note');
    const msg = note && note.closest('.message');
    if (!msg) return;
    const wasOpen = note.getAttribute('aria-expanded') === 'true';
    msg.querySelectorAll('.note-text').forEach(n => n.remove());
    msg.querySelectorAll('.note').forEach(
      n => n.setAttribute('aria-expanded', 'false'));
    const [first] = note.dataset.of.split(' ');
    const box = [...msg.querySelectorAll('.source-detail')].find(
      d => d.dataset.of.split(' ').includes(first));
    if (wasOpen || !box) return;

    const panel = box.querySelector('.source-text').cloneNode(true);
    panel.classList.add('note-text');
    const title = document.createElement('div');
    title.className = 'note-title';
    title.append(window.unionBooks.tag(box.dataset.book), box.dataset.section);
    panel.prepend(title);
    window.unionBooks.paint(panel, box.dataset.book);
    const item = note.closest('li');
    if (item) item.appendChild(panel);
    else (note.closest('table') || note.closest('p') || note.parentNode).after(panel);
    note.setAttribute('aria-expanded', 'true');
    // Straight to the page that was cited, when the section starts earlier.
    const at = panel.querySelector(`[data-page="${note.dataset.page}"]`);
    if (at && at !== panel.querySelector('[data-page]')) {
      panel.scrollTop = at.offsetTop - panel.offsetTop - 8;
    }
  };

  const appendMessage = (sender, text, isStreaming = false,
                         extraClass = '', notes = []) => {
    if (!chat) return;
    
    // Remove welcome screen if present
    const welcomeScreen = document.querySelector('.welcome-screen');
    if (welcomeScreen) {
      chat.removeChild(welcomeScreen);
      chat.classList.remove('is-welcome');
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
      // The loading bubble is already on screen by the time the answer
      // starts, so the streaming path nearly always lands here rather
      // than building a message -- and only the build set the class.
      // That is why kind never reached the screen: it was handed to a
      // branch that does not run.
      if (msg && extraClass) msg.classList.add(extraClass);
      if (!msg) {
        msg = document.createElement('div');
        msg.className = `message ${sender}${extraClass ? ' ' + extraClass : ''}`;
        msg.dataset.id = messageId;
        msg.innerHTML = `
          <div class="message-content">
            <div class="message-text"></div>
          </div>
          <div class="message-actions">
            ${ACTIONS}
          </div>
          <div class="message-timestamp">
            ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </div>
        `;
        chat.appendChild(msg);
      }
      
      const content = msg.querySelector('.message-text');
      if (content) {
        // Every live answer comes through here. If the markdown library
        // failed to load — a dead CDN, plant wifi, a blocked script — the
        // old code logged and rendered nothing, so the member got an empty
        // bubble where the contract should be. Plain text beats silence.
        if (typeof marked !== 'undefined') {
          content.innerHTML = marked.parse(noTags(markNotes(text, notes)));
          placeNotes(content, notes);
          outward(content);
        } else {
          content.textContent = text;
        }
      }
    } else {
      msg = document.createElement('div');
      msg.className = `message ${sender}${extraClass ? ' ' + extraClass : ''}`;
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
              ${ACTIONS}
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
              ${ACTIONS}
            </div>
            <div class="message-timestamp">
              ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
            </div>
          `;
        }
        outward(msg);
      }
      chat.appendChild(msg);
    }

    if (sender === 'user') {
      // The question goes to the top and the answer fills in below it.
      anchorLatestQuestion();
    } else {
      // An answer arriving, or growing: keep the spacer honest so the
      // question stays put, but do not move the view. Chasing the text is
      // what made it jump.
      sizeTailPad();
    }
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

  // An answer that arrives after its conversation was left goes to that
  // conversation, not to the one now on screen.
  const keepFor = (id, response) => {
    const list = readChats();
    const left = list.find(c => c.id === id);
    if (!left) return;
    left.turns.push({ role: 'assistant', text: response });
    left.updated = Date.now();
    writeChats(list);
    renderRecentChats();
  };

  // Before the conversation on screen changes to another.
  const leaveChat = () => {
    saveCurrentChat();
    lastCitations = [];
    isGenerating = false;
    toggleSendButton(false);
  };

  // With nothing asked yet, "New conversation" would lead to where you are.
  const showNewChat = () => newChatButtons.forEach(
    b => { b.hidden = !turns.length; });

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

    // A restored chat has the words but not the excerpts behind them, and
    // the ones in hand belong to whatever was on screen before.
    leaveChat();
    currentConversationId = chatRecord.id;
    turns = (readChats().find(c => c.id === id) || chatRecord).turns.slice();
    showNewChat();
    chat.innerHTML = '';
    chatStarted = true;

    turns.forEach(t => appendMessage(t.role, t.text));
    // A chat being reopened is read from where it was left, not re-read
    // from the last question.
    scrollToEnd();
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
      const truck = ch.kind === 'truck';

      // Every channel entry leaves the site. There used to be a
      // 'podcast' kind that rendered a button and put a question in
      // the chat instead; the nav's "Plant updates" replaced it, and
      // the branch went with the entry rather than waiting around for
      // a second plant that might want one.
      const a = document.createElement('a');
      a.className = 'rail-item channel';
      a.href = ch.url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.innerHTML =
        (youtube ? '<i class="fa-brands fa-youtube"></i>'
         : truck ? '<i class="fa-solid fa-truck"></i>'
                 : '<i class="fa-solid fa-arrow-up-right-from-square"></i>') +
        '<span class="rail-title"></span><span class="rail-when"></span>';
      a.querySelector('.rail-title').textContent = ch.name;
      // A missing label means the name already says where it goes; "link"
      // would be noise, and it stole room from the name.
      a.querySelector('.rail-when').textContent =
        ch.label || (youtube ? 'YouTube' : '');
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
        ${ACTIONS}
      </div>
      <div class="message-timestamp">
        ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
      </div>
    `;
    chat.appendChild(msg);
    sizeTailPad();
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
  // Ids are "<book>-00042" and count through the book. Without them, by page.
  const inBookOrder = (parts) => [...parts].sort((a, b) =>
    (a.id && b.id ? a.id.localeCompare(b.id) : (a.page || 0) - (b.page || 0)));

  // Contract text, exactly as the book has it: textContent, never innerHTML.
  // A table comes from the index with its columns marked by pipes, so it is
  // drawn as one. Excerpts overlap by a paragraph, and `before` is the last
  // one's, so the overlap is not printed twice.
  const addClause = (body, text, before) => {
    const paras = text.split(/\n\s*\n/).map(t => t.trim()).filter(Boolean);
    let skip = 0;
    for (let n = Math.min(before.length, paras.length); n > 0; n -= 1) {
      if (before.slice(-n).join('\n\n') === paras.slice(0, n).join('\n\n')) {
        skip = n;
        break;
      }
    }
    paras.slice(skip).forEach(para => {
      const lines = para.split('\n');
      if (lines.length > 1 && lines.every(l => /^\s*\|.*\|\s*$/.test(l))) {
        const table = document.createElement('table');
        lines.filter(l => !/^[\s|:-]+$/.test(l)).forEach(l => {
          const tr = table.insertRow();
          l.trim().slice(1, -1).split('|').forEach(cell => {
            tr.insertCell().textContent = cell.trim();
          });
        });
        body.appendChild(table);
        return;
      }
      const p = document.createElement('p');
      p.textContent = para;
      body.appendChild(p);
    });
    return paras;
  };

  const renderCitations = (citations) => {
    if (!Array.isArray(citations) || !citations.length) return;
    const content = document.querySelector('.message.assistant:last-child .message-content');
    if (!content || content.querySelector('.sources')) return;

    // Only what the answer cites. The rest was read and not used, and
    // listed as a source it looked like Jury Duty had something to say
    // about vacation. An answer that cites nothing we recognise still shows
    // what was read, under a label that does not call it a source.
    const cited = citations.filter(c => c && c.cited);
    const list = cited.length ? cited : citations;

    // One entry per section, holding every piece of it the answer had. A
    // long section is several excerpts, and opening whichever one the
    // search met first showed page 104 to a member sent to page 102.
    const items = new Map();
    list.forEach(c => {
      const section = (c && c.label)
        || ((c && c.citation) || '').split('>').pop().trim();
      if (!section) return;
      // By book as well: two books can each have a "Section 3. Eligibility".
      const key = (c.source || '') + '|' + section;
      if (!items.has(key)) {
        items.set(key, { section: section, book: c.source || '', parts: [] });
      }
      items.get(key).parts.push(c);
    });
    if (!items.size) return;

    // Shut, and one line, because the answer has already named every section
    // and page in its footnotes. What this adds is the words themselves, for
    // the member who wants to read them.
    const wrap = document.createElement('details');
    wrap.className = 'sources';
    const open = document.createElement('summary');
    open.className = 'sources-open';
    const covers = document.createElement('span');
    covers.className = 'sources-covers';
    covers.setAttribute('aria-hidden', 'true');
    new Set([...items.values()].map(it => it.book)).forEach(book => {
      if (book) covers.appendChild(window.unionBooks.cover(book));
    });
    const label = document.createElement('span');
    label.className = 'sources-label';
    label.textContent = !cited.length ? 'See what I looked at'
      : items.size === 1 ? 'Read the section'
        : `Read the ${Math.min(items.size, 8)} sections`;
    open.append(covers, label);
    wrap.appendChild(open);

    // Under the book each came from, in the book's own colour. A section
    // number means nothing until you know which book to open.
    const shelves = new Map();
    const shelfFor = (book) => {
      if (!shelves.has(book)) {
        const group = document.createElement('div');
        group.className = 'source-group';
        if (book) {
          group.appendChild(window.unionBooks.tag(book));
          window.unionBooks.paint(group, book);
        }
        wrap.appendChild(group);
        shelves.set(book, group);
      }
      return shelves.get(book);
    };
    // Up to eight: a cross-referenced section is appended after the five
    // the search returned, and those are exactly the ones a member could
    // not have found on their own. Cutting the list at four hid them.
    [...items.values()].slice(0, 8).forEach(it => {
      const parts = inBookOrder(it.parts);
      const pages = parts.map(p => p.page).filter(Boolean);
      const first = Math.min(...pages);
      const last = Math.max(...pages);
      const title = it.section + (!pages.length ? ''
        : ` \u00b7 p.${first}${last > first ? `\u2013${last}` : ''}`);
      if (!parts.some(p => p.text)) {
        const chip = document.createElement('span');
        chip.className = 'source';
        chip.textContent = title;
        shelfFor(it.book).appendChild(chip);
        return;
      }
      // Plain <details>, so it reads correctly to a screen reader.
      const box = document.createElement('details');
      box.className = 'source-detail';
      // What a page number in the answer finds this by.
      box.dataset.of = parts.map(p => citations.indexOf(p)).join(' ');
      box.dataset.book = it.book;
      box.dataset.section = it.section;
      box.open = items.size === 1;   // one tap, when there is only one to read
      const sum = document.createElement('summary');
      sum.className = 'source';
      sum.textContent = title;
      const body = document.createElement('div');
      body.className = 'source-text';
      let page = null;
      let before = [];
      parts.forEach(p => {
        if (p.page && p.page !== page) {
          const at = document.createElement('div');
          at.className = 'source-book';
          at.textContent = `Page ${p.page}`;
          at.dataset.page = p.page;
          body.appendChild(at);
          page = p.page;
        }
        before = addClause(body, p.text || '', before);
        if (p.cut) {
          const more = document.createElement('p');
          more.className = 'source-cut';
          more.textContent = 'There is more on this page in the book.';
          body.appendChild(more);
        }
      });
      box.append(sum, body);
      shelfFor(it.book).appendChild(box);
    });
    content.appendChild(wrap);
  };

  // kind is what the server calls the answer. A food truck schedule and a
  // podcast summary are plant information: true when posted, uncited, and
  // not the contract. The gold rule and the label say so, so a member
  // never mistakes one for a clause. Anything else renders as usual.
  const classFor = (kind) => (kind === 'plant_info' ? 'plant-info' : '');

  const simulateStreamingResponse = async (response, citations, kind,
                                           notes = [],
                                           id = currentConversationId) => {
    const left = () => currentConversationId !== id;
    if (left()) return keepFor(id, response);
    isGenerating = true;
    toggleSendButton(isGenerating);

    const extra = classFor(kind);

    // Start with empty message
    appendMessage('assistant', '', true, extra);
    const live = document.querySelector('.message.assistant:last-child');
    if (live) live.classList.add('streaming');
    
    // Limit streaming by paragraphs for better performance and user experience
    const paragraphs = response.split('\n\n');
    
    // Stream paragraphs
    for (let i = 0; i < paragraphs.length; i++) {
      if (!isGenerating || left()) break; // Allow stopping generation
      
      const paragraph = paragraphs.slice(0, i + 1).join('\n\n');
      appendMessage('assistant', paragraph, true, extra, notes);
      
      // Random delay between paragraphs
      await new Promise(resolve => setTimeout(resolve, 300 + Math.random() * 500));
    }
    
    if (left()) return keepFor(id, response);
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
    
    const id = currentConversationId;
    const reply = (said, citations, kind, notes) =>
      simulateStreamingResponse(said, citations, kind, notes, id);
    appendMessage('user', text);
    turns.push({ role: 'user', text: text });
    showNewChat();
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
          'Accept': 'application/json',
          ...window.UnionBuddyCount?.headers()
        },
        body: JSON.stringify({
          query: text,
          conversationId: currentConversationId,
          plantLocation: userPlant,
          language: currentLanguage,
          // Without this every question was answered in isolation, so
          // "can you simplify this?" went off and searched for the word
          // "formula" and came back about life insurance. Drop the last
          // entry: this question was pushed onto `turns` a few lines above
          // and the server already has it as `query`.
          history: turns.slice(0, -1).slice(-HISTORY_TURNS),
          // The excerpts behind the previous answer. If this turn is asking
          // to reword that answer rather than asking the contract something
          // new, the server works from these instead of searching again --
          // searching again is what sent a profit sharing follow-up off to
          // fertility benefits.
          context: lastCitations
        })
      });
      
      // The server explains itself — "too many questions at once", "that
      // question is too long" — and the old code threw that away and told
      // every member it was a network problem. Say what actually happened.
      if (!res.ok) {
        let said = '';
        try { said = (await res.json()).error || ''; } catch (e) { /* not JSON */ }
        console.error(`API error: ${res.status} ${res.statusText} ${said}`);
        reply(said || (
          res.status >= 500
            ? 'The contract database had a problem answering that. Try again in a minute.'
            : `That request was refused (${res.status}). Try rewording the question.`
        ));
        return;
      }
      
      const data = await res.json();
      console.log('API response received');
      
      if (data && data.answer) {
        // Kept so the next turn can hand them back if it only asks to
        // reword this answer. Replaced every turn, never accumulated.
        if (id === currentConversationId) {
          lastCitations = Array.isArray(data.citations) ? data.citations : [];
        }
        window.UnionBuddyCount?.event('question_answered');
        reply(data.answer, data.citations, data.kind,
          Array.isArray(data.footnotes) ? data.footnotes : []);
      } else {
        console.warn('No answer in API response, using fallback response');
        const fallbackResponse = "I apologize, but I couldn't retrieve information from the contract database. Please try again later or contact your union representative for immediate assistance.";
        reply(fallbackResponse);
      }
      
    } catch (err) {
      // Only a genuine transport failure reaches here now, so the message
      // can say that and mean it.
      console.error('Could not reach the backend:', err);
      reply(
        "Couldn't reach Union Buddy just now \u2014 that's usually the " +
        "connection rather than the contract. Try again in a minute."
      );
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
    newChatButtons.forEach(button => {
      button.addEventListener('click', () => {
        leaveChat();
        turns = [];
        currentConversationId = Date.now().toString();
        showNewChat();

        // Create welcome screen
        createWelcomeScreen();
        chatStarted = false;
        renderRecentChats();
        
        // Close sidebar on mobile
        if (window.innerWidth <= 768) {
          closeSidebar();
        }
      });
    });
    
    if (chat) chat.addEventListener('click', handleAnswerAction);
    if (chat) chat.addEventListener('click', handleNote);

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
      copyPlantList(document.getElementById('plant-now'));
      showPlant();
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
        if (feedbackModal && feedbackModal.classList.contains('active')) {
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
