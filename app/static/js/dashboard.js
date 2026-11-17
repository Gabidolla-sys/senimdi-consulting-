const labels = {
  NEW: 'Новая', IN_PROGRESS: 'В работе', WAITING_FOR_CUSTOMER: 'Ожидает клиента',
  COMPLETED: 'Завершена', REJECTED: 'Отклонена', HIGH_PRIORITY: 'Высокий',
  MEDIUM_PRIORITY: 'Средний', NEEDS_REVIEW: 'Проверить', OVERDUE: 'Просрочена',
  LOW: 'Низкий', MEDIUM: 'Средний', HIGH: 'Высокий', CUSTOM: 'Напоминание',
  BEFORE_DUE: 'За 30 минут', DUE: 'Срок наступил'
};
const passwordKey = 'senimdi_manager_password';
let managerPassword = sessionStorage.getItem(passwordKey) || '';
let loginInProgress = false;
let noteInProgress = false;
let taskSaveInProgress = false;
let taskReturnContext = null;
const loginPanel = document.querySelector('#login-panel');
const crm = document.querySelector('#crm');
const detailsDialog = document.querySelector('#details');

function showCrm() {
  loginPanel.hidden = true;
  crm.hidden = false;
  loadAll();
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: 'same-origin',
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Manager-Password': managerPassword,
      ...options.headers
    }
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) throw new Error(data.detail || 'Неверный пароль или доступ закрыт.');
  if (!response.ok) throw new Error(data.detail || 'Не удалось загрузить данные. Повторите попытку.');
  return data;
}

async function authenticate(password) {
  const response = await fetch('/api/dashboard/auth', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password })
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.authenticated) {
    throw new Error(data.detail || 'Не удалось войти. Проверьте пароль и попробуйте ещё раз.');
  }
}

async function loadAll() {
  try {
    const [stats, leads] = await Promise.all([api('/api/dashboard/stats'), getFiltered()]);
    document.querySelector('#stat-total').textContent = stats.total_leads;
    document.querySelector('#stat-new').textContent = stats.new_leads;
    document.querySelector('#stat-waiting').textContent = stats.waiting_for_response;
    document.querySelector('#stat-progress').textContent = stats.in_progress;
    render(leads);
  } catch (error) {
    managerPassword = '';
    sessionStorage.removeItem(passwordKey);
    loginPanel.hidden = false;
    crm.hidden = true;
    document.querySelector('#login-error').textContent = error.message;
  }
}

async function getFiltered() {
  const params = new URLSearchParams();
  const search = document.querySelector('#search').value;
  const status = document.querySelector('#status-filter').value;
  const priority = document.querySelector('#priority-filter').value;
  if (search) params.set('search', search);
  if (status) params.set('status', status);
  if (priority) params.set('priority', priority);
  return api('/api/leads?' + params);
}

async function loadClients() {
  const search = document.querySelector('#client-search').value.trim();
  const params = new URLSearchParams();
  if (search) params.set('search', search);
  try {
    const clients = await api('/api/clients?' + params);
    renderClients(clients);
  } catch (error) {
    document.querySelector('#client-rows').replaceChildren();
    document.querySelector('#client-empty').hidden = false;
    document.querySelector('#client-empty').textContent = error.message;
  }
}

async function loadTasks() {
  const params = new URLSearchParams();
  const status = document.querySelector('#task-status-filter').value;
  const priority = document.querySelector('#task-priority-filter').value;
  const manager = document.querySelector('#task-manager-filter').value;
  if (status) params.set('status', status);
  if (priority) params.set('priority', priority);
  if (manager) params.set('manager', manager);
  try {
    const [stats, tasks, managers] = await Promise.all([
      api('/api/tasks/stats'), api('/api/tasks?' + params), api('/api/tasks/managers')
    ]);
    document.querySelector('#task-stat-total').textContent = stats.total;
    document.querySelector('#task-stat-today').textContent = stats.due_today;
    document.querySelector('#task-stat-overdue').textContent = stats.overdue;
    document.querySelector('#task-stat-completed').textContent = stats.completed;
    const managerSelect = document.querySelector('#task-manager-filter');
    const selectedManager = managerSelect.value;
    managerSelect.innerHTML = '<option value="">Все менеджеры</option>' + managers.map(name => `<option value="${escapeAttr(name)}">${escapeHtml(name)}</option>`).join('');
    if (managers.includes(selectedManager)) managerSelect.value = selectedManager;
    renderTasks(tasks);
  } catch (error) {
    document.querySelector('#task-rows').replaceChildren();
    document.querySelector('#task-empty').hidden = false;
    document.querySelector('#task-empty').textContent = error.message;
  }
}

function setView(view, updateHash = true) {
  const clientsView = view === 'clients';
  const tasksView = view === 'tasks';
  document.querySelector('#leads-view').hidden = clientsView || tasksView;
  document.querySelector('#clients-view').hidden = !clientsView;
  document.querySelector('#tasks-view').hidden = !tasksView;
  document.querySelector('#page-title').textContent = clientsView ? 'База клиентов' : tasksView ? 'Задачи менеджеров' : 'Заявки клиентов';
  document.querySelector('#page-crumb').textContent = clientsView ? 'Клиенты' : tasksView ? 'Задачи' : 'Заявки';
  document.querySelectorAll('.sidebar .nav[data-view]').forEach(link => {
    link.classList.toggle('active', link.dataset.view === view);
  });
  if (updateHash) history.replaceState(null, '', clientsView ? '#clients' : tasksView ? '#tasks' : '#leads');
  if (clientsView && !crm.hidden) loadClients();
  if (tasksView && !crm.hidden) loadTasks();
}

function fmt(amount) {
  return new Intl.NumberFormat('ru-RU').format(amount) + ' ₸';
}

function escapeHtml(value) {
  const div = document.createElement('div');
  div.textContent = value ?? '';
  return div.innerHTML;
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function render(rows) {
  const body = document.querySelector('#lead-rows');
  body.replaceChildren();
  document.querySelector('#empty').hidden = rows.length > 0;
  for (const lead of rows) {
    const row = document.createElement('tr');
    row.innerHTML = `<td><span class="customer">${escapeHtml(lead.full_name)}<small>${escapeHtml(lead.phone)}</small></span></td><td>${escapeHtml(lead.business_type)}</td><td>${fmt(lead.requested_amount)}</td><td>${escapeHtml(lead.city)}</td><td><span class="pill p-${lead.priority}">${labels[lead.priority] || lead.priority}</span></td><td><span class="pill s-${lead.status}">${labels[lead.status] || lead.status}</span></td><td>${new Date(lead.created_at).toLocaleDateString('ru-RU')}</td>`;
    row.addEventListener('click', () => showDetails(lead.id));
    body.append(row);
  }
}

function renderClients(clients) {
  const body = document.querySelector('#client-rows');
  body.replaceChildren();
  document.querySelector('#client-empty').hidden = clients.length > 0;
  for (const client of clients) {
    const row = document.createElement('tr');
    row.innerHTML = `<td><span class="customer">${escapeHtml(client.full_name)}<small>ID ${client.id}</small></span></td><td>${client.phone ? `<a class="client-phone" href="tel:${escapeAttr(client.phone)}">${escapeHtml(client.phone)}</a>` : '—'}</td><td>${escapeHtml(client.city || '—')}</td><td>${escapeHtml(client.business_type || '—')}</td><td>${client.request_count}</td><td>${new Date(client.last_contact_at).toLocaleDateString('ru-RU')}</td><td><button class="view-client" type="button">Карточка</button></td>`;
    row.addEventListener('click', event => {
      if (event.target.closest('a')) return;
      showClientDetails(client.id);
    });
    body.append(row);
  }
}

function renderTasks(tasks) {
  const body = document.querySelector('#task-rows');
  body.replaceChildren();
  document.querySelector('#task-empty').hidden = tasks.length > 0;
  for (const task of tasks) {
    const row = document.createElement('tr');
    const statuses = [['NEW', 'Новая'], ['IN_PROGRESS', 'В работе'], ['COMPLETED', 'Выполнена']]
      .map(([value, label]) => `<option value="${value}" ${task.status === value ? 'selected' : ''}>${label}</option>`).join('');
    const linked = [task.client_id ? `${escapeHtml(task.client_name || 'Клиент')} #${task.client_id}` : '', task.lead_id ? `Заявка #${task.lead_id}${task.lead_name ? ` · ${escapeHtml(task.lead_name)}` : ''}` : ''].filter(Boolean).join(' · ') || '—';
    row.innerHTML = `<td>#${task.id}</td><td><button class="task-title-link" type="button">${escapeHtml(task.title)}</button><small class="task-description">${escapeHtml(task.description || '')}</small></td><td>${escapeHtml(linked)}</td><td>${escapeHtml(task.assigned_manager || '—')}</td><td>${new Date(task.created_at).toLocaleString('ru-RU')}</td><td>${new Date(task.due_at).toLocaleString('ru-RU')}</td><td>${task.remind_at ? new Date(task.remind_at).toLocaleString('ru-RU') : '—'}</td><td><span class="pill priority-${task.priority.toLowerCase()}">${labels[task.priority] || task.priority}</span></td><td><select class="task-status-select" aria-label="Статус задачи">${task.status === 'OVERDUE' ? '<option value="OVERDUE" selected disabled>Просрочена</option>' : ''}${statuses}</select></td>`;
    row.querySelector('.task-title-link').addEventListener('click', () => showTaskDetails(task.id));
    row.querySelector('.task-status-select').addEventListener('change', event => updateTask(task.id, { status: event.target.value }));
    body.append(row);
  }
}

function renderNotes(notes) {
  if (!notes.length) return '<p class="muted" data-empty-notes>Заметок пока нет.</p>';
  return notes.map(note => `<article class="note"><div><b>${escapeHtml(note.author)}</b><time>${new Date(note.created_at).toLocaleString('ru-RU')}</time></div><p>${escapeHtml(note.content)}</p></article>`).join('');
}

function noteMarkup(note) {
  return `<article class="note"><div><b>${escapeHtml(note.author)}</b><time>${new Date(note.created_at).toLocaleString('ru-RU')}</time></div><p>${escapeHtml(note.content)}</p></article>`;
}

function detailMarkup(lead) {
  const fields = [
    ['Тип бизнеса', lead.business_type], ['Город', lead.city], ['Стаж бизнеса', lead.business_age],
    ['Сумма', fmt(lead.requested_amount)], ['Цель', lead.purpose],
    ['Приоритет', labels[lead.priority] || lead.priority], ['Дополнительно', lead.comments || '—'],
    ['Заявка', `#${lead.id}`], ['Создана', new Date(lead.created_at).toLocaleString('ru-RU')]
  ];
  const statuses = Object.entries(labels)
    .filter(([key]) => ['NEW', 'IN_PROGRESS', 'WAITING_FOR_CUSTOMER', 'COMPLETED', 'REJECTED'].includes(key))
    .map(([key, label]) => `<option value="${key}" ${key === lead.status ? 'selected' : ''}>${label}</option>`).join('');
  const transcript = lead.messages.length
    ? lead.messages.map(message => `<div class="transcript ${message.role === 'user' ? 'from-client' : 'from-bot'}"><small>${message.role === 'user' ? 'Клиент' : 'AI-помощник'} · ${new Date(message.created_at).toLocaleString('ru-RU')}</small><p>${escapeHtml(message.content)}</p></div>`).join('')
    : '<p class="muted">История переписки для этой заявки отсутствует.</p>';

  return `<h2 class="detail-title">${escapeHtml(lead.full_name)}</h2>
    <a class="phone-action" href="tel:${escapeAttr(lead.phone)}">☎ Позвонить: ${escapeHtml(lead.phone)}</a>
    <div class="detail-grid">${fields.map(([label, value]) => `<div><span>${label}</span><b>${escapeHtml(value)}</b></div>`).join('')}</div>
    <div class="detail-controls">
      <label>Статус<select id="detail-status" class="detail-status">${statuses}</select></label>
      <label>Ответственный менеджер<input id="detail-manager" class="detail-status" maxlength="160" value="${escapeAttr(lead.assigned_manager || '')}" placeholder="Имя менеджера"></label>
    </div>
    <section class="detail-section"><h3>Переписка с помощником</h3><div class="conversation">${transcript}</div></section>
    <section class="detail-section"><div class="section-heading"><h3>Задачи по заявке</h3><button id="create-task-from-lead" class="view-client" type="button">＋ Создать задачу</button></div><div id="lead-task-list"><p class="muted">Загрузка задач…</p></div></section>
    <section class="detail-section"><h3>Внутренние заметки</h3>
      <div id="notes-list">${renderNotes(lead.notes)}</div>
      <form id="note-form" class="note-form">
        <input id="note-author" maxlength="160" placeholder="Ваше имя" required>
        <textarea id="note-content" maxlength="4000" placeholder="Добавить заметку…" required></textarea>
        <div id="note-error" class="error" role="alert"></div>
        <button type="submit">Сохранить заметку</button>
      </form>
    </section>`;
}

async function showDetails(id) {
  try {
    const lead = await api('/api/leads/' + id);
    const root = document.querySelector('#detail-content');
    root.innerHTML = detailMarkup(lead);
    root.querySelector('#detail-status').addEventListener('change', event => saveLeadField(id, { status: event.target.value }));
    root.querySelector('#detail-manager').addEventListener('change', event => saveLeadField(id, { assigned_manager: event.target.value.trim() || null }));
    root.querySelector('#note-form').addEventListener('submit', event => saveNote(event, id));
    root.querySelector('#create-task-from-lead').addEventListener('click', () => openTaskForm({ clientId: lead.client_id, leadId: lead.id, source: 'lead' }));
    if (!detailsDialog.open) detailsDialog.showModal();
    loadTasksForLead(id);
  } catch (error) {
    window.alert(error.message);
  }
}

function clientDetailMarkup(client) {
  const requestCards = client.leads.map(lead => `<article class="client-request">
    <div class="request-top"><b>Заявка #${lead.id}</b><span class="pill s-${lead.status}">${labels[lead.status] || lead.status}</span></div>
    <div class="request-meta"><span>${fmt(lead.requested_amount)}</span><span>${escapeHtml(lead.city)}</span><time>${new Date(lead.created_at).toLocaleString('ru-RU')}</time></div>
    <p>${escapeHtml(lead.purpose || 'Цель не указана')}</p>
    <button class="open-lead" type="button" data-lead-id="${lead.id}">Открыть заявку и заметки</button>
  </article>`).join('');
  const interactions = client.leads.flatMap(lead => [
    ...lead.messages.map(message => ({
      kind: message.role === 'user' ? 'Сообщение клиента' : 'Ответ помощника',
      content: message.content, created_at: message.created_at, lead_id: lead.id, author: ''
    })),
    ...lead.notes.map(note => ({
      kind: 'Внутренняя заметка', content: note.content, created_at: note.created_at,
      lead_id: lead.id, author: note.author
    }))
  ]).sort((a, b) => new Date(a.created_at) - new Date(b.created_at));
  const history = interactions.length
    ? interactions.map(item => `<article class="client-interaction"><div><b>${item.kind}${item.author ? ` · ${escapeHtml(item.author)}` : ''}</b><time>${new Date(item.created_at).toLocaleString('ru-RU')}</time></div><small>Заявка #${item.lead_id}</small><p>${escapeHtml(item.content)}</p></article>`).join('')
    : '<p class="muted">История взаимодействий пока отсутствует.</p>';
  const tasks = client.tasks.map(task => `<article class="client-request"><div class="request-top"><b>${escapeHtml(task.title)}</b><span class="pill task-${task.status.toLowerCase()}">${labels[task.status] || task.status}</span></div><div class="request-meta"><span>${labels[task.priority] || task.priority}</span><span>${escapeHtml(task.assigned_manager || 'Без ответственного')}</span><time>${new Date(task.due_at).toLocaleString('ru-RU')}</time></div><button class="open-task" type="button" data-task-id="${task.id}">Открыть задачу</button></article>`).join('');
  return `<h2 class="detail-title">${escapeHtml(client.full_name)}</h2>
    ${client.phone ? `<a class="phone-action" href="tel:${escapeAttr(client.phone)}">☎ Позвонить: ${escapeHtml(client.phone)}</a>` : '<p class="muted">Телефон не указан</p>'}
    <div class="client-facts"><div><span>ID клиента</span><b>${client.id}</b></div><div><span>Город</span><b>${escapeHtml(client.city || '—')}</b></div><div><span>Тип бизнеса</span><b>${escapeHtml(client.business_type || '—')}</b></div><div><span>Количество заявок</span><b>${client.request_count}</b></div><div><span>Первое обращение</span><b>${new Date(client.first_contact_at).toLocaleString('ru-RU')}</b></div><div><span>Последнее обращение</span><b>${new Date(client.last_contact_at).toLocaleString('ru-RU')}</b></div></div>
    <section class="detail-section"><div class="section-heading"><h3>Задачи клиента</h3><button id="create-task-from-client" class="view-client" type="button">＋ Создать задачу</button></div><div class="client-requests">${tasks || '<p class="muted">Задач пока нет.</p>'}</div></section>
    <section class="detail-section"><h3>Заявки клиента</h3><div class="client-requests">${requestCards || '<p class="muted">Заявок пока нет.</p>'}</div></section>
    <section class="detail-section"><h3>История взаимодействия</h3><div class="client-history">${history}</div></section>`;
}

async function showClientDetails(id) {
  try {
    const client = await api('/api/clients/' + id);
    const root = document.querySelector('#detail-content');
    root.innerHTML = clientDetailMarkup(client);
    root.querySelector('#create-task-from-client').addEventListener('click', () => openTaskForm({ clientId: client.id, source: 'client' }));
    root.querySelectorAll('.open-task').forEach(button => button.addEventListener('click', () => showTaskDetails(Number(button.dataset.taskId))));
    root.querySelectorAll('.open-lead').forEach(button => {
      button.addEventListener('click', () => showDetails(Number(button.dataset.leadId)));
    });
    if (!detailsDialog.open) detailsDialog.showModal();
  } catch (error) {
    window.alert(error.message);
  }
}

async function loadTasksForLead(leadId) {
  try {
    const tasks = await api(`/api/tasks?lead_id=${leadId}`);
    const container = document.querySelector('#lead-task-list');
    if (!container) return;
    container.innerHTML = tasks.length ? `<div class="client-requests">${tasks.map(task => `<article class="client-request"><div class="request-top"><b>${escapeHtml(task.title)}</b><span class="pill task-${task.status.toLowerCase()}">${labels[task.status] || task.status}</span></div><div class="request-meta"><span>${labels[task.priority] || task.priority}</span><span>${escapeHtml(task.assigned_manager || 'Без ответственного')}</span><time>${new Date(task.due_at).toLocaleString('ru-RU')}</time></div><button class="open-task" type="button" data-task-id="${task.id}">Открыть задачу</button></article>`).join('')}</div>` : '<p class="muted">Связанных задач пока нет.</p>';
    container.querySelectorAll('.open-task').forEach(button => button.addEventListener('click', () => showTaskDetails(Number(button.dataset.taskId))));
  } catch (error) {
    const container = document.querySelector('#lead-task-list');
    if (container) container.textContent = error.message;
  }
}

function toLocalDateTimeInput(date) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

async function openTaskForm(context = {}) {
  taskReturnContext = context;
  try {
    const [clients, leads] = await Promise.all([api('/api/clients'), api('/api/leads')]);
    const root = document.querySelector('#detail-content');
    const clientOptions = ['<option value="">Без привязки</option>', ...clients.map(client => `<option value="${client.id}" ${Number(context.clientId) === client.id ? 'selected' : ''}>${escapeHtml(client.full_name)} · #${client.id}</option>`)].join('');
    const leadOptions = ['<option value="">Без заявки</option>', ...leads.map(lead => `<option value="${lead.id}" data-client-id="${lead.client_id || ''}" ${Number(context.leadId) === lead.id ? 'selected' : ''}>Заявка #${lead.id} · ${escapeHtml(lead.full_name)}</option>`)].join('');
    root.innerHTML = `<h2 class="detail-title">Новая задача</h2><form id="task-form" class="task-form">
      <label>Название<input name="title" maxlength="200" required placeholder="Например, позвонить клиенту"></label>
      <label>Описание<textarea name="description" maxlength="4000" placeholder="Детали задачи"></textarea></label>
      <label>Клиент<select name="client_id">${clientOptions}</select></label>
      <label>Связанная заявка<select name="lead_id">${leadOptions}</select></label>
      <label>Ответственный менеджер<input name="assigned_manager" maxlength="160" placeholder="Имя менеджера"></label>
      <div class="task-date-grid"><label>Дата и время выполнения<input name="due_at" type="datetime-local" required value="${toLocalDateTimeInput(new Date(Date.now() + 24 * 60 * 60 * 1000))}"></label><label>Напомнить в<input name="remind_at" type="datetime-local"></label></div>
      <label>Приоритет<select name="priority"><option value="LOW">Низкий</option><option value="MEDIUM" selected>Средний</option><option value="HIGH">Высокий</option></select></label>
      <div id="task-form-error" class="error" role="alert"></div><button type="submit" class="task-submit">Создать задачу</button>
    </form>`;
    const form = root.querySelector('#task-form');
    const clientSelect = form.elements.client_id;
    const leadSelect = form.elements.lead_id;
    leadSelect.addEventListener('change', () => {
      const selected = leadSelect.selectedOptions[0];
      if (selected?.dataset.clientId) clientSelect.value = selected.dataset.clientId;
    });
    form.addEventListener('submit', submitTaskForm);
    if (!detailsDialog.open) detailsDialog.showModal();
  } catch (error) {
    window.alert(error.message);
  }
}

async function submitTaskForm(event) {
  event.preventDefault();
  if (taskSaveInProgress) return;
  const form = event.currentTarget;
  const errorBox = form.querySelector('#task-form-error');
  const button = form.querySelector('.task-submit');
  const localDate = value => value ? new Date(value).toISOString() : null;
  const data = {
    title: form.elements.title.value.trim(),
    description: form.elements.description.value.trim(),
    client_id: form.elements.client_id.value ? Number(form.elements.client_id.value) : null,
    lead_id: form.elements.lead_id.value ? Number(form.elements.lead_id.value) : null,
    assigned_manager: form.elements.assigned_manager.value.trim() || null,
    due_at: localDate(form.elements.due_at.value),
    remind_at: localDate(form.elements.remind_at.value),
    priority: form.elements.priority.value
  };
  taskSaveInProgress = true;
  button.disabled = true;
  button.textContent = 'Сохраняем…';
  errorBox.textContent = '';
  try {
    await api('/api/tasks', { method: 'POST', body: JSON.stringify(data) });
    if (taskReturnContext?.source === 'client') await showClientDetails(taskReturnContext.clientId);
    else if (taskReturnContext?.source === 'lead') await showDetails(taskReturnContext.leadId);
    else {
      detailsDialog.close();
      await loadTasks();
    }
  } catch (error) {
    errorBox.textContent = error.message || 'Не удалось создать задачу.';
  } finally {
    taskSaveInProgress = false;
    if (button.isConnected) {
      button.disabled = false;
      button.textContent = 'Создать задачу';
    }
  }
}

function taskDetailMarkup(task) {
  const statuses = `<option value="NEW" ${task.status === 'NEW' ? 'selected' : ''}>Новая</option><option value="IN_PROGRESS" ${task.status === 'IN_PROGRESS' ? 'selected' : ''}>В работе</option><option value="COMPLETED" ${task.status === 'COMPLETED' ? 'selected' : ''}>Выполнена</option>`;
  const notifications = task.notifications.length ? task.notifications.map(item => `<article class="client-interaction"><div><b>${labels[item.kind] || item.kind}</b><span class="pill ${item.delivery_status === 'SENT' ? 'task-completed' : 'task-overdue'}">${item.delivery_status === 'SENT' ? 'Отправлено' : item.delivery_status === 'FAILED' ? 'Ошибка' : 'Обрабатывается'}</span></div><small>${new Date(item.attempted_at).toLocaleString('ru-RU')}</small></article>`).join('') : '<p class="muted">Уведомлений пока нет.</p>';
  return `<h2 class="detail-title">${escapeHtml(task.title)} <small>#${task.id}</small></h2><p class="task-detail-description">${escapeHtml(task.description || 'Описание не указано')}</p>
    <div class="detail-grid"><div><span>Клиент</span><b>${task.client_id ? `${escapeHtml(task.client_name || 'Клиент')} #${task.client_id}` : '—'}</b></div><div><span>Заявка</span><b>${task.lead_id ? `#${task.lead_id}${task.lead_name ? ` · ${escapeHtml(task.lead_name)}` : ''}` : '—'}</b></div><div><span>Создана</span><b>${new Date(task.created_at).toLocaleString('ru-RU')}</b></div><div><span>Срок</span><b>${new Date(task.due_at).toLocaleString('ru-RU')}</b></div><div><span>Напоминание</span><b>${task.remind_at ? new Date(task.remind_at).toLocaleString('ru-RU') : '—'}</b></div><div><span>Приоритет</span><b>${labels[task.priority] || task.priority}</b></div><div><span>Ответственный</span><b>${escapeHtml(task.assigned_manager || '—')}</b></div><div><span>Статус</span><b>${labels[task.status] || task.status}</b></div></div>
    <label class="task-status-edit">Изменить статус<select id="task-detail-status" class="detail-status">${task.status === 'OVERDUE' ? '<option value="OVERDUE" selected disabled>Просрочена</option>' : ''}${statuses}</select></label>
    <section class="detail-section"><h3>История напоминаний Telegram</h3><div class="client-history">${notifications}</div></section>`;
}

async function showTaskDetails(id) {
  try {
    const task = await api('/api/tasks/' + id);
    const root = document.querySelector('#detail-content');
    root.innerHTML = taskDetailMarkup(task);
    root.querySelector('#task-detail-status').addEventListener('change', async event => {
      await updateTask(id, { status: event.target.value });
      await showTaskDetails(id);
    });
    if (!detailsDialog.open) detailsDialog.showModal();
  } catch (error) {
    window.alert(error.message);
  }
}

async function updateTask(id, changes) {
  try {
    await api('/api/tasks/' + id, { method: 'PATCH', body: JSON.stringify(changes) });
    await loadTasks();
    if (taskReturnContext?.source === 'client') await showClientDetails(taskReturnContext.clientId);
  } catch (error) {
    window.alert(error.message);
  }
}

async function saveNote(event, leadId) {
  event.preventDefault();
  if (noteInProgress) return;
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  const error = form.querySelector('#note-error');
  const author = form.querySelector('#note-author').value.trim();
  const content = form.querySelector('#note-content').value.trim();
  if (!author || !content) {
    error.textContent = 'Заполните имя и текст заметки.';
    return;
  }
  noteInProgress = true;
  button.disabled = true;
  button.textContent = 'Сохраняем…';
  error.textContent = '';
  try {
    const note = await api(`/api/leads/${leadId}/notes`, {
      method: 'POST', body: JSON.stringify({ author, content })
    });
    const list = document.querySelector('#notes-list');
    list.querySelector('[data-empty-notes]')?.remove();
    list.insertAdjacentHTML('beforeend', noteMarkup(note));
    form.reset();
  } catch (err) {
    error.textContent = err.message || 'Не удалось сохранить заметку. Попробуйте ещё раз.';
  } finally {
    noteInProgress = false;
    if (button.isConnected) {
      button.disabled = false;
      button.textContent = 'Сохранить заметку';
    }
  }
}

async function saveLeadField(id, payload) {
  try {
    await api('/api/leads/' + id, { method: 'PATCH', body: JSON.stringify(payload) });
    await loadAll();
  } catch (error) {
    window.alert(error.message);
  }
}

document.querySelector('#login-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (loginInProgress) return;
  loginInProgress = true;
  const button = document.querySelector('#login-submit');
  const passwordInput = document.querySelector('#password');
  const error = document.querySelector('#login-error');
  const originalText = 'Войти в кабинет →';
  button.disabled = true;
  button.textContent = 'Проверяем пароль…';
  error.textContent = '';
  try {
    await authenticate(passwordInput.value);
    managerPassword = passwordInput.value;
    sessionStorage.setItem(passwordKey, managerPassword);
    passwordInput.value = '';
    loginPanel.hidden = true;
    crm.hidden = false;
    setView(location.hash === '#clients' ? 'clients' : location.hash === '#tasks' ? 'tasks' : 'leads', false);
    await loadAll();
  } catch (err) {
    error.textContent = err.message || 'Не удалось войти. Проверьте пароль.';
  } finally {
    loginInProgress = false;
    button.disabled = false;
    button.textContent = originalText;
  }
});

document.querySelector('#logout').addEventListener('click', () => {
  managerPassword = '';
  sessionStorage.removeItem(passwordKey);
  crm.hidden = true;
  loginPanel.hidden = false;
});
document.querySelector('#refresh').addEventListener('click', loadAll);
document.querySelector('#refresh-clients').addEventListener('click', loadClients);
document.querySelector('#create-task').addEventListener('click', () => openTaskForm());
document.querySelectorAll('.sidebar .nav[data-view]').forEach(link => {
  link.addEventListener('click', event => {
    event.preventDefault();
    setView(link.dataset.view);
  });
});
document.querySelector('#client-search').addEventListener('input', loadClients);
for (const id of ['task-status-filter', 'task-priority-filter', 'task-manager-filter']) {
  document.querySelector('#' + id).addEventListener('change', loadTasks);
}
for (const id of ['search', 'status-filter', 'priority-filter']) {
  document.querySelector('#' + id).addEventListener(id === 'search' ? 'input' : 'change', async () => {
    try { render(await getFiltered()); } catch { /* loadAll handles expired authentication */ }
  });
}
document.querySelector('.close').addEventListener('click', () => detailsDialog.close());
detailsDialog.addEventListener('click', event => {
  const rect = detailsDialog.getBoundingClientRect();
  const outside = event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom;
  if (event.target === detailsDialog && outside) detailsDialog.close();
});
if (managerPassword) {
  showCrm();
  setView(location.hash === '#clients' ? 'clients' : location.hash === '#tasks' ? 'tasks' : 'leads', false);
}
