(() => {
  'use strict';

  const appRoot = document.querySelector('[data-admin-app]');
  if (!appRoot) return;

  const loginView = appRoot.querySelector('[data-login-view]');
  const panelView = appRoot.querySelector('[data-panel-view]');
  const loginForm = appRoot.querySelector('[data-login-form]');
  const loginError = appRoot.querySelector('[data-login-error]');
  const notice = appRoot.querySelector('[data-admin-notice]');
  const listView = appRoot.querySelector('[data-varieties-list-view]');
  const editorView = appRoot.querySelector('[data-variety-editor]');
  const listContainer = appRoot.querySelector('[data-admin-variety-list]');
  const adminSearch = appRoot.querySelector('[data-admin-search]');
  const adminSort = appRoot.querySelector('[data-admin-sort]');
  const varietyForm = appRoot.querySelector('[data-variety-form]');
  const settingsForm = appRoot.querySelector('[data-settings-form]');
  const passwordForm = appRoot.querySelector('[data-password-form]');
  const photoInput = appRoot.querySelector('[data-photo-input]');
  const dropzone = appRoot.querySelector('[data-upload-dropzone]');
  const photoGrid = appRoot.querySelector('[data-admin-photo-grid]');
  const progressRow = appRoot.querySelector('[data-upload-progress-row]');
  const progressBar = appRoot.querySelector('[data-upload-progress]');
  const progressText = appRoot.querySelector('[data-upload-progress-text]');

  const state = {
    csrf: '',
    varieties: [],
    settings: {},
    editingId: null,
    editingVariety: null,
    dirty: false,
    busyPhotos: false,
    activeTab: 'varieties',
  };
  let noticeTimer = null;
  let liveRefreshTimer = null;
  const confirmPhotoDeleteUntil = new Map();
  const confirmVarietyDeleteUntil = new Map();

  function pluralPhotos(n) {
    const mod10 = n % 10;
    const mod100 = n % 100;
    if (mod10 === 1 && mod100 !== 11) return `${n} фото`;
    if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return `${n} фото`;
    return `${n} фото`;
  }

  function showNotice(message, isError = false, sticky = false) {
    clearTimeout(noticeTimer);
    notice.textContent = message;
    notice.classList.toggle('is-error', isError);
    notice.hidden = false;
    if (!sticky) noticeTimer = setTimeout(() => { notice.hidden = true; }, 4500);
  }

  async function api(path, method = 'GET', body = null) {
    const headers = { Accept: 'application/json' };
    if (method !== 'GET' && method !== 'HEAD') headers['X-CSRF-Token'] = state.csrf;
    let payload = body;
    if (body !== null && !(body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    }
    const response = await fetch(path, { method, headers, body: payload, credentials: 'same-origin', cache: 'no-store' });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 401 && path !== '/api/admin/login' && path !== '/api/admin/session') {
        showLogin('Сессия истекла. Войдите снова.');
      }
      throw new Error(data.error || `Ошибка запроса (${response.status})`);
    }
    return data;
  }

  function showLogin(message = '') {
    panelView.hidden = true;
    loginView.hidden = false;
    if (message) {
      loginError.textContent = message;
      loginError.hidden = false;
    }
    state.csrf = '';
    state.dirty = false;
  }

  async function showPanel() {
    loginView.hidden = true;
    panelView.hidden = false;
    await Promise.all([loadVarieties(true), loadSettings(true)]);
  }

  async function loadVarieties(renderNow = true) {
    const data = await api('/api/admin/varieties');
    state.varieties = data.varieties || [];
    App.setVersion(data.version);
    if (renderNow) renderList();
  }

  function renderList() {
    const query = (adminSearch.value || '').trim().replace(/^№/, '').trim().toLocaleLowerCase('ru');
    const items = state.varieties.filter((v) =>
      !query || v.name.toLocaleLowerCase('ru').includes(query) || (v.catalog_number || '').toLocaleLowerCase('ru').includes(query)
    );
    if (adminSort && adminSort.value === 'number') {
      items.sort((a, b) => {
        const ma = (a.catalog_number || '').match(/\d+/);
        const mb = (b.catalog_number || '').match(/\d+/);
        const va = ma ? Number(ma[0]) : Number.MAX_SAFE_INTEGER;
        const vb = mb ? Number(mb[0]) : Number.MAX_SAFE_INTEGER;
        return va - vb || (a.catalog_number || '').localeCompare(b.catalog_number || '', 'ru') || a.name.localeCompare(b.name, 'ru');
      });
    }
    listContainer.replaceChildren();

    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'admin-empty';
      empty.textContent = query ? 'По этому запросу сортов не найдено.' : 'Сортов пока нет. Нажмите «Добавить сорт», чтобы создать первый.';
      listContainer.appendChild(empty);
      return;
    }

    items.forEach((item) => {
      const row = document.createElement('div');
      row.className = 'admin-variety-row';
      row.dataset.adminRow = String(item.id);
      const thumbHtml = item.cover
        ? `<img src="${App.escapeHtml(item.cover.thumb)}" alt="" width="64" height="72" loading="lazy">`
        : '';
      const armedUntil = confirmVarietyDeleteUntil.get(item.id) || 0;
      const confirming = armedUntil > Date.now();
      row.innerHTML = `
        <div class="admin-row-thumb">${thumbHtml}</div>
        <div>
          <div class="admin-row-title">${App.escapeHtml(item.name)}</div>
          <div class="admin-row-meta">${item.catalog_number ? `№ ${App.escapeHtml(item.catalog_number)} · ` : ''}${pluralPhotos(item.photo_count)}</div>
        </div>
        <button type="button" class="stock-toggle-btn${item.in_stock ? '' : ' is-out'}" data-toggle-stock="${item.id}" aria-pressed="${item.in_stock}" title="Нажмите, чтобы переключить наличие">${item.in_stock ? 'В наличии' : 'Нет в наличии'}</button>
        <div class="admin-row-actions">
          <a href="${App.escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost btn-small">На сайте</a>
          <button type="button" class="btn btn-secondary btn-small" data-edit-id="${item.id}">Редактировать</button>
          <button type="button" class="${confirming ? 'btn btn-confirm-danger' : 'btn btn-danger-subtle'}" data-delete-id="${item.id}">${confirming ? 'Подтвердить удаление' : 'Удалить'}</button>
        </div>`;
      listContainer.appendChild(row);
    });
  }

  function setDirty(value) {
    state.dirty = value;
    appRoot.querySelector('[data-unsaved-label]').hidden = !value;
  }

  function confirmLeaveEditor() {
    if (!state.dirty) return true;
    return window.confirm('Есть несохранённые изменения названия или описания. Выйти без сохранения?');
  }

  function switchTab(tabName) {
    if (tabName !== 'varieties' && editorView.hidden === false && !confirmLeaveEditor()) return;
    if (tabName !== 'varieties' && editorView.hidden === false) closeEditorWithoutConfirm();
    state.activeTab = tabName;
    appRoot.querySelectorAll('[data-admin-tab]').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.adminTab === tabName);
    });
    appRoot.querySelectorAll('[data-section]').forEach((section) => {
      section.hidden = section.dataset.section !== tabName;
    });
    if (tabName === 'settings') fillSettingsForm();
  }

  function closeEditorWithoutConfirm() {
    listView.hidden = false;
    editorView.hidden = true;
    state.editingId = null;
    state.editingVariety = null;
    setDirty(false);
    loadVarieties(true).catch(() => {});
  }

  function openNewEditor() {
    if (editorView.hidden === false && !confirmLeaveEditor()) return;
    state.editingId = null;
    state.editingVariety = null;
    varietyForm.reset();
    varietyForm.elements.in_stock.checked = true;
    appRoot.querySelector('[data-editor-title]').textContent = 'Новый сорт';
    appRoot.querySelector('[data-save-status]').textContent = '';
    appRoot.querySelector('[data-existing-photos-wrap]').hidden = true;
    appRoot.querySelector('[data-photo-before-save]').hidden = false;
    photoGrid.replaceChildren();
    switchTab('varieties');
    listView.hidden = true;
    editorView.hidden = false;
    setDirty(false);
    window.scrollTo({ top: 0, behavior: 'smooth' });
    varietyForm.elements.name.focus();
  }

  async function openEditEditor(id) {
    if (editorView.hidden === false && state.editingId !== id && !confirmLeaveEditor()) return;
    try {
      const data = await api(`/api/admin/varieties/${id}`);
      const v = data.variety;
      state.editingId = v.id;
      state.editingVariety = v;
      varietyForm.elements.name.value = v.name;
      varietyForm.elements.catalog_number.value = v.catalog_number || '';
      varietyForm.elements.description.value = v.description;
      varietyForm.elements.in_stock.checked = v.in_stock;
      appRoot.querySelector('[data-editor-title]').textContent = v.name;
      appRoot.querySelector('[data-save-status]').textContent = '';
      appRoot.querySelector('[data-existing-photos-wrap]').hidden = false;
      appRoot.querySelector('[data-photo-before-save]').hidden = true;
      renderPhotoGrid();
      switchTab('varieties');
      listView.hidden = true;
      editorView.hidden = false;
      setDirty(false);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (error) {
      showNotice(error.message, true);
    }
  }

  function renderPhotoGrid() {
    const photos = state.editingVariety?.photos || [];
    photoGrid.replaceChildren();
    photos.forEach((photo, index) => {
      const card = document.createElement('div');
      card.className = `admin-photo-card${index === 0 ? ' is-cover' : ''}`;
      card.dataset.photoCard = photo.id;
      card.innerHTML = `
        <div class="admin-photo-preview">
          <img src="${App.escapeHtml(photo.thumb)}" alt="Фото ${index + 1}" loading="lazy" width="320" height="400">
          ${index === 0 ? '<span class="cover-pill">Обложка</span>' : ''}
          <span class="photo-index-pill">${index + 1}</span>
        </div>
        <div class="admin-photo-actions">
          <div class="photo-move-row">
            <button type="button" class="photo-action-btn" data-photo-move="-1" data-photo-id="${photo.id}" aria-label="Переместить фото раньше" title="Переместить раньше"${index === 0 ? ' disabled' : ''}>← Раньше</button>
            <button type="button" class="photo-action-btn" data-photo-move="1" data-photo-id="${photo.id}" aria-label="Переместить фото позже" title="Переместить позже"${index === photos.length - 1 ? ' disabled' : ''}>Позже →</button>
          </div>
          ${index > 0 ? `<button type="button" class="photo-action-btn photo-cover-btn" data-photo-cover="${photo.id}">Сделать обложкой</button>` : ''}
          ${(confirmPhotoDeleteUntil.get(photo.id) || 0) > Date.now()
            ? `<button type="button" class="photo-action-btn photo-delete-btn is-confirming" data-photo-delete="${photo.id}">Нажмите ещё раз для удаления</button>`
            : `<button type="button" class="photo-action-btn photo-delete-btn" data-photo-delete="${photo.id}">Удалить фото</button>`}
        </div>`;
      photoGrid.appendChild(card);
    });
  }

  function updateFormFromVariety(v) {
    state.editingVariety = v;
    varietyForm.elements.name.value = v.name;
    varietyForm.elements.catalog_number.value = v.catalog_number || '';
    varietyForm.elements.description.value = v.description;
    varietyForm.elements.in_stock.checked = v.in_stock;
    appRoot.querySelector('[data-editor-title]').textContent = v.name;
    renderPhotoGrid();
    setDirty(false);
  }

  async function saveVariety(event) {
    event.preventDefault();
    const saveButton = appRoot.querySelector('[data-save-variety]');
    const status = appRoot.querySelector('[data-save-status]');
    const payload = {
      name: varietyForm.elements.name.value,
      catalog_number: varietyForm.elements.catalog_number.value,
      description: varietyForm.elements.description.value,
      in_stock: varietyForm.elements.in_stock.checked,
    };
    saveButton.disabled = true;
    status.textContent = 'Сохраняю…';
    try {
      const isNew = !state.editingId;
      const data = await api(isNew ? '/api/admin/varieties' : `/api/admin/varieties/${state.editingId}`, isNew ? 'POST' : 'PUT', payload);
      const v = data.variety;
      state.editingId = v.id;
      state.editingVariety = v;
      appRoot.querySelector('[data-existing-photos-wrap]').hidden = false;
      appRoot.querySelector('[data-photo-before-save]').hidden = true;
      renderPhotoGrid();
      appRoot.querySelector('[data-editor-title]').textContent = v.name;
      setDirty(false);
      status.textContent = 'Сохранено ✓';
      showNotice(isNew ? 'Сорт создан. Теперь можно добавить фотографии.' : 'Изменения сохранены и уже видны на сайте.');
      loadVarieties(false).catch(() => {});
      setTimeout(() => { status.textContent = ''; }, 3000);
    } catch (error) {
      status.textContent = '';
      showNotice(error.message, true, true);
    } finally {
      saveButton.disabled = false;
    }
  }

  function optimisticOrder(nextIds, previousPhotos) {
    const byId = new Map(previousPhotos.map((p) => [p.id, p]));
    const nextPhotos = nextIds.map((id) => byId.get(id)).filter(Boolean);
    state.editingVariety.photos = nextPhotos;
    renderPhotoGrid();
  }

  async function savePhotoOrder(photoIds) {
    const previousPhotos = [...state.editingVariety.photos];
    optimisticOrder(photoIds, previousPhotos);
    try {
      const data = await api(`/api/admin/varieties/${state.editingId}/photos/order`, 'PUT', { photo_ids: photoIds });
      state.editingVariety = data.variety;
      renderPhotoGrid();
      loadVarieties(false).catch(() => {});
      showNotice('Порядок фотографий сохранён');
    } catch (error) {
      state.editingVariety.photos = previousPhotos;
      renderPhotoGrid();
      showNotice(error.message, true, true);
    }
  }

  async function removePhoto(photoId) {
    try {
      const data = await api(`/api/admin/photos/${photoId}`, 'DELETE');
      state.editingVariety = data.variety;
      renderPhotoGrid();
      loadVarieties(false).catch(() => {});
      showNotice('Фотография удалена');
    } catch (error) {
      showNotice(error.message, true, true);
    }
  }

  async function shrinkForUpload(file) {
    if (!file.type.startsWith('image/') || file.size < 3.5 * 1024 * 1024 || !('createImageBitmap' in window)) return file;
    try {
      const bitmap = await createImageBitmap(file);
      const maxSide = 2400;
      const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
      if (scale === 1) { bitmap.close(); return file; }
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(bitmap.width * scale);
      canvas.height = Math.round(bitmap.height * scale);
      canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      bitmap.close();
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9));
      return blob && blob.size < file.size ? new File([blob], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: 'image/jpeg' }) : file;
    } catch (_) {
      return file;
    }
  }

  function uploadBatch(files, onProgress) {
    return new Promise((resolve, reject) => {
      const formData = new FormData();
      files.forEach((file) => formData.append('photos', file, file.name));
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `/api/admin/varieties/${state.editingId}/photos`);
      xhr.setRequestHeader('X-CSRF-Token', state.csrf);
      xhr.setRequestHeader('Accept', 'application/json');
      xhr.upload.addEventListener('progress', (event) => {
        if (event.lengthComputable) onProgress(event.loaded / event.total);
      });
      xhr.addEventListener('load', () => {
        let data = {};
        try { data = JSON.parse(xhr.responseText); } catch (_) {}
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else reject(new Error(data.error || `Ошибка загрузки (${xhr.status})`));
      });
      xhr.addEventListener('error', () => reject(new Error('Сеть недоступна во время загрузки фото')));
      xhr.send(formData);
    });
  }

  async function handleFiles(fileList) {
    if (state.busyPhotos) return;
    const originalFiles = Array.from(fileList || []).filter((f) => f.size > 0);
    photoInput.value = '';
    if (!state.editingId) {
      showNotice('Сначала сохраните сорт, затем добавьте фотографии.', true);
      return;
    }
    if (!originalFiles.length) return;
    if (originalFiles.length > 15) {
      showNotice('За один раз выберите не больше 15 фотографий.', true);
      return;
    }

    state.busyPhotos = true;
    photoInput.disabled = true;
    progressRow.hidden = false;
    progressBar.value = 0;
    progressText.textContent = 'Подготовка фото…';
    try {
      const prepared = [];
      for (let i = 0; i < originalFiles.length; i++) {
        prepared.push(await shrinkForUpload(originalFiles[i]));
        progressText.textContent = `Подготовка: ${i + 1} из ${originalFiles.length}`;
      }
      const batches = [];
      for (let i = 0; i < prepared.length; i += 5) batches.push(prepared.slice(i, i + 5));
      let lastData = null;
      for (let b = 0; b < batches.length; b++) {
        lastData = await uploadBatch(batches[b], (fraction) => {
          const total = (b + fraction) / batches.length;
          progressBar.value = Math.round(total * 100);
          progressText.textContent = `Загрузка: ${Math.round(total * 100)}%`;
        });
        state.editingVariety = lastData.variety;
        renderPhotoGrid();
      }
      progressBar.value = 100;
      progressText.textContent = 'Готово ✓';
      showNotice(`Загружено фото: ${originalFiles.length}. Первое фото используется как обложка.`);
      loadVarieties(false).catch(() => {});
      setTimeout(() => { progressRow.hidden = true; }, 1600);
    } catch (error) {
      showNotice(error.message, true, true);
      progressRow.hidden = true;
      try {
        const fresh = await api(`/api/admin/varieties/${state.editingId}`);
        state.editingVariety = fresh.variety;
        renderPhotoGrid();
      } catch (_) {}
    } finally {
      state.busyPhotos = false;
      photoInput.disabled = false;
    }
  }

  async function toggleAvailability(id, button) {
    const item = state.varieties.find((v) => v.id === id);
    if (!item) return;
    const nextValue = !item.in_stock;
    item.in_stock = nextValue;
    button.disabled = true;
    button.classList.toggle('is-out', !nextValue);
    button.setAttribute('aria-pressed', String(nextValue));
    button.textContent = nextValue ? 'В наличии' : 'Нет в наличии';
    try {
      await api(`/api/admin/varieties/${id}/availability`, 'PATCH', { in_stock: nextValue });
      showNotice(nextValue ? `«${item.name}» снова в наличии` : `Для «${item.name}» включено «Нет в наличии»`);
    } catch (error) {
      item.in_stock = !nextValue;
      renderList();
      showNotice(error.message, true, true);
    } finally {
      button.disabled = false;
    }
  }

  function fillSettingsForm() {
    if (!state.settings) return;
    ['site_name', 'telegram_url', 'whatsapp_url', 'instagram_url', 'max_url'].forEach((key) => {
      if (settingsForm.elements[key]) settingsForm.elements[key].value = state.settings[key] || '';
    });
    appRoot.querySelector('[data-admin-site-name]').textContent = state.settings.site_name || '';
  }

  async function loadSettings(fill = true) {
    const data = await api('/api/admin/settings');
    state.settings = data.settings;
    if (fill) fillSettingsForm();
  }

  loginForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submit = appRoot.querySelector('[data-login-submit]');
    submit.disabled = true;
    loginError.hidden = true;
    try {
      const data = await api('/api/admin/login', 'POST', {
        login: loginForm.elements.login.value,
        password: loginForm.elements.password.value,
      });
      state.csrf = data.csrf;
      loginForm.reset();
      await showPanel();
    } catch (error) {
      loginError.textContent = error.message;
      loginError.hidden = false;
    } finally {
      submit.disabled = false;
    }
  });

  appRoot.querySelector('[data-logout]').addEventListener('click', async () => {
    try { await api('/api/admin/logout', 'POST'); } catch (_) {}
    showLogin();
  });

  appRoot.querySelectorAll('[data-admin-tab]').forEach((button) => {
    button.addEventListener('click', () => switchTab(button.dataset.adminTab));
  });
  appRoot.querySelector('[data-new-variety]').addEventListener('click', openNewEditor);
  appRoot.querySelector('[data-editor-back]').addEventListener('click', () => {
    if (confirmLeaveEditor()) closeEditorWithoutConfirm();
  });
  adminSearch.addEventListener('input', renderList);
  if (adminSort) adminSort.addEventListener('change', renderList);
  varietyForm.addEventListener('input', () => setDirty(true));
  varietyForm.addEventListener('change', () => setDirty(true));
  varietyForm.addEventListener('submit', saveVariety);

  listContainer.addEventListener('click', async (event) => {
    const stockBtn = event.target.closest('[data-toggle-stock]');
    if (stockBtn) {
      toggleAvailability(Number(stockBtn.dataset.toggleStock), stockBtn);
      return;
    }
    const editBtn = event.target.closest('[data-edit-id]');
    if (editBtn) {
      openEditEditor(Number(editBtn.dataset.editId));
      return;
    }
    const deleteBtn = event.target.closest('[data-delete-id]');
    if (deleteBtn) {
      const id = Number(deleteBtn.dataset.deleteId);
      if ((confirmVarietyDeleteUntil.get(id) || 0) <= Date.now()) {
        const until = Date.now() + 4000;
        confirmVarietyDeleteUntil.set(id, until);
        renderList();
        setTimeout(() => {
          if ((confirmVarietyDeleteUntil.get(id) || 0) <= Date.now()) {
            confirmVarietyDeleteUntil.delete(id);
            renderList();
          }
        }, 4100);
        return;
      }
      confirmVarietyDeleteUntil.delete(id);
      try {
        await api(`/api/admin/varieties/${id}`, 'DELETE');
        state.varieties = state.varieties.filter((v) => v.id !== id);
        renderList();
        App.updateCartCount();
        showNotice('Сорт удалён с сайта');
      } catch (error) {
        showNotice(error.message, true, true);
      }
    }
  });

  photoInput.addEventListener('change', () => handleFiles(photoInput.files));
  ['dragenter', 'dragover'].forEach((type) => dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.add('is-dragging');
  }));
  ['dragleave', 'drop'].forEach((type) => dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.remove('is-dragging');
  }));
  dropzone.addEventListener('drop', (event) => handleFiles(event.dataTransfer.files));

  photoGrid.addEventListener('click', (event) => {
    const moveBtn = event.target.closest('[data-photo-move]');
    if (moveBtn) {
      const photos = state.editingVariety.photos;
      const ids = photos.map((p) => p.id);
      const index = ids.indexOf(moveBtn.dataset.photoId);
      const next = index + Number(moveBtn.dataset.photoMove);
      if (index >= 0 && next >= 0 && next < ids.length) {
        [ids[index], ids[next]] = [ids[next], ids[index]];
        savePhotoOrder(ids);
      }
      return;
    }
    const coverBtn = event.target.closest('[data-photo-cover]');
    if (coverBtn) {
      const ids = state.editingVariety.photos.map((p) => p.id).filter((id) => id !== coverBtn.dataset.photoCover);
      ids.unshift(coverBtn.dataset.photoCover);
      savePhotoOrder(ids);
      return;
    }
    const deleteBtn = event.target.closest('[data-photo-delete]');
    if (deleteBtn) {
      const id = deleteBtn.dataset.photoDelete;
      if ((confirmPhotoDeleteUntil.get(id) || 0) <= Date.now()) {
        confirmPhotoDeleteUntil.set(id, Date.now() + 4000);
        renderPhotoGrid();
        setTimeout(() => {
          if ((confirmPhotoDeleteUntil.get(id) || 0) <= Date.now()) {
            confirmPhotoDeleteUntil.delete(id);
            renderPhotoGrid();
          }
        }, 4100);
        return;
      }
      confirmPhotoDeleteUntil.delete(id);
      removePhoto(id);
    }
  });

  settingsForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = appRoot.querySelector('[data-settings-status]');
    const button = appRoot.querySelector('[data-save-settings]');
    button.disabled = true;
    status.textContent = 'Сохраняю…';
    try {
      const payload = {};
      ['site_name', 'telegram_url', 'whatsapp_url', 'instagram_url', 'max_url'].forEach((key) => { payload[key] = settingsForm.elements[key].value; });
      const data = await api('/api/admin/settings', 'PUT', payload);
      state.settings = data.settings;
      App.applySettings(data.settings);
      fillSettingsForm();
      status.textContent = 'Сохранено ✓';
      showNotice('Настройки применены на сайте в реальном времени');
      setTimeout(() => { status.textContent = ''; }, 3000);
    } catch (error) {
      status.textContent = '';
      showNotice(error.message, true, true);
    } finally {
      button.disabled = false;
    }
  });

  passwordForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = appRoot.querySelector('[data-password-status]');
    const current = passwordForm.elements.current_password.value;
    const next = passwordForm.elements.new_password.value;
    if (!current || !next) {
      status.textContent = 'Заполните оба поля пароля';
      return;
    }
    try {
      await api('/api/admin/password', 'POST', { current_password: current, new_password: next });
      passwordForm.reset();
      status.textContent = 'Пароль изменён ✓';
      showNotice('Новый пароль действует со следующего входа');
      setTimeout(() => { status.textContent = ''; }, 3500);
    } catch (error) {
      status.textContent = error.message;
    }
  });

  document.addEventListener('pelargonium:public-data', () => {
    if (panelView.hidden || state.busyPhotos) return;
    clearTimeout(liveRefreshTimer);
    liveRefreshTimer = setTimeout(() => {
      if (state.busyPhotos) return;
      loadVarieties(listView.hidden === false).catch(() => {});
    }, 700);
  });

  api('/api/admin/session')
    .then(async (data) => {
      if (data.authenticated) {
        state.csrf = data.csrf;
        await showPanel();
      } else {
        showLogin();
      }
    })
    .catch(() => showLogin('Не удалось связаться с сервером. Обновите страницу.'));
})();
