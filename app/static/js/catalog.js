(() => {
  'use strict';

  const grid = document.querySelector('[data-catalog-grid]');
  const empty = document.querySelector('[data-catalog-empty]');
  const searchInput = document.getElementById('catalog-search');
  const stockToggle = document.getElementById('only-stock');
  const resetButton = document.querySelector('[data-reset-filters]');
  const groupButtons = [...document.querySelectorAll('[data-group-mode]')];
  if (!grid || !searchInput || !stockToggle) return;

  const params = new URLSearchParams(window.location.search);
  let varieties = [];
  let search = params.get('q') || '';
  let onlyStock = params.get('only_in_stock') === '1';
  let groupMode = params.get('group') === 'number' ? 'number' : 'name';
  let loaded = false;
  searchInput.value = search;
  stockToggle.checked = onlyStock;

  function compareStr(a, b) {
    return a < b ? -1 : a > b ? 1 : 0;
  }

  function numberParts(value) {
    const match = (value || '').match(/\d+/);
    return match ? [0, Number(match[0])] : [1, 0];
  }

  function compareNumberItems(a, b) {
    const na = numberParts(a.catalog_number);
    const nb = numberParts(b.catalog_number);
    return na[0] - nb[0] || na[1] - nb[1]
      || compareStr((a.catalog_number || '').toLocaleLowerCase('ru'), (b.catalog_number || '').toLocaleLowerCase('ru'))
      || compareStr(a.name.toLocaleLowerCase('ru'), b.name.toLocaleLowerCase('ru'));
  }

  function filtered() {
    const needle = search.trim().replace(/^№/, '').trim().toLocaleLowerCase('ru');
    const compactNeedle = needle.replace(/\s+/g, '');
    return varieties.filter((v) => {
      if (onlyStock && !v.in_stock) return false;
      if (!needle) return true;
      const num = (v.catalog_number || '').toLocaleLowerCase('ru');
      return v.name.toLocaleLowerCase('ru').includes(needle)
        || num.includes(needle)
        || (compactNeedle && num.replace(/\s+/g, '').includes(compactNeedle));
    });
  }

  function grouped(items) {
    if (groupMode === 'number') {
      const buckets = new Map();
      items.forEach((v) => {
        const parts = numberParts(v.catalog_number);
        const start = parts[0] === 0 ? Math.floor(parts[1] / 10) * 10 : null;
        const key = start === null ? 'none' : start;
        if (!buckets.has(key)) {
          buckets.set(key, {
            start,
            label: start === null ? 'Без номера' : `№ ${start}–${start + 9}`,
            members: [],
          });
        }
        buckets.get(key).members.push(v);
      });
      const sortedBuckets = [...buckets.values()].sort((a, b) => {
        if (a.start === null) return 1;
        if (b.start === null) return -1;
        return a.start - b.start;
      });
      sortedBuckets.forEach((b) => b.members.sort(compareNumberItems));
      return sortedBuckets;
    }

    const buckets = new Map();
    items.forEach((v) => {
      const s = v.name.trim();
      const ch = s && s[0].toLocaleUpperCase('ru').match(/[A-ZА-ЯЁ]/i) ? s[0].toLocaleUpperCase('ru') : '№';
      if (!buckets.has(ch)) buckets.set(ch, []);
      buckets.get(ch).push(v);
    });
    return [...buckets.entries()]
      .sort((a, b) => {
        if (a[0] === '№') return 1;
        if (b[0] === '№') return -1;
        return compareStr(a[0].toLocaleLowerCase('ru'), b[0].toLocaleLowerCase('ru'));
      })
      .map(([label, members]) => ({
        label,
        members: members.sort((a, b) => compareStr(a.name.toLocaleLowerCase('ru'), b.name.toLocaleLowerCase('ru'))),
      }));
  }

  function syncGroupButtons() {
    groupButtons.forEach((btn) => {
      const active = btn.dataset.groupMode === groupMode;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', String(active));
    });
  }

  function syncUrl() {
    const next = new URLSearchParams();
    if (search.trim()) next.set('q', search.trim());
    if (onlyStock) next.set('only_in_stock', '1');
    if (groupMode === 'number') next.set('group', 'number');
    const query = next.toString();
    history.replaceState(null, '', window.location.pathname + (query ? `?${query}` : ''));
  }

  function render() {
    syncGroupButtons();
    if (!loaded) return;
    const items = filtered();
    if (!items.length) {
      grid.innerHTML = '';
      grid.hidden = true;
      empty.hidden = false;
      return;
    }
    let html = '';
    grouped(items).forEach((group) => {
      html += `<div class="catalog-group-heading"><h2>${App.escapeHtml(group.label)}</h2></div>`;
      html += group.members.map((v) => App.cardHtml(v)).join('');
    });
    grid.innerHTML = html;
    grid.hidden = false;
    empty.hidden = true;
    App.updateAddButtons(grid);
    syncGroupButtons();
  }

  function applyData(data) {
    varieties = data.varieties || [];
    loaded = true;
    App.setVersion(data.version);
    App.applySettings(data.settings);
    render();
  }

  searchInput.addEventListener('input', () => {
    search = searchInput.value;
    syncUrl();
    render();
  });

  stockToggle.addEventListener('change', () => {
    onlyStock = stockToggle.checked;
    syncUrl();
    render();
  });

  groupButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      groupMode = btn.dataset.groupMode === 'number' ? 'number' : 'name';
      syncGroupButtons();
      syncUrl();
      render();
    });
  });

  if (resetButton) {
    resetButton.addEventListener('click', () => {
      search = '';
      onlyStock = false;
      searchInput.value = '';
      stockToggle.checked = false;
      syncUrl();
      render();
      searchInput.focus();
    });
  }

  document.addEventListener('pelargonium:public-data', (event) => applyData(event.detail));

  syncGroupButtons();
  render();

  App.loadPublicData()
    .then(applyData)
    .catch(() => {
      const count = grid.querySelectorAll('[data-variety-card]').length;
      empty.hidden = count > 0;
    });
})();
