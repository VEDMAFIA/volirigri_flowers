(() => {
  'use strict';

  const root = document.querySelector('[data-my-list-root]');
  const template = document.querySelector('[data-list-item-template]');
  if (!root || !template) return;

  let allVarieties = [];
  let loaded = false;
  let clearArmed = false;
  let clearTimer = null;

  function selectedItems() {
    const byId = new Map(allVarieties.map((v) => [v.id, v]));
    return App.cart.getIds().map((id) => byId.get(id)).filter(Boolean);
  }

  function pruneDeleted() {
    if (!loaded) return;
    const validIds = new Set(allVarieties.map((v) => v.id));
    const current = App.cart.getIds();
    const clean = current.filter((id) => validIds.has(id));
    if (clean.length !== current.length) {
      localStorage.setItem('pelargonium_my_list_v1', JSON.stringify(clean));
      App.notifyCartChanged();
    }
  }

  function render() {
    pruneDeleted();
    const items = selectedItems();
    root.replaceChildren();

    if (!items.length) {
      const box = document.createElement('div');
      box.className = 'empty-state';
      box.innerHTML = '<p class="empty-title">В списке пока пусто</p><p>Открывайте сорта в каталоге и нажимайте «В корзину» — сюда соберутся понравившиеся пеларгонии.</p><a href="/" class="btn btn-primary">Перейти в каталог</a>';
      root.appendChild(box);
      return;
    }

    const toolbar = document.createElement('div');
    toolbar.className = 'list-toolbar';
    toolbar.innerHTML = `<p class="list-note">Названия можно скопировать и отправить в любом мессенджере.</p>
      <div class="list-actions">
        <button type="button" class="btn btn-primary" data-copy-list>Скопировать список</button>
        <button type="button" class="btn btn-secondary" data-clear-list>Очистить список</button>
      </div>`;
    root.appendChild(toolbar);

    const list = document.createElement('ul');
    list.className = 'list-rows';
    items.forEach((item) => {
      const fragment = template.content.cloneNode(true);
      const link = fragment.querySelector('[data-item-link]');
      const titleLink = fragment.querySelector('[data-item-title-link]');
      const thumbBox = fragment.querySelector('[data-item-thumb]');
      link.href = item.url;
      titleLink.href = item.url;
      titleLink.textContent = item.name;
      if (item.cover) {
        const img = document.createElement('img');
        img.src = item.cover.thumb;
        img.alt = '';
        img.width = 76;
        img.height = 88;
        img.loading = 'lazy';
        thumbBox.appendChild(img);
      }
      const note = fragment.querySelector('[data-item-note]');
      if (!item.in_stock) {
        note.textContent = 'Сейчас нет в наличии';
        note.classList.add('is-out');
      } else {
        note.remove();
      }
      fragment.querySelector('[data-remove-item]').addEventListener('click', () => {
        App.cart.remove(item.id);
        render();
      });
      list.appendChild(fragment);
    });
    root.appendChild(list);

    toolbar.querySelector('[data-copy-list]').addEventListener('click', (e) => copyList(items, e.currentTarget));
    toolbar.querySelector('[data-clear-list]').addEventListener('click', (e) => clearList(e.currentTarget));
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.className = 'clipboard-fallback';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    if (!ok) throw new Error('Не удалось скопировать');
  }

  async function copyList(items, button) {
    const text = items.map((v, i) => `${i + 1}. ${v.name}`).join('\n');
    try {
      await copyText(text);
      button.textContent = 'Скопировано ✓';
      App.showToast('Список скопирован в буфер обмена');
      setTimeout(() => { button.textContent = 'Скопировать список'; }, 2200);
    } catch (_) {
      App.showToast('Браузер не разрешил копирование — выделите названия вручную');
    }
  }

  function clearList(button) {
    if (!clearArmed) {
      clearArmed = true;
      button.textContent = 'Нажмите ещё раз для очистки';
      clearTimeout(clearTimer);
      clearTimer = setTimeout(() => {
        clearArmed = false;
        if (button.isConnected) button.textContent = 'Очистить список';
      }, 4000);
      return;
    }
    clearTimeout(clearTimer);
    clearArmed = false;
    App.cart.clear();
    render();
    App.showToast('Список очищен');
  }

  function applyData(data) {
    allVarieties = data.varieties || [];
    loaded = true;
    App.setVersion(data.version);
    App.applySettings(data.settings);
    render();
  }

  document.addEventListener('pelargonium:public-data', (event) => applyData(event.detail));
  document.addEventListener('cart:change', () => { if (loaded) render(); });

  fetch('/api/public/bootstrap', { cache: 'no-store' })
    .then((r) => r.json())
    .then(applyData)
    .catch(() => {
      root.innerHTML = '<div class="empty-state"><p class="empty-title">Не удалось загрузить сорта</p><p>Обновите страницу через минуту.</p></div>';
    });
})();
