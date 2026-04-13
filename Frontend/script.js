const chatBox    = document.getElementById('chatBox');
const input      = document.getElementById('userInput');
const sendBtn    = document.getElementById('sendBtn');
const emptyState = document.getElementById('emptyState');

const FLASK_URL = 'http://127.0.0.1:5000/chat';

// ── Session persistence ───────────────────────────────────────────────────────
let currentSessionId = localStorage.getItem('session_id') || null;


// ── Helpers ───────────────────────────────────────────────────────────────────
function getTime() {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// Renders markdown bold + newlines + clickable URLs
function renderContent(text) {
  return text
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\n/g, '<br>')
    .replace(
      /(https?:\/\/[^\s<"]+)/g,
      (url) => {
        const label = url.includes('google.com/maps')
          ? '🗺️ Open in Google Maps'
          : url;
        return `<a href="${url}" target="_blank" rel="noopener noreferrer" class="chat-link">${label}</a>`;
      }
    );
}


// ── Message rendering ─────────────────────────────────────────────────────────
function appendMessage(text, from, tag) {
  if (emptyState) emptyState.style.display = 'none';

  const row = document.createElement('div');
  row.className = `msg-row ${from}`;

  const av = document.createElement('div');
  av.className = 'msg-avatar';
  av.textContent = from === 'bot' ? '🤖' : '👤';

  const wrap = document.createElement('div');

  if (tag) {
    const badge = document.createElement('div');
    badge.className = 'tag';
    badge.textContent = '# ' + tag;
    wrap.appendChild(badge);
  }

  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  bubble.innerHTML = renderContent(text);
  wrap.appendChild(bubble);

  const ts = document.createElement('div');
  ts.className = 'timestamp';
  ts.textContent = getTime();
  wrap.appendChild(ts);

  row.appendChild(av);
  row.appendChild(wrap);
  chatBox.appendChild(row);
  chatBox.scrollTop = chatBox.scrollHeight;
}

function showTyping() {
  const row = document.createElement('div');
  row.className = 'msg-row bot';
  row.id = 'typingRow';

  const av = document.createElement('div');
  av.className = 'msg-avatar';
  av.textContent = '🤖';

  const bubble = document.createElement('div');
  bubble.className = 'typing-bubble';
  bubble.innerHTML = '<div class="dot"></div><div class="dot"></div><div class="dot"></div>';

  row.appendChild(av);
  row.appendChild(bubble);
  chatBox.appendChild(row);
  chatBox.scrollTop = chatBox.scrollHeight;
}

function removeTyping() {
  const t = document.getElementById('typingRow');
  if (t) t.remove();
}


// ── Core send logic ───────────────────────────────────────────────────────────
async function sendMessage() {
  const text = input.value.trim();
  if (!text) return;

  input.value = '';
  sendBtn.disabled = true;

  appendMessage(text, 'user');
  showTyping();

  try {
    const res = await fetch(FLASK_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message:    text,
        model:      selectedModel,
        session_id: currentSessionId,   // null on first message → Flask mints a new one
      }),
    });

    if (!res.ok) throw new Error(`Server error: ${res.status}`);

    const data = await res.json();

    // ── Persist the session_id returned by Flask ──────────────────────────────
    if (data.session_id) {
      currentSessionId = data.session_id;
      localStorage.setItem('session_id', currentSessionId);
    }

    removeTyping();
    appendMessage(data.reply, 'bot', data.tag || null);

  } catch (err) {
    removeTyping();
    appendMessage(`⚠️ Could not reach the server.\n\`${err.message}\``, 'bot', 'error');
  } finally {
    sendBtn.disabled = false;
    input.focus();
  }
}


// ── Chip / emoji / misc UI ────────────────────────────────────────────────────
function sendChip(el) {
  input.value = el.textContent
    .replace(/^[^ ]+ /, '')
    .replace(/^[\u{1F300}-\u{1FFFF} ]+/u, '')
    .trim();
  sendMessage();
}

function clearChat() {
  chatBox.innerHTML = '';
  chatBox.appendChild(emptyState);
  emptyState.style.display = '';

  // Reset session so the next message starts a fresh conversation
  currentSessionId = null;
  localStorage.removeItem('session_id');

  // Optionally tell Flask to clear server-side history too
  // (fire-and-forget — UI doesn't need to wait)
  const sid = localStorage.getItem('session_id');
  if (sid) {
    fetch('http://127.0.0.1:5000/session', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sid }),
    }).catch(() => {});
  }
}


// ── Emoji picker ──────────────────────────────────────────────────────────────
const emojis = ['😊','😂','🔥','💡','✅','⚠️','📅','💊','🎯','⏰','📋','🏋'];
let emojiOpen = false, emojiPanel;

function toggleEmoji() {
  if (emojiOpen) {
    emojiPanel && emojiPanel.remove();
    emojiOpen = false;
    return;
  }
  emojiOpen = true;
  emojiPanel = document.createElement('div');
  Object.assign(emojiPanel.style, {
    position:     'absolute',
    bottom:       '80px',
    left:         '16px',
    background:   'rgba(13,16,37,0.98)',
    border:       '1px solid rgba(0,245,212,0.2)',
    borderRadius: '14px',
    padding:      '10px',
    display:      'flex',
    flexWrap:     'wrap',
    gap:          '6px',
    width:        '200px',
    zIndex:       '100',
    boxShadow:    '0 10px 30px rgba(0,0,0,0.5)',
    animation:    'popIn 0.2s cubic-bezier(0.16,1,0.3,1)',
  });
  emojis.forEach(e => {
    const btn = document.createElement('button');
    btn.textContent = e;
    btn.title = e;
    Object.assign(btn.style, {
      background:   'none',
      border:       'none',
      fontSize:     '20px',
      cursor:       'pointer',
      borderRadius: '8px',
      padding:      '4px',
      transition:   'background 0.15s',
    });
    btn.onmouseenter = () => btn.style.background = 'rgba(0,245,212,0.1)';
    btn.onmouseleave = () => btn.style.background = 'none';
    btn.onclick = () => {
      input.value += e;
      emojiPanel.remove();
      emojiOpen = false;
      input.focus();
    };
    emojiPanel.appendChild(btn);
  });
  document.querySelector('.chat-shell').appendChild(emojiPanel);
}

document.addEventListener('click', e => {
  if (emojiOpen && emojiPanel && !emojiPanel.contains(e.target) && !e.target.closest('.emoji-btn')) {
    emojiPanel.remove();
    emojiOpen = false;
  }
});


// ── Model selector ────────────────────────────────────────────────────────────
let selectedModel = localStorage.getItem('model') || 'openrouter/free';

function changeModel(model) {
  selectedModel = model;
  localStorage.setItem('model', model);
  const label = model.split('/')[1].split(':')[0];
  document.getElementById('statusText').innerText = `online · ${label}`;
}

// Apply persisted model label on page load
(function initModelLabel() {
  const label = selectedModel.split('/')[1].split(':')[0];
  const el = document.getElementById('statusText');
  if (el) el.innerText = `online · ${label}`;
})();