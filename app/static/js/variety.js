(() => {
  'use strict';

  const detail = document.querySelector('[data-variety-detail]');
  if (!detail) return;
  const slug = detail.dataset.slug;
  const gallery = detail.querySelector('[data-gallery]');
  const backLink = document.querySelector('[data-back-link]');
  let currentIndex = 0;
  let touchStartX = null;
  let lastVersion = Number(document.body.dataset.initialVersion) || 0;

  try {
    const savedBack = sessionStorage.getItem('catalog_back_url');
    if (savedBack && savedBack.startsWith('/') && !savedBack.startsWith('//')) backLink.href = savedBack;
  } catch (_) {}

  function photosFromDom() {
    const main = gallery.querySelector('[data-gallery-main]');
    if (!main) return [];
    const thumbs = [...gallery.querySelectorAll('[data-gallery-thumb]')].map((btn) => ({
      large: btn.dataset.large,
      width: Number(btn.dataset.width) || 1200,
      height: Number(btn.dataset.height) || 1500,
    }));
    if (!thumbs.length) {
      return [{ large: main.getAttribute('src'), width: Number(main.getAttribute('width')) || 1200, height: Number(main.getAttribute('height')) || 1500 }];
    }
    return thumbs;
  }

  let photos = photosFromDom();

  function iconChevron(direction) {
    const d = direction === 'left' ? 'm14.5 6-6 6 6 6' : 'm9.5 6 6 6-6 6';
    return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${d}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  function renderGallery(nextPhotos, title, outOfStock) {
    photos = nextPhotos || [];
    if (currentIndex >= photos.length) currentIndex = 0;
    const count = photos.length;
    const mainHtml = count
      ? `<img class="gallery-main-image" data-gallery-main src="${App.escapeHtml(photos[currentIndex].large)}" alt="${App.escapeHtml(title)} — фото ${currentIndex + 1}" width="${photos[currentIndex].width}" height="${photos[currentIndex].height}">`
      : '<div class="detail-empty-photo photo-placeholder" aria-hidden="true"></div>';
    const controls = count > 1 ? `
      <button type="button" class="gallery-arrow gallery-arrow-prev" data-gallery-prev aria-label="Предыдущее фото">${iconChevron('left')}</button>
      <button type="button" class="gallery-arrow gallery-arrow-next" data-gallery-next aria-label="Следующее фото">${iconChevron('right')}</button>
      <span class="gallery-counter" data-gallery-counter>${currentIndex + 1} / ${count}</span>` : '';
    const badge = outOfStock ? '<span class="stock-badge stock-badge-detail" data-stock-badge>Нет в наличии</span>' : '';
    const thumbs = count > 1 ? `<div class="gallery-thumbs" data-gallery-thumbs aria-label="Фотографии сорта">
      ${photos.map((p, i) => `<button type="button" class="gallery-thumb${i === currentIndex ? ' is-active' : ''}" data-gallery-thumb="${i}" data-large="${App.escapeHtml(p.large)}" data-width="${p.width}" data-height="${p.height}" aria-label="Показать фото ${i + 1}" aria-current="${i === currentIndex}"><img src="${App.escapeHtml(p.large.replace('_large.webp', '_thumb.webp'))}" alt="" width="72" height="72" loading="lazy" decoding="async"></button>`).join('')}
    </div>` : '';

    gallery.innerHTML = `<div class="gallery-stage" data-gallery-stage>${mainHtml}${badge}${controls}</div>${thumbs}`;
  }

  function showPhoto(index) {
    if (!photos.length) return;
    currentIndex = (index + photos.length) % photos.length;
    const photo = photos[currentIndex];
    const main = gallery.querySelector('[data-gallery-main]');
    const title = detail.querySelector('[data-variety-title]').textContent;
    main.src = photo.large;
    main.width = photo.width;
    main.height = photo.height;
    main.alt = `${title} — фото ${currentIndex + 1}`;
    const counter = gallery.querySelector('[data-gallery-counter]');
    if (counter) counter.textContent = `${currentIndex + 1} / ${photos.length}`;
    gallery.querySelectorAll('[data-gallery-thumb]').forEach((btn, i) => {
      btn.classList.toggle('is-active', i === currentIndex);
      btn.setAttribute('aria-current', i === currentIndex ? 'true' : 'false');
    });
  }

  gallery.addEventListener('click', (event) => {
    if (event.target.closest('[data-gallery-prev]')) showPhoto(currentIndex - 1);
    if (event.target.closest('[data-gallery-next]')) showPhoto(currentIndex + 1);
    const thumb = event.target.closest('[data-gallery-thumb]');
    if (thumb) showPhoto(Number(thumb.dataset.galleryThumb));
  });

  gallery.addEventListener('touchstart', (event) => {
    if (event.target.closest('[data-gallery-stage]') && event.touches.length === 1) {
      touchStartX = event.touches[0].clientX;
    }
  }, { passive: true });

  gallery.addEventListener('touchend', (event) => {
    if (touchStartX === null || !photos.length) return;
    const endX = event.changedTouches[0].clientX;
    if (Math.abs(endX - touchStartX) > 45) showPhoto(currentIndex + (endX < touchStartX ? 1 : -1));
    touchStartX = null;
  }, { passive: true });

  document.addEventListener('keydown', (event) => {
    if (['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
    if (event.key === 'ArrowLeft' && photos.length > 1) showPhoto(currentIndex - 1);
    if (event.key === 'ArrowRight' && photos.length > 1) showPhoto(currentIndex + 1);
  });

  function applyVariety(variety, version) {
    if (version) lastVersion = Math.max(lastVersion, version);
    detail.querySelector('[data-variety-title]').textContent = variety.name;
    const numberEl = detail.querySelector('[data-variety-number]');
    if (numberEl) {
      numberEl.hidden = !variety.show_number;
      numberEl.textContent = variety.show_number ? `№ ${variety.catalog_number}` : '';
    }
    document.title = `${variety.name} — ${document.querySelector('[data-site-name]')?.textContent || 'Пеларгонии'}`;
    const note = detail.querySelector('[data-availability-note]');
    note.textContent = variety.in_stock ? 'Есть в наличии' : 'Сейчас нет в наличии';
    note.classList.toggle('is-out', !variety.in_stock);
    const button = detail.querySelector('[data-add-button]');
    button.dataset.addButton = String(variety.id);
    button.dataset.available = variety.in_stock ? '1' : '0';
    App.updateAddButtons(detail);

    const desc = detail.querySelector('[data-variety-description]');
    desc.replaceChildren();
    const parts = variety.description.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
    const descBlock = detail.querySelector('[data-description-block]');
    if (descBlock) descBlock.hidden = parts.length === 0;
    parts.forEach((paragraph) => {
      const p = document.createElement('p');
      p.textContent = paragraph;
      desc.appendChild(p);
    });

    const currentLarge = photos[currentIndex]?.large;
    renderGallery(variety.photos, variety.name, !variety.in_stock);
    if (currentLarge) {
      const restored = variety.photos.findIndex((p) => p.large === currentLarge);
      if (restored >= 0) showPhoto(restored);
    }
  }

  document.addEventListener('pelargonium:public-data', (event) => {
    const version = event.detail.version;
    if (!version || version <= lastVersion) return;
    if (document.body.dataset.staticSite === '1') {
      const found = (event.detail.varieties || []).find((item) => item.slug === slug);
      App.setVersion(version);
      if (found) {
        applyVariety(found, version);
      } else {
        const rootHref = document.body.dataset.rootHref || '../../';
        window.location.href = new URL('index.html', new URL(rootHref, window.location.href).href).href;
      }
      return;
    }
    fetch(`/api/varieties/${encodeURIComponent(slug)}`, { cache: 'no-store' })
      .then((r) => {
        if (r.status === 404) {
          window.location.href = '/';
          return null;
        }
        return r.json();
      })
      .then((data) => {
        if (!data || data.version <= lastVersion) return;
        App.setVersion(data.version);
        applyVariety(data.variety, data.version);
      })
      .catch(() => {});
  });
})();
