(() => {
  'use strict';

  const STORAGE_KEY = 'pelargonium_my_list_v1';
  const isStatic = document.body?.dataset.staticSite === '1';

  function staticRootUrl(relativePath) {
    const rootHref = document.body.dataset.rootHref || './';
    const rootUrl = new URL(rootHref, window.location.href).href;
    return new URL(relativePath, rootUrl).href;
  }

  function loadPublicData() {
    const url = isStatic ? staticRootUrl('data/catalog.json') : '/api/public/bootstrap';
    return fetch(url, { cache: isStatic ? 'no-cache' : 'no-store', credentials: isStatic ? 'omit' : 'same-origin' })
      .then((response) => {
        if (!response.ok) throw new Error('Не удалось получить данные каталога');
        return response.json();
      });
  }
  let lastVersion = Number(document.body?.dataset.initialVersion) || null;
  let refreshPromise = null;
  let toastTimer = null;

  function escapeHtml(value) {
    return String(value ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  function getIds() {
    try {
      const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
      if (!Array.isArray(parsed)) return [];
      return [...new Set(parsed.map(Number).filter((n) => Number.isInteger(n) && n > 0))];
    } catch (_) {
      return [];
    }
  }

  function saveIds(ids) {
    const clean = [...new Set(ids.map(Number).filter((n) => Number.isInteger(n) && n > 0))];
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(clean));
    } catch (_) {
      showToast('Не удалось сохранить список в этом браузере');
    }
    updateCartCount(true);
    updateAddButtons();
    document.dispatchEvent(new CustomEvent('cart:change'));
  }

  function has(id) {
    return getIds().includes(Number(id));
  }

  function add(id) {
    const ids = getIds();
    if (!ids.includes(Number(id))) saveIds([...ids, Number(id)]);
  }

  function remove(id) {
    saveIds(getIds().filter((item) => item !== Number(id)));
  }

  function clear() {
    saveIds([]);
  }

  function updateCartCount(animate = false) {
    const count = getIds().length;
    document.querySelectorAll('[data-cart-count]').forEach((badge) => {
      badge.textContent = String(count);
      if (animate) {
        badge.classList.remove('is-bumped');
        void badge.offsetWidth;
        badge.classList.add('is-bumped');
      }
    });
  }

  function updateAddButtons(root = document) {
    root.querySelectorAll('[data-add-button]').forEach((button) => {
      const id = Number(button.dataset.addButton);
      const available = button.dataset.available !== '0';
      const added = has(id);
      button.disabled = !available;
      button.classList.toggle('is-added', added && available);
      if (!available) {
        button.textContent = 'Нет в наличии';
      } else if (added) {
        button.textContent = 'Добавлено ✓';
        button.title = 'Открыть «Мой список»';
      } else {
        button.textContent = button.dataset.labelAdd || 'В корзину';
        button.removeAttribute('title');
      }
    });
  }

  function showToast(message) {
    const region = document.querySelector('[data-toast-region]');
    if (!region) return;
    clearTimeout(toastTimer);
    region.replaceChildren();
    const item = document.createElement('div');
    item.className = 'toast';
    item.textContent = message;
    region.appendChild(item);
    requestAnimationFrame(() => item.classList.add('is-visible'));
    toastTimer = setTimeout(() => {
      item.classList.remove('is-visible');
      setTimeout(() => item.remove(), 220);
    }, 2800);
  }

  function cardHtml(v) {
    const photo = v.cover
      ? `<img src="${escapeHtml(v.cover.card)}" srcset="${escapeHtml(v.cover.card)} 720w, ${escapeHtml(v.cover.large)} 1600w" sizes="(max-width: 700px) 46vw, (max-width: 1100px) 30vw, 280px" width="${v.cover.width}" height="${v.cover.height}" loading="lazy" decoding="async" alt="${escapeHtml(v.name)}">`
      : '<div class="photo-placeholder card-empty-photo" aria-hidden="true"><svg class="icon" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="8.5" cy="9.5" r="1.5" fill="currentColor"/><path d="m4 18 5-5 3.5 3.5L16 13l4 5" fill="none" stroke="currentColor" stroke-width="1.6"/></svg></div>';
    const badge = v.in_stock ? '' : '<span class="stock-badge" data-stock-badge>Нет в наличии</span>';
    const buttonLabel = v.in_stock ? 'В корзину' : 'Нет в наличии';
    const numHtml = v.show_number ? `<span class="card-number">№ ${escapeHtml(v.catalog_number)}</span>` : '';
    return `<article class="variety-card" data-variety-card="${v.id}" data-in-stock="${v.in_stock ? '1' : '0'}">
      <div class="card-media">
        <a href="${escapeHtml(v.url)}" class="card-photo-link" data-card-link>${photo}</a>
        ${badge}
      </div>
      <div class="card-body">
        <h2 class="card-title">${numHtml}<a href="${escapeHtml(v.url)}" data-card-title>${escapeHtml(v.name)}</a></h2>
        <button type="button" class="btn btn-card" data-add-button="${v.id}" data-label-add="В корзину" data-available="${v.in_stock ? '1' : '0'}"${v.in_stock ? '' : ' disabled'}>${buttonLabel}</button>
      </div>
    </article>`;
  }

  function applySettings(settings) {
    if (!settings) return;
    document.querySelectorAll('[data-site-name]').forEach((el) => {
      el.textContent = settings.site_name;
    });
    if (document.body.classList.contains('catalog-page')) {
      document.title = `Каталог сортов — ${settings.site_name}`;
    } else if (document.body.classList.contains('my-list-page')) {
      document.title = `Мой список — ${settings.site_name}`;
    }
    ['telegram', 'whatsapp', 'instagram', 'max'].forEach((key) => {
      document.querySelectorAll(`[data-messenger-link="${key}"]`).forEach((link) => {
        link.href = settings[`${key}_url`];
      });
    });
  }

  function setVersion(version) {
    if (Number.isInteger(version)) lastVersion = version;
  }

  function refreshPublicData() {
    if (refreshPromise) return refreshPromise;
    refreshPromise = loadPublicData()
      .then((data) => {
        lastVersion = data.version;
        const validIds = new Set((data.varieties || []).map((v) => v.id));
        const currentIds = getIds();
        const cleanIds = currentIds.filter((id) => validIds.has(id));
        if (cleanIds.length !== currentIds.length) saveIds(cleanIds);
        applySettings(data.settings);
        document.dispatchEvent(new CustomEvent('pelargonium:public-data', { detail: data }));
        return data;
      })
      .catch(() => null)
      .finally(() => { refreshPromise = null; });
    return refreshPromise;
  }

  function checkLiveVersion() {
    if (document.visibilityState !== 'visible') return;
    const url = isStatic ? staticRootUrl('data/catalog.json') : '/api/public/version';
    fetch(url, { cache: isStatic ? 'no-cache' : 'no-store', credentials: isStatic ? 'omit' : 'same-origin' })
      .then((r) => r.ok ? r.json() : null)
      .then((data) => {
        if (!data || !Number.isInteger(data.version)) return;
        if (lastVersion === null || data.version !== lastVersion) {
          refreshPublicData();
        }
      })
      .catch(() => {});
  }

  function connectLiveUpdates() {
    setInterval(checkLiveVersion, isStatic ? 15000 : 2000);
    document.addEventListener('visibilitychange', checkLiveVersion);
  }

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-add-button]');
    if (button && !button.disabled) {
      const id = Number(button.dataset.addButton);
      if (has(id)) {
        window.location.href = isStatic ? staticRootUrl('my-list/') : '/my-list';
        return;
      }
      add(id);
      showToast('Сорт добавлен в «Мой список»');
      return;
    }
    const cardLink = event.target.closest('[data-card-link]');
    if (cardLink) {
      try {
        sessionStorage.setItem('catalog_back_url', window.location.pathname + window.location.search);
      } catch (_) {}
    }
  });

  window.addEventListener('storage', (event) => {
    if (event.key === STORAGE_KEY) {
      updateCartCount();
      updateAddButtons();
      document.dispatchEvent(new CustomEvent('cart:change'));
    }
  });

  document.addEventListener('DOMContentLoaded', () => {
    updateCartCount();
    updateAddButtons();
    connectLiveUpdates();
  });

  window.App = {
    cart: { getIds, add, remove, clear, has },
    escapeHtml,
    cardHtml,
    showToast,
    applySettings,
    updateAddButtons,
    updateCartCount,
    setVersion,
    loadPublicData,
    refreshPublicData,
    notifyCartChanged() {
      updateCartCount();
      updateAddButtons();
      document.dispatchEvent(new CustomEvent('cart:change'));
    },
  };
})();
