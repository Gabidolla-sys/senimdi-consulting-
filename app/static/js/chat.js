const chatForm = document.querySelector('#chat-form');
const chatInput = document.querySelector('#chat-input');
const messages = document.querySelector('#messages');
const backButton = document.querySelector('#chat-back');
const sessionKey = 'senimdi_session';
let sessionId = sessionStorage.getItem(sessionKey);
let messagePending = false;
let intakeActive = false;
let canGoBack = false;
if (!sessionId) {
  sessionId = crypto.randomUUID();
  sessionStorage.setItem(sessionKey, sessionId);
}

function addMessage(text, role) {
  const row = document.createElement('div');
  row.className = `message ${role}`;
  const bubble = document.createElement('span');
  bubble.textContent = text;
  const time = document.createElement('time');
  time.textContent = 'Сейчас';
  row.append(bubble, time);
  messages.append(row);
  messages.scrollTop = messages.scrollHeight;
}

function updateIntakeControls(data) {
  intakeActive = data.application_active;
  canGoBack = data.can_go_back;
  backButton.hidden = !intakeActive;
  backButton.disabled = !canGoBack || messagePending;
  backButton.title = data.can_go_back ? 'Вернуться к предыдущему вопросу' : 'Вы на первом вопросе анкеты';
}

async function sendMessage(text) {
  if (!text.trim() || messagePending) return;
  document.querySelector('.quick-actions')?.remove();
  addMessage(text, 'user');
  chatInput.value = '';
  chatInput.disabled = true;
  messagePending = true;
  backButton.disabled = true;
  try {
    const response = await fetch('/api/chat/message', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, message: text })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Не удалось отправить сообщение');
    addMessage(data.reply, 'bot');
    updateIntakeControls(data);
  } catch {
    addMessage('Не удалось отправить сообщение. Попробуйте ещё раз чуть позже.', 'bot');
  } finally {
    messagePending = false;
    chatInput.disabled = false;
    backButton.disabled = !intakeActive || !canGoBack;
    chatInput.focus();
  }
}

async function goToPreviousQuestion() {
  if (messagePending || backButton.hidden || backButton.disabled) return;
  messagePending = true;
  backButton.disabled = true;
  chatInput.disabled = true;
  try {
    const response = await fetch('/api/chat/back', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Не удалось вернуться к предыдущему вопросу');
    addMessage(data.reply, 'bot');
    updateIntakeControls(data);
  } catch {
    addMessage('Не удалось вернуться к предыдущему вопросу. Попробуйте ещё раз.', 'bot');
    backButton.disabled = false;
  } finally {
    messagePending = false;
    chatInput.disabled = false;
    backButton.disabled = !intakeActive || !canGoBack;
    chatInput.focus();
  }
}

chatForm.addEventListener('submit', event => {
  event.preventDefault();
  sendMessage(chatInput.value);
});
backButton.addEventListener('click', goToPreviousQuestion);
document.querySelectorAll('.quick-actions button').forEach(button => {
  button.addEventListener('click', () => sendMessage(button.dataset.message));
});
