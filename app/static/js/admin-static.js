(() => {
  'use strict';

  const appRoot = document.querySelector('[data-st-app]');
  if (!appRoot) return;

  const repo = appRoot.dataset.repo;
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo)) throw new Error('Некорректное имя репозитория');
  const BRANCH = 'main';
  const API_ROOT = 'https://api.github.com';
  const TOKEN_KEY = 'volirigri_github_pat';

  const ui = {
    login: appRoot.querySelector('[data-st-login]'),
    loginForm: appRoot.querySelector('[data-st-login-form]'),
    loginError: appRoot.querySelector('[data-st-login-error]'),
    loginSubmit: appRoot.querySelector('[data-st-login-submit]'),
    panel: appRoot.querySelector('[data-st-panel]'),
    siteName: appRoot.querySelector('[data-st-site-name]'),
    notice: appRoot.querySelector('[data-st-notice]'),
    listView: appRoot.querySelector('[data-st-list-view]'),
    list: appRoot.querySelector('[data-st-list]'),
    search: appRoot.querySelector('[data-st-search]'),
    sort: appRoot.querySelector('[data-st-sort]'),
    editor: appRoot.querySelector('[data-st-editor]'),
    editorTitle: appRoot.querySelector('[data-st-editor-title]'),
    dirtyLabel: appRoot.querySelector('[data-st-dirty]'),
    form: appRoot.querySelector('[data-st-form]'),
    saveBtn: appRoot.querySelector('[data-st-save]'),
    saveStatus: appRoot.querySelector('[data-st-save-status]'),
    progressRow: appRoot.querySelector('[data-st-progress-row]'),
    progressBar: appRoot.querySelector('[data-st-progress]'),
    progressText: appRoot.querySelector('[data-st-progress-text]'),
    photoInput: appRoot.querySelector('[data-st-photo-input]'),
    photoGrid: appRoot.querySelector('[data-st-photo-grid]'),
    dropzone: appRoot.querySelector('[data-st-dropzone]'),
    settingsForm: appRoot.querySelector('[data-st-settings-form]'),
    settingsStatus: appRoot.querySelector('[data-st-settings-status]'),
  };

  const state = {
    token: '',
    site: null,
    editingId: null,
    draft: null,
    dirty: false,
    busy: false,
    newBlobs: new Map(),
    previewUrls: new Map(),
    repoThumbCache: new Map(),
    confirmStockOrDeleteUntil: new Map(),
    confirmPhotoDeleteUntil: new Map(),
  };
  let noticeTimer = null;

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  function pluralPhotos(n) {
    return `${n} фото`;
  }

  function showNotice(message, isError = false, sticky = false, withActionsLink = false) {
    clearTimeout(noticeTimer);
    ui.notice.replaceChildren();
    ui.notice.appendChild(document.createTextNode(message + ' '));
    if (withActionsLink) {
      const link = document.createElement('a');
      link.href = `https://github.com/${repo}/actions`;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'Открыть публикацию GitHub';
      link.style.fontWeight = '600';
      link.style.textDecoration = 'underline';
      ui.notice.appendChild(link);
    }
    ui.notice.classList.toggle('is-error', isError);
    ui.notice.hidden = false;
    if (!sticky) noticeTimer = setTimeout(() => { ui.notice.hidden = true; }, 5000);
  }

  async function ghFetch(path, options = {}) {
    const { method = 'GET', body = null, raw = false } = options;
    const headers = {
      Authorization: `Bearer ${state.token}`,
      Accept: raw ? 'application/vnd.github.raw+json' : 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
    };
    let payload = body;
    if (body !== null && typeof body === 'object' && !(body instanceof Blob)) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    }
    const response = await fetch(path.startsWith('https://') ? path : `${API_ROOT}${path}`, {
      method, headers, body: payload, credentials: 'omit', cache: 'no-store',
    });
    if (!response.ok) {
      let detail = '';
      try {
        const err = await response.json();
        detail = err.message || '';
      } catch (_) {
        detail = await response.text().catch(() => '');
      }
      if (response.status === 401) throw new Error('GitHub отклонил токен (401). Проверьте токен или создайте новый.');
      if (response.status === 403) throw new Error(`Нет прав или исчерпан лимит GitHub (403): ${detail}`);
      if (response.status === 404) throw new Error(`Объект не найден на GitHub (404): ${path}`);
      throw new Error(`Ошибка GitHub API (${response.status}): ${detail}`);
    }
    return raw ? response.text() : (response.status === 204 ? null : response.json());
  }

  function storedToken() {
    return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || '';
  }

  function saveToken(token, remember) {
    sessionStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(TOKEN_KEY);
    if (remember) localStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.setItem(TOKEN_KEY, token);
  }

  async function loadSiteContent() {
    const text = await ghFetch(`/repos/${repo}/contents/content/site.json?ref=${BRANCH}&t=${Date.now()}`, { raw: true });
    const data = JSON.parse(text);
    if (!Array.isArray(data.varieties) || !data.settings) throw new Error('Файл content/site.json имеет неверный формат');
    return data;
  }

  async function loginWithToken(token, remember, silent = false) {
    state.token = token.trim();
    if (!silent) {
      ui.loginSubmit.disabled = true;
      ui.loginError.hidden = true;
    }
    try {
      const user = await ghFetch('/user');
      const repoInfo = await ghFetch(`/repos/${repo}`);
      if (!repoInfo.permissions || !repoInfo.permissions.push) {
        throw new Error(`У аккаунта ${user.login} нет права записи (push) в репозиторий ${repo}. Токену нужно право Contents: Read and write.`);
      }
      saveToken(state.token, remember);
      state.site = await loadSiteContent();
      ui.login.hidden = true;
      ui.panel.hidden = false;
      fillSettingsForm();
      renderList();
      renderUserSiteName();
    } catch (error) {
      state.token = '';
      sessionStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(TOKEN_KEY);
      ui.login.hidden = false;
      ui.panel.hidden = true;
      if (error.message) {
        ui.loginError.textContent = error.message;
        ui.loginError.hidden = false;
      }
    } finally {
      ui.loginSubmit.disabled = false;
    }
  }

  function renderUserSiteName() {
    if (state.site) ui.siteName.textContent = state.site.settings.site_name || '';
  }

  function showLogin(message = '') {
    state.site = null;
    ui.panel.hidden = true;
    ui.login.hidden = false;
    if (message) {
      ui.loginError.textContent = message;
      ui.loginError.hidden = false;
    } else {
      ui.loginError.hidden = true;
    }
  }

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(',')[1]);
      reader.onerror = () => reject(new Error('Не удалось прочитать файл фото'));
      reader.readAsDataURL(blob);
    });
  }

  function allMediaSet(siteObj) {
    const set = new Set();
    (siteObj.varieties || []).forEach((v) => (v.media || []).forEach((m) => set.add(m)));
    return set;
  }

  function setProgress(value, text) {
    ui.progressRow.hidden = false;
    ui.progressBar.value = Math.max(0, Math.min(100, Math.round(value)));
    ui.progressText.textContent = text;
  }

  async function commitSite(nextSite, message) {
    if (state.busy) throw new Error('Дождитесь завершения текущего сохранения');
    state.busy = true;
    nextSite.version = Date.now();
    setProgress(5, 'Проверяю актуальную версию ветки main…');
    try {
      const ref = await ghFetch(`/repos/${repo}/git/ref/heads/${BRANCH}`);
      const headSha = ref.object.sha;
      const headCommit = await ghFetch(`/repos/${repo}/git/commits/${headSha}`);
      const baseTree = headCommit.tree.sha;

      const oldMedia = allMediaSet(state.site);
      const newMedia = allMediaSet(nextSite);
      const removedMedia = [...oldMedia].filter((m) => !newMedia.has(m));
      const uploads = [...state.newBlobs.entries()].filter(([name]) => newMedia.has(name));
      const entries = [];

      for (let i = 0; i < uploads.length; i++) {
        const [name, blob] = uploads[i];
        setProgress(10 + (i / Math.max(uploads.length, 1)) * 70, `Загрузка фото ${i + 1} из ${uploads.length} в GitHub…`);
        const content = await blobToBase64(blob);
        const blobRes = await ghFetch(`/repos/${repo}/git/blobs`, {
          method: 'POST',
          body: { content, encoding: 'base64' },
        });
        entries.push({ path: `content/media/${name}`, mode: '100644', type: 'blob', sha: blobRes.sha });
      }

      for (const name of removedMedia) {
        entries.push({ path: `content/media/${name}`, mode: '100644', type: 'blob', sha: null });
      }
      entries.push({
        path: 'content/site.json', mode: '100644', type: 'blob',
        content: JSON.stringify(nextSite, null, 2),
      });

      setProgress(88, 'Собираю единый коммит изменений…');
      const tree = await ghFetch(`/repos/${repo}/git/trees`, {
        method: 'POST',
        body: { base_tree: baseTree, tree: entries },
      });
      const commit = await ghFetch(`/repos/${repo}/git/commits`, {
        method: 'POST',
        body: { message, tree: tree.sha, parents: [headSha] },
      });
      setProgress(96, 'Публикую коммит в main…');
      try {
        await ghFetch(`/repos/${repo}/git/refs/heads/${BRANCH}`, {
          method: 'PATCH',
          body: { sha: commit.sha, force: false },
        });
      } catch (err) {
        throw new Error(`Ветка main изменилась параллельно — ваш черновик сохранён в форме, но чтобы не перезаписать чужую правку обновите страницу админки и повторите. (${err.message})`);
      }

      state.site = nextSite;
      state.newBlobs.clear();
      ui.progressRow.hidden = true;
      renderUserSiteName();
      showNotice(`Сохранено в GitHub одним коммитом (${commit.sha.slice(0, 7)}). Публичный сайт обновится автоматически примерно через 1–2 минуты.`, false, true, true);
      return commit.sha;
    } catch (err) {
      ui.progressRow.hidden = true;
      showNotice(err.message || 'Не удалось сохранить изменения', true, true);
      throw err;
    } finally {
      state.busy = false;
    }
  }

  function clearEditorDraftObjects() {
    state.previewUrls.forEach((url) => {
      if (typeof url === 'string' && url.startsWith('blob:')) URL.revokeObjectURL(url);
    });
    state.previewUrls.clear();
  }

  function slugBase(text) {
    const map = { а:'a',б:'b',в:'v',г:'g',д:'d',е:'e',ё:'yo',ж:'zh',з:'z',и:'i',й:'y',к:'k',л:'l',м:'m',н:'n',о:'o',п:'p',р:'r',с:'s',т:'t',у:'u',ф:'f',х:'h',ц:'ts',ч:'ch',ш:'sh',щ:'sch',ъ:'',ы:'y',ь:'',э:'e',ю:'yu',я:'ya' };
    const s = (text || '').trim().toLowerCase().split('').map((c) => map[c] !== undefined ? map[c] : c).join('');
    return s.replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 90);
  }

  function uniqueSlug(text, fallbackNumber, excludeId) {
    const base = slugBase(text) || (fallbackNumber ? `nomer-${String(fallbackNumber).replace(/\W+/g, '')}` : `sort-${Date.now().toString(36).slice(-5)}`);
    const used = new Set(state.site.varieties.filter((v) => v.id !== excludeId).map((v) => v.slug));
    let candidate = base || `sort-${Date.now().toString(36).slice(-5)}`;
    let n = 2;
    while (used.has(candidate)) {
      candidate = `${base}-${n}`;
      n += 1;
    }
    return candidate;
  }

  function normalizeSocial(value, platform, label) {
    let v = String(value || '').trim();
    if (v.startsWith('@')) {
      const handle = v.slice(1).trim();
      if (!/^[A-Za-z0-9_.\-]+$/.test(handle)) throw new Error(`${label}: проверьте ник после @`);
      const bases = { telegram: 'https://t.me/', instagram: 'https://www.instagram.com/', max: 'https://max.ru/' };
      if (!bases[platform]) throw new Error(`${label}: для WhatsApp укажите номер wa.me/...`);
      v = bases[platform] + handle;
    } else if (!/^https?:\/\//.test(v) && /^(t\.me|wa\.me|instagram\.com|www\.instagram\.com|max\.ru)\//.test(v)) {
      v = 'https://' + v;
    }
    let parsed;
    try { parsed = new URL(v); } catch (_) { throw new Error(`${label}: некорректная ссылка`); }
    if (!['https:', 'http:'].includes(parsed.protocol) || !parsed.hostname) throw new Error(`${label}: ссылка должна быть http(s)`);
    return v;
  }

  function renderList() {
    if (!state.site) return;
    const query = (ui.search.value || '').trim().replace(/^№/, '').trim().toLocaleLowerCase('ru');
    const items = state.site.varieties.filter((v) =>
      !query || v.name.toLocaleLowerCase('ru').includes(query) || (v.catalog_number || '').toLocaleLowerCase('ru').includes(query)
    );
    if (ui.sort.value === 'number') {
      items.sort((a, b) => {
        const ma = (a.catalog_number || '').match(/\d+/);
        const mb = (b.catalog_number || '').match(/\d+/);
        return (ma ? Number(ma[0]) : 1e9) - (mb ? Number(mb[0]) : 1e9) || a.name.localeCompare(b.name, 'ru');
      });
    } else {
      items.sort((a, b) => a.name.localeCompare(b.name, 'ru'));
    }
    ui.list.replaceChildren();
    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'admin-empty';
      empty.textContent = query ? 'По запросу ничего не найдено.' : 'Сортов пока нет.';
      ui.list.appendChild(empty);
      return;
    }
    items.forEach((item) => {
      const row = document.createElement('div');
      row.className = 'admin-variety-row';
      const armed = (state.confirmStockOrDeleteUntil.get(item.id) || 0) > Date.now();
      row.innerHTML = `
        <div class="admin-row-thumb st-thumb-letter">${escapeHtml(item.name.trim().slice(0, 1).toUpperCase())}</div>
        <div>
          <div class="admin-row-title">${escapeHtml(item.name)}</div>
          <div class="admin-row-meta">${item.catalog_number ? `№ ${escapeHtml(item.catalog_number)} · ` : ''}${pluralPhotos((item.media || []).length)}</div>
        </div>
        <button type="button" class="stock-toggle-btn${item.in_stock ? '' : ' is-out'}" data-st-stock="${item.id}" ${state.busy ? 'disabled' : ''}>${item.in_stock ? 'В наличии' : 'Нет в наличии'}</button>
        <div class="admin-row-actions">
          <a href="sort/${encodeURIComponent(item.slug)}/" target="_blank" rel="noopener noreferrer" class="btn btn-ghost btn-small">На сайте</a>
          <button type="button" class="btn btn-secondary btn-small" data-st-edit="${item.id}">Редактировать</button>
          <button type="button" class="${armed ? 'btn btn-confirm-danger' : 'btn btn-danger-subtle'}" data-st-del="${item.id}">${armed ? 'Подтвердить удаление' : 'Удалить'}</button>
        </div>`;
      ui.list.appendChild(row);
    });
  }

  function switchTab(name) {
    if (name !== 'varieties' && !ui.editor.hidden && !confirmDiscard()) return;
    appRoot.querySelectorAll('[data-st-tab]').forEach((b) => b.classList.toggle('is-active', b.dataset.stTab === name));
    appRoot.querySelectorAll('[data-st-section]').forEach((s) => { s.hidden = s.dataset.stSection !== name; });
    if (name === 'settings') fillSettingsForm();
  }

  function confirmDiscard() {
    if (!state.dirty) return true;
    return window.confirm('В форме есть неопубликованные изменения. Закрыть редактор и потерять черновик?');
  }

  function closeEditor(force = false) {
    if (!force && !confirmDiscard()) return;
    ui.editor.hidden = true;
    ui.listView.hidden = false;
    state.editingId = null;
    state.draft = null;
    state.dirty = false;
    state.newBlobs.clear();
    clearEditorDraftObjects();
    renderList();
  }

  function openEditor(id = null) {
    if (!ui.editor.hidden && !confirmDiscard()) return;
    let source = id === null
      ? { id: Math.max(0, ...state.site.varieties.map((v) => v.id)) + 1, slug: '', name: '', catalog_number: '', description: '', in_stock: true, media: [] }
      : state.site.varieties.find((v) => v.id === id);
    if (!source) return;
    state.editingId = id;
    state.draft = JSON.parse(JSON.stringify(source));
    state.draft.media = state.draft.media || [];
    state.newBlobs.clear();
    clearEditorDraftObjects();
    ui.form.elements.name.value = state.draft.name === state.draft.catalog_number ? '' : state.draft.name;
    ui.form.elements.catalog_number.value = state.draft.catalog_number || '';
    ui.form.elements.description.value = state.draft.description || '';
    ui.form.elements.in_stock.checked = Boolean(state.draft.in_stock);
    ui.editorTitle.textContent = id === null ? 'Новый сорт' : state.draft.name;
    ui.saveStatus.textContent = '';
    ui.progressRow.hidden = true;
    state.dirty = false;
    ui.dirtyLabel.hidden = true;
    renderDraftPhotos();
    ui.listView.hidden = true;
    ui.editor.hidden = false;
    switchTab('varieties');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function syncDraftFromForm() {
    if (!state.draft) return;
    state.draft.catalog_number = ui.form.elements.catalog_number.value.trim().replace(/^№/, '');
    const typedName = ui.form.elements.name.value.trim();
    state.draft.name = typedName || state.draft.catalog_number;
    state.draft.description = ui.form.elements.description.value.trim();
    state.draft.in_stock = Boolean(ui.form.elements.in_stock.checked);
  }

  function markDirty() {
    syncDraftFromForm();
    state.dirty = true;
    ui.dirtyLabel.hidden = false;
  }

  async function compressPhoto(file) {
    const extMatch = (file.name || '').toLowerCase().match(/\.(jpe?g|png|webp|heic|heif|avif)$/);
    const fallbackExt = extMatch ? extMatch[0] : '.jpg';
    if (!('createImageBitmap' in window)) return { blob: file, ext: fallbackExt };
    try {
      const bmp = await createImageBitmap(file);
      const maxSide = 2000;
      const scale = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(bmp.width * scale));
      canvas.height = Math.max(1, Math.round(bmp.height * scale));
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
      bmp.close();
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/webp', 0.87))
        || await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9));
      if (blob) return { blob, ext: blob.type === 'image/webp' ? '.webp' : '.jpg' };
    } catch (_) {
      // HEIC в браузере без декодера уходит исходным файлом — серверный Pillow с pillow-heif его прочитает.
    }
    return { blob: file, ext: fallbackExt };
  }

  async function addFiles(fileList) {
    const files = Array.from(fileList || []).filter((f) => f.size > 0).slice(0, 15);
    ui.photoInput.value = '';
    if (!files.length || !state.draft) return;
    ui.saveStatus.textContent = 'Подготавливаю фотографии…';
    for (const file of files) {
      const { blob, ext } = await compressPhoto(file);
      const uuid = (crypto.randomUUID ? crypto.randomUUID().replaceAll('-', '') : Math.random().toString(36).slice(2) + Date.now().toString(36));
      const name = `${uuid}${ext}`;
      state.newBlobs.set(name, blob);
      state.previewUrls.set(name, URL.createObjectURL(blob));
      state.draft.media.push(name);
    }
    markDirty();
    renderDraftPhotos();
    ui.saveStatus.textContent = '';
  }

  function renderDraftPhotos() {
    ui.photoGrid.replaceChildren();
    if (!state.draft) return;
    state.draft.media.forEach((mediaName, index) => {
      const card = document.createElement('div');
      card.className = `admin-photo-card${index === 0 ? ' is-cover' : ''}`;
      card.innerHTML = `
        <div class="admin-photo-preview"><img alt="Фото ${index + 1}" loading="lazy">${index === 0 ? '<span class="cover-pill">Обложка</span>' : ''}<span class="photo-index-pill">${index + 1}</span></div>
        <div class="admin-photo-actions">
          <div class="photo-move-row">
            <button type="button" class="photo-action-btn" data-st-move="-1" data-mid="${escapeHtml(mediaName)}" ${index === 0 ? 'disabled' : ''}>← Раньше</button>
            <button type="button" class="photo-action-btn" data-st-move="1" data-mid="${escapeHtml(mediaName)}" ${index === state.draft.media.length - 1 ? 'disabled' : ''}>Позже →</button>
          </div>
          ${index > 0 ? `<button type="button" class="photo-action-btn photo-cover-btn" data-st-cover="${escapeHtml(mediaName)}">Сделать обложкой</button>` : ''}
          <button type="button" class="photo-action-btn photo-delete-btn" data-st-del-photo="${escapeHtml(mediaName)}">${(state.confirmPhotoDeleteUntil.get(mediaName) || 0) > Date.now() ? 'Нажмите ещё раз' : 'Удалить фото'}</button>
        </div>`;
      const img = card.querySelector('img');
      attachPreview(img, mediaName);
      ui.photoGrid.appendChild(card);
    });
  }

  function attachPreview(img, mediaName) {
    const localUrl = state.previewUrls.get(mediaName);
    if (localUrl) {
      img.src = localUrl;
      return;
    }
    img.alt = 'Загрузка фото…';
    const cached = state.repoThumbCache.get(mediaName);
    if (typeof cached === 'string') {
      img.src = cached;
      return;
    }
    if (cached instanceof Promise) {
      cached.then((url) => { if (img.isConnected) img.src = url; }).catch(() => {});
      return;
    }
    const task = fetch(`${API_ROOT}/repos/${repo}/contents/content/media/${encodeURIComponent(mediaName)}?ref=${BRANCH}`, {
      headers: {
        Authorization: `Bearer ${state.token}`,
        Accept: 'application/vnd.github.raw+json',
        'X-GitHub-Api-Version': '2022-11-28',
      },
      credentials: 'omit', cache: 'no-store',
    })
      .then((r) => { if (!r.ok) throw new Error('preview'); return r.blob(); })
      .then((blob) => {
        const url = URL.createObjectURL(blob);
        state.repoThumbCache.set(mediaName, url);
        return url;
      });
    state.repoThumbCache.set(mediaName, task);
    task.then((url) => { if (img.isConnected) img.src = url; })
      .catch(() => { if (img.isConnected) img.alt = 'Нет предпросмотра'; });
  }

  function saveDraft() {
    syncDraftFromForm();
    if (!state.draft.name || !state.draft.name.trim()) {
      showNotice('Укажите название сорта или хотя бы номер.', true, true);
      return;
    }
    const nextSite = JSON.parse(JSON.stringify(state.site));
    const draftItem = {
      id: state.draft.id,
      slug: state.draft.slug || uniqueSlug(state.draft.name, state.draft.catalog_number, state.draft.id),
      name: state.draft.name,
      catalog_number: state.draft.catalog_number || '',
      description: state.draft.description || '',
      in_stock: Boolean(state.draft.in_stock),
      media: [...state.draft.media],
    };
    const idx = nextSite.varieties.findIndex((v) => v.id === draftItem.id);
    if (idx >= 0) nextSite.varieties[idx] = draftItem;
    else nextSite.varieties.push(draftItem);

    ui.saveBtn.disabled = true;
    ui.saveStatus.textContent = 'Отправляю в GitHub…';
    commitSite(nextSite, `Сорт «${draftItem.name}» — правка через GitHub Pages`)
      .then(() => {
        state.editingId = draftItem.id;
        state.draft = JSON.parse(JSON.stringify(draftItem));
        ui.editorTitle.textContent = draftItem.name;
        ui.form.elements.name.value = state.draft.name === state.draft.catalog_number ? '' : state.draft.name;
        state.dirty = false;
        ui.dirtyLabel.hidden = true;
        ui.saveStatus.textContent = 'Опубликовано в GitHub ✓';
        renderDraftPhotos();
        renderList();
      })
      .catch(() => {})
      .finally(() => { ui.saveBtn.disabled = false; });
  }

  async function toggleStock(id) {
    if (state.busy) return;
    const nextSite = JSON.parse(JSON.stringify(state.site));
    const item = nextSite.varieties.find((v) => v.id === id);
    if (!item) return;
    item.in_stock = !item.in_stock;
    try {
      await commitSite(nextSite, `Наличие «${item.name}»: ${item.in_stock ? 'в наличии' : 'нет в наличии'}`);
      renderList();
    } catch (_) {}
  }

  function fillSettingsForm() {
    if (!state.site) return;
    ['site_name', 'telegram_url', 'whatsapp_url', 'instagram_url', 'max_url'].forEach((key) => {
      ui.settingsForm.elements[key].value = state.site.settings[key] || '';
    });
  }

  function saveSettings() {
    const s = {};
    try {
      s.site_name = ui.settingsForm.elements.site_name.value.trim();
      if (!s.site_name) throw new Error('Название сайта не может быть пустым');
      s.telegram_url = normalizeSocial(ui.settingsForm.elements.telegram_url.value, 'telegram', 'Telegram');
      s.whatsapp_url = normalizeSocial(ui.settingsForm.elements.whatsapp_url.value, 'whatsapp', 'WhatsApp');
      s.instagram_url = normalizeSocial(ui.settingsForm.elements.instagram_url.value, 'instagram', 'Instagram');
      s.max_url = normalizeSocial(ui.settingsForm.elements.max_url.value, 'max', 'MAX');
    } catch (err) {
      showNotice(err.message, true, true);
      return;
    }
    const nextSite = JSON.parse(JSON.stringify(state.site));
    nextSite.settings = s;
    ui.settingsStatus.textContent = 'Сохраняю…';
    commitSite(nextSite, 'Настройки сайта и соцсетей — через GitHub Pages')
      .then(() => {
        ui.settingsStatus.textContent = 'Опубликовано в GitHub ✓';
        fillSettingsForm();
        setTimeout(() => { ui.settingsStatus.textContent = ''; }, 3500);
      })
      .catch(() => { ui.settingsStatus.textContent = ''; });
  }

  ui.loginForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const token = ui.loginForm.elements.token.value.trim();
    if (token) loginWithToken(token, ui.loginForm.elements.remember.checked, false);
  });

  appRoot.querySelector('[data-st-logout]').addEventListener('click', () => {
    sessionStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(TOKEN_KEY);
    state.token = '';
    ui.loginForm.reset();
    showLogin('Токен удалён из браузера. Для следующего входа вставьте его снова.');
  });

  appRoot.querySelectorAll('[data-st-tab]').forEach((btn) => btn.addEventListener('click', () => switchTab(btn.dataset.stTab)));
  appRoot.querySelector('[data-st-new]').addEventListener('click', () => openEditor(null));
  appRoot.querySelector('[data-st-back]').addEventListener('click', () => closeEditor(false));
  appRoot.querySelector('[data-st-cancel]').addEventListener('click', () => closeEditor(true));
  ui.search.addEventListener('input', renderList);
  ui.sort.addEventListener('change', renderList);
  ui.form.addEventListener('input', markDirty);
  ui.form.addEventListener('change', markDirty);
  ui.form.addEventListener('submit', (e) => { e.preventDefault(); saveDraft(); });
  ui.settingsForm.addEventListener('submit', (e) => { e.preventDefault(); saveSettings(); });

  ui.list.addEventListener('click', (e) => {
    const stockBtn = e.target.closest('[data-st-stock]');
    if (stockBtn) { toggleStock(Number(stockBtn.dataset.stStock)); return; }
    const editBtn = e.target.closest('[data-st-edit]');
    if (editBtn) { openEditor(Number(editBtn.dataset.stEdit)); return; }
    const delBtn = e.target.closest('[data-st-del]');
    if (delBtn) {
      const id = Number(delBtn.dataset.stDel);
      if ((state.confirmStockOrDeleteUntil.get(id) || 0) <= Date.now()) {
        state.confirmStockOrDeleteUntil.set(id, Date.now() + 4000);
        renderList();
        setTimeout(() => {
          if ((state.confirmStockOrDeleteUntil.get(id) || 0) <= Date.now()) {
            state.confirmStockOrDeleteUntil.delete(id);
            renderList();
          }
        }, 4100);
        return;
      }
      state.confirmStockOrDeleteUntil.delete(id);
      const item = state.site.varieties.find((v) => v.id === id);
      const nextSite = JSON.parse(JSON.stringify(state.site));
      nextSite.varieties = nextSite.varieties.filter((v) => v.id !== id);
      commitSite(nextSite, `Удаление сорта «${item ? item.name : id}»`).then(() => renderList()).catch(() => {});
    }
  });

  ui.photoInput.addEventListener('change', () => addFiles(ui.photoInput.files));
  ['dragenter', 'dragover'].forEach((type) => ui.dropzone.addEventListener(type, (e) => { e.preventDefault(); ui.dropzone.classList.add('is-dragging'); }));
  ['dragleave', 'drop'].forEach((type) => ui.dropzone.addEventListener(type, (e) => { e.preventDefault(); ui.dropzone.classList.remove('is-dragging'); }));
  ui.dropzone.addEventListener('drop', (e) => addFiles(e.dataTransfer.files));

  ui.photoGrid.addEventListener('click', (e) => {
    if (!state.draft) return;
    const move = e.target.closest('[data-st-move]');
    if (move) {
      const media = move.dataset.mid;
      const idx = state.draft.media.indexOf(media);
      const next = idx + Number(move.dataset.stMove);
      if (idx >= 0 && next >= 0 && next < state.draft.media.length) {
        [state.draft.media[idx], state.draft.media[next]] = [state.draft.media[next], state.draft.media[idx]];
        markDirty();
        renderDraftPhotos();
      }
      return;
    }
    const cover = e.target.closest('[data-st-cover]');
    if (cover) {
      const m = cover.dataset.stCover;
      state.draft.media = [m, ...state.draft.media.filter((x) => x !== m)];
      markDirty();
      renderDraftPhotos();
      return;
    }
    const del = e.target.closest('[data-st-del-photo]');
    if (del) {
      const m = del.dataset.stDelPhoto;
      if ((state.confirmPhotoDeleteUntil.get(m) || 0) <= Date.now()) {
        state.confirmPhotoDeleteUntil.set(m, Date.now() + 4000);
        renderDraftPhotos();
        setTimeout(() => {
          if ((state.confirmPhotoDeleteUntil.get(m) || 0) <= Date.now()) {
            state.confirmPhotoDeleteUntil.delete(m);
            renderDraftPhotos();
          }
        }, 4100);
        return;
      }
      state.confirmPhotoDeleteUntil.delete(m);
      state.draft.media = state.draft.media.filter((x) => x !== m);
      markDirty();
      renderDraftPhotos();
    }
  });

  window.addEventListener('beforeunload', (e) => {
    if (state.dirty) { e.preventDefault(); e.returnValue = ''; }
  });

  const existingToken = storedToken();
  if (existingToken) {
    loginWithToken(existingToken, Boolean(localStorage.getItem(TOKEN_KEY)), true);
  } else {
    showLogin();
  }
})();
