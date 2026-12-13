from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.dependencies import get_current_user, get_db_session
from app.db.models import Item, User
from app.db.repository import Repository

router = APIRouter(tags=["Web UI"])

HTML_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>SaveNow — Медиатека</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #090a0f;
      --card-bg: #14161f;
      --card-hover: #1a1e2b;
      --border: #232738;
      --accent: #6366f1;
      --accent-glow: rgba(99, 102, 241, 0.25);
      --text: #f3f4f6;
      --text-muted: #9ca3af;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
      background-color: var(--bg);
      color: var(--text);
      min-height: 100vh;
      padding-bottom: 60px;
    }
    header {
      position: sticky;
      top: 0;
      z-index: 100;
      backdrop-filter: blur(16px);
      background: rgba(9, 10, 15, 0.85);
      border-bottom: 1px solid var(--border);
      padding: 16px 32px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 20px;
    }
    .logo {
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 20px;
      font-weight: 700;
      color: #fff;
      text-decoration: none;
    }
    .logo-badge {
      background: linear-gradient(135deg, #6366f1, #a855f7);
      width: 32px;
      height: 32px;
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 16px;
    }
    .search-box {
      flex: 1;
      max-width: 480px;
      position: relative;
    }
    .search-box input {
      width: 100%;
      background: #14161f;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 16px 10px 38px;
      color: #fff;
      font-size: 14px;
      outline: none;
      transition: all 0.2s ease;
    }
    .search-box input:focus {
      border-color: var(--accent);
      box-shadow: 0 0 0 3px var(--accent-glow);
    }
    .search-icon {
      position: absolute;
      left: 12px;
      top: 50%;
      transform: translateY(-50%);
      color: var(--text-muted);
      font-size: 14px;
    }
    .nav-links {
      display: flex;
      gap: 12px;
      align-items: center;
    }
    .btn {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 8px 16px;
      border-radius: 8px;
      font-size: 13px;
      font-weight: 600;
      text-decoration: none;
      transition: all 0.2s ease;
      cursor: pointer;
    }
    .btn-secondary {
      background: #1e2230;
      color: var(--text);
      border: 1px solid var(--border);
    }
    .btn-secondary:hover {
      background: #282d40;
    }
    .btn-primary {
      background: var(--accent);
      color: #fff;
      border: none;
    }
    .btn-primary:hover {
      opacity: 0.9;
    }
    .container {
      max-width: 1400px;
      margin: 0 auto;
      padding: 24px 32px;
    }
    .stats-bar {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 16px;
      margin-bottom: 28px;
    }
    .stat-card {
      background: var(--card-bg);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px 20px;
    }
    .stat-card .label {
      font-size: 13px;
      color: var(--text-muted);
      margin-bottom: 6px;
    }
    .stat-card .value {
      font-size: 24px;
      font-weight: 700;
      color: #fff;
    }
    .filter-tabs {
      display: flex;
      gap: 8px;
      margin-bottom: 24px;
      border-bottom: 1px solid var(--border);
      padding-bottom: 12px;
    }
    .tab {
      padding: 8px 16px;
      border-radius: 8px;
      font-size: 14px;
      font-weight: 500;
      color: var(--text-muted);
      background: transparent;
      border: none;
      cursor: pointer;
      transition: all 0.2s;
    }
    .tab.active, .tab:hover {
      color: #fff;
      background: #1e2230;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
      gap: 24px;
    }
    .card {
      background: var(--card-bg);
      border: 1px solid var(--border);
      border-radius: 16px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      transition: transform 0.2s, box-shadow 0.2s;
    }
    .card:hover {
      transform: translateY(-4px);
      box-shadow: 0 12px 24px rgba(0,0,0,0.4);
      border-color: #353b52;
    }
    .media-container {
      position: relative;
      background: #000;
      width: 100%;
      aspect-ratio: 4/5;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    .media-container video, .media-container img {
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }
    .badge {
      position: absolute;
      top: 12px;
      left: 12px;
      padding: 4px 10px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      backdrop-filter: blur(8px);
      background: rgba(0, 0, 0, 0.6);
      color: #fff;
      border: 1px solid rgba(255, 255, 255, 0.15);
      z-index: 2;
    }
    .card-body {
      padding: 16px 18px;
      flex: 1;
      display: flex;
      flex-direction: column;
    }
    .card-title {
      font-size: 15px;
      font-weight: 600;
      color: #fff;
      line-height: 1.4;
      margin-bottom: 8px;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }
    .card-meta {
      font-size: 12px;
      color: var(--text-muted);
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-top: auto;
      padding-top: 12px;
      border-top: 1px solid rgba(255, 255, 255, 0.06);
    }
    .card-actions {
      display: flex;
      gap: 8px;
      margin-top: 12px;
    }
    .empty-state {
      text-align: center;
      padding: 80px 20px;
      color: var(--text-muted);
    }
  </style>
</head>
<body>
  <header>
    <a href="/" class="logo">
      <div class="logo-badge">⚡</div>
      <span>SaveNow</span>
    </a>
    <div class="search-box">
      <span class="search-icon">🔍</span>
      <input type="text" id="searchInput" placeholder="Поиск по названию или описанию..." oninput="filterItems()">
    </div>
    <div class="nav-links">
      <a href="/docs" target="_blank" class="btn btn-secondary">API Docs (Swagger)</a>
      <a href="https://t.me/savenow4later_bot" target="_blank" class="btn btn-primary">✈️ Открыть бота</a>
    </div>
  </header>

  <div class="container">
    <div class="stats-bar" id="statsBar">
      <div class="stat-card">
        <div class="label">Всего материалов</div>
        <div class="value" id="statTotalItems">...</div>
      </div>
      <div class="stat-card">
        <div class="label">Общий объём</div>
        <div class="value" id="statTotalSize">...</div>
      </div>
      <div class="stat-card">
        <div class="label">Видеоролики</div>
        <div class="value" id="statVideos">...</div>
      </div>
      <div class="stat-card">
        <div class="label">Фотографии</div>
        <div class="value" id="statPhotos">...</div>
      </div>
    </div>

    <div class="filter-tabs">
      <button class="tab active" onclick="setTab('all', this)">Все материалы</button>
      <button class="tab" onclick="setTab('video', this)">🎬 Видео</button>
      <button class="tab" onclick="setTab('photo', this)">🖼 Фото</button>
    </div>

    <div class="grid" id="itemsGrid">
      <!-- Cards rendered here via JS -->
    </div>
  </div>

  <script>
    let allItems = [];
    let currentFilter = 'all';

    async function loadData() {
      try {
        const res = await fetch('/api/v1/items?limit=100');
        const data = await res.json();
        allItems = data.items || [];
        updateStats();
        renderGrid();
      } catch (e) {
        console.error('Failed to load items:', e);
      }
    }

    function updateStats() {
      const total = allItems.length;
      const totalBytes = allItems.reduce((acc, it) => acc + (it.file_size || 0), 0);
      const videos = allItems.filter(it => it.item_type === 'video').length;
      const photos = allItems.filter(it => it.item_type === 'photo').length;

      document.getElementById('statTotalItems').textContent = total;
      document.getElementById('statTotalSize').textContent = (totalBytes / (1024 * 1024)).toFixed(1) + ' МБ';
      document.getElementById('statVideos').textContent = videos;
      document.getElementById('statPhotos').textContent = photos;
    }

    function setTab(type, el) {
      currentFilter = type;
      document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
      el.classList.add('active');
      renderGrid();
    }

    function filterItems() {
      renderGrid();
    }

    function renderGrid() {
      const query = document.getElementById('searchInput').value.toLowerCase().trim();
      const grid = document.getElementById('itemsGrid');

      const filtered = allItems.filter(it => {
        const matchesType = (currentFilter === 'all') || (it.item_type === currentFilter);
        const matchesSearch = !query || 
          (it.title && it.title.toLowerCase().includes(query)) || 
          (it.description && it.description.toLowerCase().includes(query)) ||
          (it.source_platform && it.source_platform.toLowerCase().includes(query));
        return matchesType && matchesSearch;
      });

      if (filtered.length === 0) {
        grid.innerHTML = '<div class="empty-state"><h3>Ничего не найдено</h3><p>Попробуйте изменить запрос или отправьте ссылку боту @savenow4later_bot</p></div>';
        return;
      }

      grid.innerHTML = filtered.map(it => {
        const isVideo = it.item_type === 'video';
        const sizeMb = (it.file_size / (1024 * 1024)).toFixed(2);
        const mediaHtml = isVideo
          ? `<video controls playsinline preload="metadata" poster="${it.thumb_url || ''}">
               <source src="${it.media_url}" type="${it.mime_type}">
             </video>`
          : `<img src="${it.media_url}" loading="lazy" alt="${it.title || ''}">`;

        const badgeLabel = it.source_platform ? it.source_platform.toUpperCase() : 'MEDIA';

        return `
          <div class="card">
            <div class="media-container">
              <div class="badge">${badgeLabel}</div>
              ${mediaHtml}
            </div>
            <div class="card-body">
              <h3 class="card-title">${it.title || 'Без названия'}</h3>
              <div class="card-meta">
                <span>💾 ${sizeMb} МБ</span>
                <span>📅 ${new Date(it.created_at).toLocaleDateString('ru-RU')}</span>
              </div>
              <div class="card-actions">
                <a href="${it.media_url}" download class="btn btn-secondary" style="flex:1; justify-content:center;">⬇️ Скачать</a>
                ${it.source_url ? `<a href="${it.source_url}" target="_blank" class="btn btn-secondary" style="flex:1; justify-content:center;">🔗 Источник</a>` : ''}
              </div>
            </div>
          </div>
        `;
      }).join('');
    }

    loadData();
  </script>
</body>
</html>
"""


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
@router.get("/gallery", response_class=HTMLResponse, include_in_schema=False)
async def serve_gallery():
    """Serve the interactive visual web gallery."""
    return HTMLResponse(content=HTML_PAGE)
