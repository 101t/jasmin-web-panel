(function () {
    'use strict';

    const navigation = document.getElementById('accordionSidebar');
    const content = document.getElementById('content-wrapper');
    const openNav = document.getElementById('sidebar-open');
    const closeNav = document.getElementById('sidebar-close');
    const overlay = document.getElementById('sidebar-overlay');
    const mobile = window.matchMedia('(max-width: 767px)');

    function setDrawer(open) {
        navigation.classList.toggle('mobile-open', open);
        document.body.classList.toggle('mobile-nav-open', open);
        openNav.setAttribute('aria-expanded', String(open));
        overlay.hidden = !open;
        navigation.inert = mobile.matches && !open;
        content.inert = open;
        if (open) closeNav.focus();
    }

    function closeDrawer() {
        setDrawer(false);
        openNav.focus();
    }

    openNav.addEventListener('click', () => setDrawer(true));
    closeNav.addEventListener('click', closeDrawer);
    overlay.addEventListener('click', closeDrawer);
    mobile.addEventListener('change', () => setDrawer(false));
    setDrawer(false);

    // Remember the desktop collapse choice across page loads (sb-admin only toggles a class).
    const KEY = 'panel.sidebar.collapsed';
    function applyCollapsed(on) {
        navigation.classList.toggle('toggled', on);
        document.body.classList.toggle('sidebar-toggled', on);
    }
    try { applyCollapsed(localStorage.getItem(KEY) === '1'); } catch (e) { /* storage blocked */ }
    const collapseBtn = document.getElementById('sidebarToggle');
    if (collapseBtn) {
        // sb-admin-2 flips the class on click first; read the result afterwards.
        collapseBtn.addEventListener('click', () => {
            const on = navigation.classList.contains('toggled');
            collapseBtn.setAttribute('aria-pressed', String(on));
            try { localStorage.setItem(KEY, on ? '1' : '0'); } catch (e) { /* storage blocked */ }
        });
        collapseBtn.setAttribute('aria-pressed', String(navigation.classList.contains('toggled')));
    }

    navigation.querySelectorAll('.nav-link').forEach(link => {
        link.title = link.textContent.trim(); // tooltip when labels are shortened
    });

    const pageLinks = [...navigation.querySelectorAll('.nav-link'), ...document.querySelectorAll('[data-page-link]')];
    navigation.querySelectorAll('.nav-link').forEach(link => {
        const here = window.location.pathname;
        // Sub-pages (edit/detail) keep their section highlighted; "/" must match exactly.
        if (link.pathname !== here && (link.pathname === '/' || !here.startsWith(link.pathname))) return;
        link.setAttribute('aria-current', 'page');
        link.closest('.nav-item').classList.add('active');
    });

    const theme = document.getElementById('themeToggle');
    function reflectTheme() {
        theme.setAttribute('aria-pressed', String(document.documentElement.dataset.theme === 'dark'));
    }
    reflectTheme();
    $(document).on('themechange', reflectTheme);

    const search = document.getElementById('page-search');
    const openSearch = document.getElementById('page-search-open');
    const input = document.getElementById('page-search-input');
    const results = search.querySelector('.page-search-results');
    const empty = search.querySelector('.page-search-empty');
    const pages = [...new Map(pageLinks.map(link => [link.href, link])).values()];

    function filterPages() {
        const query = input.value.trim().toLocaleLowerCase();
        results.replaceChildren();
        pages.filter(link => link.textContent.toLocaleLowerCase().includes(query)).forEach(link => {
            const row = document.createElement('li');
            const result = document.createElement('a');
            result.href = link.href;
            result.className = 'dropdown-item';
            const icon = link.querySelector('i');
            if (icon) result.append(icon.cloneNode());
            result.append(link.textContent.trim());
            row.append(result);
            results.append(row);
        });
        empty.hidden = results.children.length > 0;
    }

    function showSearch() {
        if (search.open) return;
        input.value = '';
        filterPages();
        search.showModal();
        input.focus();
    }

    openSearch.addEventListener('click', showSearch);
    input.addEventListener('input', filterPages);
    input.addEventListener('keydown', event => {
        const first = results.querySelector('a');
        if (!first) return;
        if (event.key === 'ArrowDown') {
            event.preventDefault();
            first.focus();
        } else if (event.key === 'Enter') {
            event.preventDefault();
            first.click();
        }
    });
    results.addEventListener('keydown', event => {
        const item = event.target.closest('li');
        if (!item || !['ArrowDown', 'ArrowUp'].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === 'ArrowDown' ? item.nextElementSibling : item.previousElementSibling;
        if (next) next.firstElementChild.focus();
        else if (event.key === 'ArrowUp') input.focus();
    });
    search.addEventListener('close', () => openSearch.focus());
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && navigation.classList.contains('mobile-open')) closeDrawer();
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && !content.inert && !document.body.classList.contains('modal-open')) {
            event.preventDefault();
            showSearch();
        }
    });
})();
