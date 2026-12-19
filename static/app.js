/* АЛЁНА – интерфейс: список проверок, детали, загрузка, общие элементы. */
(() => {
  "use strict";

  const $  = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = s => String(s == null ? '' : s)
    .replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  /* Токен сессии: сервер принимает изменяющий запрос только с ним, иначе
     страницу можно было бы отправить с чужого сайта от имени вошедшего. */
  const CSRF = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  async function requestJson(url, options = {}) {
    let res;
    try {
      res = await fetch(url, { ...options, headers: { Accept: 'application/json', ...options.headers } });
    } catch {
      throw new Error('Связь с сервером прервалась.');
    }
    if (res.redirected) {
      throw Object.assign(new Error('Обновите страницу и проверьте вход в систему.'), { status: 401 });
    }
    const data = await res.json().catch(() => null);
    if (!res.ok || !data || typeof data !== 'object') {
      const message = data?.error || (res.ok ? 'Сервер вернул неожиданный ответ.' : `Ошибка сервера (${res.status}).`);
      throw Object.assign(new Error(message), { status: res.status });
    }
    return data;
  }

  async function postAction(url, body) {
    try {
      const options = { method: 'POST', headers: { 'X-CSRF-Token': CSRF } };
      if (body) {
        options.headers['Content-Type'] = 'application/json';
        options.body = JSON.stringify(body);
      }
      const data = await requestJson(url, options);
      if (data.ok !== true) throw new Error(data.error || 'Сервер не подтвердил действие.');
      return true;
    } catch (err) {
      toast(err.message);
      return false;
    }
  }

  const updateButton = $('#check-update');
  if (updateButton) {
    updateButton.onclick = async () => {
      const result = $('#update-result');
      updateButton.disabled = true;
      result.textContent = 'Проверяем выпуски на GitHub…';
      try {
        const data = await requestJson(updateButton.dataset.url, {
          method: 'POST', headers: { 'X-CSRF-Token': CSRF }
        });
        result.textContent = data.message;
        if (data.url) {
          const link = document.createElement('a');
          link.href = data.url;
          link.textContent = 'Что изменилось';
          result.append(' ', link);
        }
      } catch (err) {
        result.textContent = err.message;
      } finally {
        updateButton.disabled = false;
      }
    };
  }

  const releaseNotice = $('#release-notice');
  if (releaseNotice && typeof releaseNotice.showModal === 'function') {
    releaseNotice.showModal();
    postAction(releaseNotice.dataset.seenUrl);
  }

  const accessDenied = err => err.status === 401 || err.status === 403;

  /* ── Общее: тема, меню, всплывающие сообщения ── */

  /* Сохранённая тема ставится в <head> ещё до отрисовки – здесь только
     переключатель. */
  const themeBtn = $('#theme-btn');
  if (themeBtn) {
    const root = document.documentElement;
    themeBtn.onclick = () => {
      const dark = matchMedia('(prefers-color-scheme: dark)').matches;
      const cur = root.dataset.theme || (dark ? 'dark' : 'light');
      root.dataset.theme = cur === 'dark' ? 'light' : 'dark';
      localStorage.setItem('alena-theme', root.dataset.theme);
      if (typeof window.redrawCharts === 'function') window.redrawCharts();
    };
  }

  const burger = $('#burger');
  if (burger) burger.onclick = () => $('#rail').classList.toggle('open');

  /* Число проверок в меню приходит уже посчитанным со страницей – здесь его
     только поправляют экраны, где оно меняется без перехода на другую. */
  const navCount = $('#nav-count');
  const setNavCount = n => {
    if (!navCount) return;
    navCount.textContent = n > 0 ? n : '';
    navCount.hidden = !(n > 0);
  };
  const bumpNavCount = d =>
    setNavCount((parseInt(navCount ? navCount.textContent : '', 10) || 0) + d);

  function toast(text) {
    const t = document.createElement('div');
    t.className = 'toast';
    t.textContent = text;
    t.style.cssText = 'position:fixed;left:50%;bottom:var(--space-5);transform:translateX(-50%);' +
      'background:var(--ink);color:var(--surface);padding:var(--space-2) var(--space-4);' +
      'border-radius:var(--radius-pill);font-size:var(--text-13);z-index:60;box-shadow:var(--shadow-3)';
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 2600);
  }
  window.alenaToast = toast;

  /* ── Подтверждение действия ── */

  const modalBack = $('#modal-back');
  let modalOk = null;

  function confirmAction({ title, sub = '', body = '', okText = 'Подтвердить',
                           cancelText = 'Отмена', danger = false, wide = false, onOk }) {
    if (!modalBack) { if (confirm(title)) onOk && onOk(); return; }
    $('#modal-title').textContent = title;
    $('#modal-sub').textContent = sub;
    $('#modal-body').innerHTML = body;
    $('#modal-cancel').textContent = cancelText;
    modalBack.querySelector('.modal').classList.toggle('wide', wide);
    const ok = $('#modal-ok');
    ok.textContent = okText;
    ok.className = 'btn ' + (danger ? 'danger' : 'primary');
    modalOk = onOk;
    modalBack.hidden = false;
    ok.focus();
  }
  window.alenaConfirm = confirmAction;

  function closeModal() { if (modalBack) { modalBack.hidden = true; modalOk = null; } }
  if (modalBack) {
    $('#modal-cancel').onclick = closeModal;
    modalBack.onclick = e => { if (e.target === modalBack) closeModal(); };
    $('#modal-ok').onclick = () => { const f = modalOk; closeModal(); if (f) f(); };
    document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });
  }

  /* Формы, требующие подтверждения: data-confirm="Вопрос" */
  $$('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', e => {
      if (form.dataset.confirmed === 'yes') return;
      e.preventDefault();
      confirmAction({
        title: form.dataset.confirm,
        sub: form.dataset.confirmSub || '',
        okText: form.dataset.confirmOk || 'Подтвердить',
        danger: form.dataset.confirmDanger === 'yes',
        onOk: () => { form.dataset.confirmed = 'yes'; form.submit(); },
      });
    });
  });

  /* ── Копирование в буфер ── */

  async function copyText(text, okMessage = 'Скопировано') {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        // http без TLS: clipboard-API недоступен, остаётся старый способ
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.cssText = 'position:fixed;opacity:0';
        document.body.appendChild(ta);
        try {
          ta.select();
          if (!document.execCommand('copy')) throw new Error('copy failed');
        } finally {
          ta.remove();
        }
      }
      toast(okMessage);
    } catch (e) {
      toast('Не удалось скопировать – выделите текст вручную');
    }
  }

  /* ── Веса критериев (страницы «Новая проверка» и «Настройки») ── */

  // Скрытые критерии сохраняют настройки при смене стандарта или вида документа.
  const activeInputs = (selector, root = document) =>
    $$(selector, root).filter(el => !el.closest('[hidden]'));

  function recalcStandardWeights(panel) {
    const rows = activeInputs('.w-in', panel).map(input => input.closest('.crit'));
    if (!rows.length) return;
    const val = r => {
      const n = parseInt(r.querySelector('.w-in').value, 10);
      return Math.max(0, Math.min(100, isNaN(n) ? 0 : n));
    };
    const on = r => r.querySelector('input[type="checkbox"]').checked;
    const active = rows.filter(on);
    const total = active.reduce((s, r) => s + val(r), 0);

    rows.forEach(r => {
      const out = r.querySelector('.crit-share');
      if (!on(r)) { out.textContent = '–'; out.title = 'Критерий снят'; return; }
      // Сумма нулей – вырожденный случай, критерии считаются равными.
      const share = total ? val(r) * 100 / total : 100 / active.length;
      out.textContent = (share < 9.95 ? share.toFixed(1) : Math.round(share)) + '%';
      out.title = 'Доля в рекомендуемой оценке';
    });
  }

  function recalcWeights() {
    activeInputs('[data-standard]').forEach(recalcStandardWeights);
  }

  if ($('.crit')) {
    $$('.w-in').forEach(i => i.addEventListener('input', recalcWeights));
    $$('.gost-def,.ord-def').forEach(c => c.addEventListener('change', recalcWeights));
    $$('[data-standard] [data-select]').forEach(button => button.onclick = () => {
      $$('input[type="checkbox"]', button.closest('[data-standard]')).forEach(input => {
        input.checked = button.dataset.select === 'all';
      });
      recalcWeights();
    });
    $$('#w-equal,[data-equal]').forEach(button => button.onclick = () => {
      activeInputs('.w-in', button.closest('[data-standard]') || document)
        .forEach(i => { i.value = 100; });
      recalcWeights();
    });
    recalcWeights();
  }

  /* ── Значки состояния ── */

  const ICON = {
    ok:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12.5l5 5L20 6.5"/></svg>',
    warn: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 3.5L1.8 20.5h20.4z"/><path d="M12 10v4.4M12 17.6v.1"/></svg>',
    crit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    idle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5l3 2" stroke-linecap="round"/></svg>',
  };
  const chip = (tone, text) => `<span class="chip ${tone}">${ICON[tone]}${esc(text)}</span>`;
  const gostTone = v => v == null ? 'idle' : v >= 85 ? 'ok' : v >= 70 ? 'warn' : 'crit';
  const gostScore = v => v == null ? '–' : v + '%';
  const ORD_STANDARD = '7.0.97-2025';
  const standardName = code => code === ORD_STANDARD ? 'ГОСТ Р 7.0.97-2025' : 'ГОСТ 7.32-2017';
  const standardLabel = j => j.standard_label || standardName(j.standard);
  const plagTone = (v, threshold, flagged = v >= threshold) =>
    flagged ? 'crit' : threshold > 0 && v >= threshold * 0.6 ? 'warn' : 'ok';
  const toneVar = t => `var(--${t})`;

  const plural = (n, forms) => {
    const a = Math.abs(n) % 100, b = a % 10;
    return forms[a > 10 && a < 20 ? 2 : b > 1 && b < 5 ? 1 : b === 1 ? 0 : 2];
  };

  /* ── Дата проверки ── */

  /* Дата хранится строкой «дд.мм.гггг чч:мм»: сравнивать её как текст нельзя –
     порядок получался бы по числу месяца, а не по дате. */
  const STAMP_RE = /^(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})$/;

  const stampParts = s => {
    const m = STAMP_RE.exec(String(s || ''));
    if (!m) return null;
    const day = +m[1], month = +m[2], year = +m[3];
    const hour = +m[4], minute = +m[5];
    if (year < 1) return null;
    const date = new Date(0);
    date.setUTCFullYear(year, month - 1, day);
    date.setUTCHours(hour, minute, 0, 0);
    return date.getUTCFullYear() === year
      && date.getUTCMonth() === month - 1
      && date.getUTCDate() === day
      && date.getUTCHours() === hour
      && date.getUTCMinutes() === minute ? m : null;
  };

  const stampKey = s => {
    const m = stampParts(s);
    return m ? m[3] + m[2] + m[1] + m[4] + m[5] : '';
  };

  /* Поиск по дате: «14.08», «14.08.2026», «08.2026», «2026-08-14» и «12:34»
     должны находить проверку, поэтому дату приводим сразу к двум видам –
     как она показана и в порядке «год.месяц.день». */
  const stampForms = s => {
    const raw = String(s || '').toLowerCase();
    const m = stampParts(raw);
    return m ? [raw, `${m[3]}.${m[2]}.${m[1]}`] : [raw];
  };

  /* ── Текст отзыва (тот же, что складывает checker/grading.py) ── */

  const FLAW_TEXT = (() => {
    const box = $('#flaw-map');
    try { return box ? JSON.parse(box.textContent) : {}; } catch (e) { return {}; }
  })();

  function feedbackLines(st, thr, details) {
    if (st.error) return [`Файл не удалось прочитать: ${st.error}`];
    // У проверок, сделанных до появления отзывов, есть только коды критериев.
    const flaws = st.flaws
      || (st.fails || []).map(c => ({ code: c, text: FLAW_TEXT[c] || c, details: '' }));
    const lines = flaws.map(f =>
      details && f.details ? `${f.text} (${f.details})` : f.text);
    for (const r of st.recommendations || []) {
      lines.push(`${r.text} (без оценки${details && r.details ? ', ' + r.details : ''})`);
    }
    // Та же строка, что и в checker/grading.py: отзыв должен совпадать с тем,
    // что напечатано в HTML-отчёте.
    if (st.no_text) {
      lines.push(thr == null
        ? 'Текст из файла не извлекается в достаточном объёме. Проверьте оформление и выставьте оценку вручную.'
        : 'Текст из файла не извлекается в достаточном объёме. '
          + 'Проверьте текст и оформление вручную. '
          + 'Извлечённые изображения участвуют в сравнении.');
    } else if (st.short_text && thr != null) {
      lines.push('Текста недостаточно для сравнения на заимствования.');
    }
    if (st.plag != null && thr != null && (st.plag_flagged ?? (st.plag >= thr))) {
      lines.push(`Совпадение с другой работой – ${st.plag}% (допустимый порог ${thr}%)`);
    }
    return lines;
  }

  function feedbackText(st, thr, details) {
    const lines = feedbackLines(st, thr, details);
    let head = st.fio || 'Работа';
    if (st.group) head += `, ${st.group}`;
    const title = st.short_text || st.recommendations?.length ? 'Результаты проверки' : 'Замечания по оформлению:';
    const body = lines.length
      ? title + '\n' + lines.map(l => '• ' + l).join('\n')
      : st.advisory_only ? 'Проверены только рекомендации. Оценка не выставляется.'
      : st.gost === null ? 'ГОСТ не проверялся.' : 'Замечаний по оформлению нет.';
    const g = st.no_text ? {} : (st.grade || {});
    let tail = '';
    if (g.pct != null) {
      tail = `\n\nРекомендуемая оценка за оформление: ${g.pct}%`;
      if (g.score != null) tail += ` (${g.score} из ${g.scale})`;
    }
    return `${head}\n\n${body}${tail}`;
  }

  /* ── Совпадения: свод по работам ── */

  /* Пара «Иванов ↔ Петров» занимала в таблице столько строк, сколько нашлось
     совпадений: текст отдельной строкой, картинки отдельной. Преподавателю
     нужен другой разрез – работы по алфавиту, а внутри каждой одна строка на
     человека, где текст и изображения идут вместе. Работа из этой же пачки
     видна с обеих сторон: и у Иванова, и у Петрова. */
  function groupMatches(matches, students) {
    // Old summaries may have names but no originating group or file IDs.
    const groupOf = new Map();
    const filenames = new Map();
    for (const st of students || []) {
      if (st.work_id != null) filenames.set(st.work_id, st.filename);
      const group = st.group || '';
      if (!groupOf.has(st.fio)) groupOf.set(st.fio, group);
      else if (groupOf.get(st.fio) !== group) groupOf.set(st.fio, '');
    }
    const works = new Map();
    const labelCounts = new Map();
    const work = (id, fio, group, where) => {
      const label = JSON.stringify([fio, group]);
      const key = id != null ? String(id) : JSON.stringify([fio, group, where]);
      if (!works.has(key)) {
        works.set(key, { key, id, fio, group, label, links: new Map() });
        labelCounts.set(label, (labelCounts.get(label) || 0) + 1);
      }
      return works.get(key);
    };

    const record = (from, to, where, pct, pages) => {
      if (!from.links.has(to.key)) {
        from.links.set(to.key, { other: to, where, pct: null, img: false, pages: [] });
      }
      const l = from.links.get(to.key);
      if (pct == null) { l.img = true; l.pages.push(...pages); }
      else if (l.pct == null || pct > l.pct) l.pct = pct;
    };

    for (const m of (matches || [])) {
      const aFio = m.a_fio || m.a;
      const aGroup = m.a_group != null ? m.a_group : (groupOf.get(aFio) || '');
      /* Дайджесты, собранные до появления отдельных полей, хранят вторую
         работу одной строкой вида «Петров П.П. · ИС-21». */
      let bFio = m.b_fio, bGroup = m.b_group;
      if (bFio == null) {
        const s = String(m.b || ''), i = s.lastIndexOf(' · ');
        bFio = i < 0 ? s : s.slice(0, i);
        bGroup = i < 0 ? '' : s.slice(i + 3);
      }
      const bNew = m.b_new != null ? m.b_new : m.where === 'в этой пачке';
      const img = m.pct == null;
      const pages = m.pages
        || (img ? (String(m.kind || '').match(/\d+/g) || []).map(Number) : []);

      const a = work(m.a_id, aFio, aGroup, 'в этой пачке');
      const b = work(m.b_id, bFio, bGroup || '', bNew ? 'в этой пачке' : m.where);
      record(a, b, m.where, m.pct, pages);
      // Old digests only know the page in work A.
      if (bNew) record(b, a, 'в этой пачке', m.pct, m.b_pages || []);
    }

    const display = w => {
      if (w.id == null || labelCounts.get(w.label) === 1) return w.fio;
      const file = filenames.get(w.id);
      return `${w.fio} · №${w.id}${file ? ' · ' + file : ''}`;
    };
    const list = [...works.values()].filter(w => w.links.size).map(p => {
      const links = [...p.links.values()].map(l => ({
        fio: display(l.other), group: l.other.group, where: l.where, pct: l.pct, img: l.img,
        pages: [...new Set(l.pages)].sort((x, y) => x - y),
      }));
      links.sort((x, y) => (y.pct ?? -1) - (x.pct ?? -1) || x.fio.localeCompare(y.fio, 'ru'));
      const pcts = links.map(l => l.pct).filter(v => v != null);
      return { key: p.key, fio: display(p), group: p.group, links, top: pcts.length ? Math.max(...pcts) : null };
    });
    list.sort((a, b) => a.fio.localeCompare(b.fio, 'ru'));
    return list;
  }

  function matchRows(p, thr) {
    return p.links.map(l => {
      const what = [];
      if (l.pct != null) what.push(`текст ${l.pct}%`);
      if (l.img) what.push(l.pages.length ? `изобр. стр. ${l.pages.join(', ')}` : 'изображения');
      return `<tr>
        <td>${esc(l.fio)}${l.group ? `<br><span class="sub mono">${esc(l.group)}</span>` : ''}</td>
        <td>${esc(what.join(' · '))}</td>
        <td class="sub">${esc(l.where)}</td>
        <td class="num">${l.pct == null
          ? chip('crit', 'дубликат')
          : chip(plagTone(l.pct, thr), l.pct + '%')}</td>
      </tr>`;
    }).join('');
  }

  /* ── Участники группы преподавателей ── */
  $$('.team-picker').forEach(picker => {
    const search = $('input[type="search"]', picker);
    const results = $('.team-results', picker);
    const status = $('.team-status', picker);
    const members = $('.team-members', picker);
    const count = $('[data-member-count]', picker);
    const selected = new Set($$('[name="members"]', members).map(el => el.value));
    let timer, revision = 0;

    function addMember({login, fio}) {
      if (selected.has(login)) return;
      const row = $('#team-member-template').content.firstElementChild.cloneNode(true);
      $('[data-fio]', row).textContent = fio;
      $('[data-login]', row).textContent = login;
      $('[name="members"]', row).value = login;
      const manager = $('[name="managers"]', row);
      manager.value = login;
      manager.setAttribute('aria-label', 'Ответственный за разделы — ' + fio);
      $('[data-remove-member]', row).setAttribute('aria-label', 'Убрать из группы — ' + fio);
      members.append(row);
      selected.add(login);
      count.textContent = selected.size;
      search.value = '';
      refresh();
      search.focus();
    }

    function refresh() {
      clearTimeout(timer);
      const current = ++revision;
      const query = search.value.trim();
      results.replaceChildren();
      status.textContent = '';
      if (!query) return;
      timer = setTimeout(async () => {
        status.textContent = 'Идёт поиск…';
        try {
          const data = await requestJson(picker.dataset.searchUrl + '?q=' + encodeURIComponent(query));
          if (current !== revision) return;
          for (const user of data.users) {
            if (selected.has(user.login)) continue;
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'team-result';
            button.innerHTML = '<span class="team-person"><b>' + esc(user.fio) + '</b> ' +
              '<span class="mono sub">' + esc(user.login) + '</span></span><span>+ Добавить</span>';
            button.onclick = () => addMember(user);
            results.append(button);
          }
          if (data.more) status.textContent = 'Много совпадений. Уточните ФИО или логин.';
          else if (!data.users.length) status.textContent = 'Пользователи не найдены.';
          else if (!results.childElementCount) status.textContent = 'Все найденные пользователи уже в группе.';
          else status.textContent = 'Найдено совпадений — ' + results.childElementCount;
        } catch (err) {
          if (current === revision) status.textContent = err.message;
        }
      }, 200);
    }

    search.addEventListener('input', refresh);
    search.addEventListener('keydown', e => {
      if (e.isComposing || !['Enter', 'ArrowDown'].includes(e.key)) return;
      e.preventDefault();
      if (e.key === 'Enter' && results.childElementCount === 1) results.firstElementChild.click();
      else results.firstElementChild?.focus();
    });
    results.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown') e.target.nextElementSibling?.focus();
      else if (e.key === 'ArrowUp') (e.target.previousElementSibling || search).focus();
      else if (e.key === 'Escape') search.focus();
      else return;
      e.preventDefault();
    });
    members.addEventListener('click', e => {
      const remove = e.target.closest('[data-remove-member]');
      if (!remove) return;
      const row = remove.closest('.team-role');
      selected.delete($('[name="members"]', row).value);
      row.remove();
      count.textContent = selected.size;
      refresh();
    });
  });

  /* ── Экран «Проверки» ── */

  /* Разделы проверок. Общий редактор для каталога и загрузки. */
  const sectionSelect = $('#section-select');
  const sectionId = () => sectionSelect.value === 'all' ? '' : sectionSelect.value;
  const newCheckUrl = id => id ? '/new?section_id=' + encodeURIComponent(id) : '/new';
  const sectionUrl = (id, jobId) => {
    const url = new URL('/', window.location.origin);
    if (id !== 'all') url.searchParams.set('section_id', id);
    if (jobId) url.searchParams.set('job', jobId);
    return url;
  };
  const changeSection = (url, method, data) => requestJson(url, {
    method, headers: { 'X-CSRF-Token': CSRF, 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });

  const catalogRoot = $('#section-catalog');
  if (catalogRoot) {
    const group = $('#catalog-team');
    if (group) group.onchange = () => {
      window.location.assign('/sections?team_id=' + encodeURIComponent(group.value));
    };
    for (const toggle of $$('.catalog-toggle')) {
      const tasks = document.getElementById(toggle.getAttribute('aria-controls'));
      const setOpen = open => {
        tasks.hidden = !open;
        toggle.setAttribute('aria-expanded', String(open));
      };
      toggle.onclick = () => setOpen(tasks.hidden);
      const target = document.getElementById(location.hash.slice(1));
      if (target && tasks.contains(target)) {
        setOpen(true);
        target.scrollIntoView({ block: 'nearest' });
      }
    }
  }

  function initSectionEditor() {
    const dialog = $('#section-dialog');
    const name = $('#section-name');
    const parent = $('#section-parent');
    const team = $('#section-team');
    const parents = [...parent.options];
    const save = $('#section-save');
    const error = $('#section-error');
    let editing = '';

    function updateParents() {
      parent.replaceChildren(...parents.filter(o => !o.value || o.dataset.team === team.value));
      parent.value = '';
      $('#section-parent-field').hidden = !!editing || parent.options.length === 1;
    }
    team.onchange = updateParents;

    function openEditor(renaming, parentId) {
      editing = renaming?.dataset.renameSection || '';
      const current = sectionSelect?.selectedOptions[0];
      if (!catalogRoot) {
        team.value = current?.dataset.team || '';
        if (team.selectedIndex < 0) team.value = '';
      }
      updateParents();
      const preferred = parentId || current?.dataset.parent || current?.value;
      if (preferred && [...parent.options].some(o => o.value === preferred)) parent.value = preferred;
      $('#section-title').textContent = editing ? 'Переименовать раздел' : parentId ? 'Новое задание' : 'Новый раздел';
      save.textContent = editing ? 'Сохранить' : 'Создать';
      name.value = renaming?.dataset.name || '';
      error.hidden = true;
      dialog.showModal();
      name.select();
    }

    $('#section-create').onclick = () => openEditor();
    $$('[data-add-task]').forEach(btn => btn.onclick = () => openEditor(null, btn.dataset.addTask));
    $$('[data-rename-section]').forEach(btn => btn.onclick = () => openEditor(btn));
    $('#section-cancel').onclick = () => dialog.close();
    $('#section-form').onsubmit = async event => {
      event.preventDefault();
      if (save.disabled) return;
      save.disabled = true;
      error.hidden = true;
      try {
        const payload = { name: name.value };
        if (!editing) Object.assign(payload, { parent_id: parent.value, team_id: team.value });
        const row = await changeSection('/api/v1/sections' + (editing ? '/' + editing : ''),
          editing ? 'PATCH' : 'POST', payload);
        if (catalogRoot) {
          window.history.replaceState(null, '', '#row-' + row.section_id);
          window.location.reload();
          return;
        }
        // Сохраняем уже выбранные файлы и параметры проверки.
        const option = new Option(row.label, row.section_id, false, true);
        option.dataset.parent = row.parent_id;
        option.dataset.team = row.team_id;
        if (!row.parent_id) {
          const course = new Option(row.name, row.section_id);
          course.dataset.team = row.team_id;
          parents.push(course);
        }
        sectionSelect.add(option);
        sectionSelect.dispatchEvent(new Event('change'));
        dialog.close();
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
        name.focus();
      } finally {
        save.disabled = false;
      }
    };

    $$('[data-delete-section]').forEach(btn => {
      btn.onclick = () => confirmAction({
        title: 'Удалить раздел «' + btn.dataset.name + '»?',
        sub: (team.value ? 'Для всех участников группы проверки' : 'Проверки')
          + ' и отпечатки перейдут в «Без раздела». Готовые отчёты сохранятся.',
        okText: 'Удалить раздел', danger: true,
        onOk: async () => {
          try {
            await changeSection('/api/v1/sections/' + btn.dataset.deleteSection, 'DELETE');
            window.location.reload();
          } catch (err) { toast(err.message); }
        },
      });
    });
  }

  const checksRoot = $('#checks-screen');
  if ($('#section-dialog')) initSectionEditor();
  if (checksRoot) initChecks();

  function batchGroups(s) {
    if (Array.isArray(s.groups)) return s.groups;
    // Older summaries kept only the first group at the top level.
    return [...new Set([s.group, ...(s.students || []).map(st => st.group)]
      .filter(group => typeof group === 'string' && group && group !== '–'))];
  }

  function initChecks() {
    const jobLabel = id => '#' + esc(id.slice(0, 5));
    const seesAll = checksRoot.dataset.seesAll === '1';
    const canDelete = checksRoot.dataset.canDelete === '1';
    const canDeleteAll = checksRoot.dataset.canDeleteAll === '1';
    const login = checksRoot.dataset.login || '';
    const canOrganize = checksRoot.dataset.canOrganize === '1';
    let records = {};
    let selected = new URLSearchParams(window.location.search).get('job');
    let query = '';
    let timer = null;
    let foldOpen = false;
    let matchOpen = new Set();   // раскрытые работы в «Совпадениях»

    const visible = () => {
      const list = Object.entries(records).map(([id, d]) => ({ id, ...d }));
      // Новые сверху; проверки с нечитаемой датой уходят в конец списка.
      list.sort((a, b) => stampKey(b.created_at).localeCompare(stampKey(a.created_at)));
      if (!query) return list;
      const q = query.toLowerCase();
      // «2026-08-14» и «14/08» – тот же запрос, что и «14.08.2026».
      const qd = q.replace(/[/-]/g, '.');
      return list.filter(j =>
        j.id.includes(q) ||
        (j.section_label || '').toLowerCase().includes(q) ||
        standardLabel(j).toLowerCase().includes(q) ||
        batchGroups(j.summary || {}).some(group => group.toLowerCase().includes(q)) ||
        stampForms(j.created_at).some(f => f.includes(qd)) ||
        (j.summary?.students || []).some(s =>
          (s.fio || '').toLowerCase().includes(q) || (s.filename || '').toLowerCase().includes(q)));
    };

    let lastRequest = 0;
    async function load() {
      clearTimeout(timer);
      const request = ++lastRequest;
      const notice = $('#jobs-load-status');
      try {
        const filter = sectionSelect.value;
        const data = await requestJson(filter === 'all' ? '/jobs'
          : '/jobs?section_id=' + encodeURIComponent(filter));
        if (request !== lastRequest) return;
        records = data;
      } catch (err) {
        if (request !== lastRequest) return;
        notice.hidden = false;
        notice.textContent = err.message;
        if (accessDenied(err) || err.status === 404) {
          records = {};
          render();
        } else {
          notice.textContent += ' Повторяем загрузку списка…';
          timer = setTimeout(load, 2000);
        }
        if (!Object.keys(records).length) $('#job-list').innerHTML = '';
        return;
      }
      notice.hidden = true;
      render();
      const running = Object.values(records).some(d => d.status === 'processing');
      if (running) timer = setTimeout(load, 2000);
    }

    function render() {
      const list = visible();
      const ul = $('#job-list');
      if (sectionSelect.value === 'all') setNavCount(Object.keys(records).length);

      if (!list.length) {
        ul.innerHTML = '<li class="empty">' + (query
          ? 'Ничего не найдено. Измените запрос.'
          : sectionId() ? 'В этом разделе пока нет проверок.'
          : sectionSelect.value === '' ? 'Нет проверок без раздела.'
          : 'Проверок пока нет. Начните с кнопки «Новая проверка».') + '</li>';
        $('#detail-pane').innerHTML = '<div class="empty">Выберите проверку в списке слева.</div>';
        renderTiles(list);
        return;
      }
      if (!list.some(j => j.id === selected)) selected = list[0].id;

      ul.innerHTML = list.map(j => {
        const s = j.summary || {};
        const thr = s.threshold ?? j.threshold ?? 60;
        let tone, right;
        if (j.status === 'processing') { tone = 'idle'; right = chip('idle', (j.progress || 0) + '%'); }
        else if (j.status === 'cancelled') { tone = 'idle'; right = chip('idle', 'Прервана'); }
        else if (j.status === 'error') { tone = 'crit'; right = chip('crit', 'Ошибка'); }
        else if (j.mode === 'gost_only') { tone = gostTone(s.gost); right = chip(tone, 'ГОСТ ' + gostScore(s.gost)); }
        else if (s.plag == null) { tone = 'idle'; right = chip(tone, 'Нет оценки текста'); }
        else { tone = plagTone(s.plag, thr, s.plag_flagged); right = chip(tone, 'Заимств. ' + s.plag + '%'); }

        return `<li role="option" aria-selected="${j.id === selected}">
          <button class="job" data-job="${esc(j.id)}" style="--tone:${toneVar(tone)}" aria-selected="${j.id === selected}">
            <span class="job-top">
              <span class="job-id mono">${jobLabel(j.id)}</span>
              <span class="job-group">${esc(batchGroups(s).join(', ') || standardLabel(j))}</span>
            </span>
            ${j.section_label ? `<span class="job-section">${esc(j.section_label)}</span>` : ''}
            <span class="job-meta">
              <span class="mono">${j.total || 0}</span> ${plural(j.total || 0, ['файл', 'файла', 'файлов'])}
              ${j.mode === 'gost_only' ? '· Только ГОСТ'
                : j.status === 'done' ? `· ГОСТ <span class="mono">${gostScore(s.gost)}</span>` : ''}
              <span style="margin-left:auto;">${right}</span>
            </span>
            <span class="job-meta"><span class="mono">${esc(j.created_at || '')}</span>${seesAll && j.owner_fio ? ' · ' + esc(j.owner_fio) : ''}</span>
          </button></li>`;
      }).join('');

      $$('#job-list .job').forEach(b => b.onclick = () => {
        if (b.dataset.job === selected) return;
        selected = b.dataset.job;
        const url = new URL(window.location.href);
        url.searchParams.set('job', selected);
        window.history.replaceState(null, '', url);
        foldOpen = false;
        matchOpen = new Set();
        const pane = $('#detail-pane');
        pane.classList.remove('swap');
        void pane.offsetWidth;          // перезапуск анимации появления
        pane.classList.add('swap');
        render();
      });
      renderDetail(list.find(j => j.id === selected));
      renderTiles(list);
    }

    function renderTiles(list) {
      const done = list.filter(j => j.status === 'done' && j.summary);
      const files = list.reduce((n, j) => n + (j.done_files ?? (j.status === 'done' ? j.total : 0) ?? 0), 0);
      const gosts = done.map(j => j.summary.gost).filter(v => v != null);
      const compared = done.filter(j => j.mode !== 'gost_only');
      const matches = compared.reduce((n, j) =>
        n + (j.summary.matches_total != null
          ? j.summary.matches_total : (j.summary.matches || []).length), 0);
      const set = (id, v) => { const el = $(id); if (el) el.textContent = v; };
      set('#t-checks', list.length);
      set('#t-files', files);
      set('#t-gost', gosts.length ? Math.round(gosts.reduce((a, b) => a + b, 0) / gosts.length) + '%' : '–');
      set('#t-match', compared.length ? matches : '–');
    }

    function renderDetail(j) {
      const pane = $('#detail-pane');
      if (!j) { pane.innerHTML = '<div class="empty">Выберите проверку.</div>'; return; }
      const s = j.summary || {};
      const ord = j.standard === ORD_STANDARD;
      const compare = j.mode !== 'gost_only';
      const thr = compare ? (s.threshold ?? j.threshold ?? 60) : null;
      const ownsJob = j.owner === login;
      const searched = {
        section: 'выбранный раздел или задание',
        course: 'вся дисциплина',
        all: 'вся доступная база',
        batch: 'только файлы партии',
      }[j.comparison_scope];
      const mayDeleteJob = (ownsJob && canDelete) || (!ownsJob && canDeleteAll);

      const head = `
        <div class="detail-head">
          <div class="detail-title">
            <h2>${esc(ord ? standardLabel(j) : batchGroups(s).join(', ') || 'Проверка')}</h2>
            <span class="mono">${jobLabel(j.id)}</span>
            ${j.status === 'done' ? chip('ok', 'Готово')
              : j.status === 'processing' ? chip('idle', 'Выполняется')
              : j.status === 'cancelled' ? chip('idle', 'Прервана') : chip('crit', 'Ошибка')}
          </div>
          <div class="detail-facts">
            <span><b class="mono">${j.total || 0}</b> ${plural(j.total || 0, ord
              ? ['документ', 'документа', 'документов'] : ['отчёт', 'отчёта', 'отчётов'])}</span>
            <span><b class="mono">${esc(j.created_at || '')}</b></span>
            ${j.owner_fio ? `<span>Преподаватель: <b>${esc(j.owner_fio)}</b></span>` : ''}
            ${j.section_label ? `<span>Раздел — <b>${esc(j.section_label)}</b></span>` : ''}
            ${j.section_at_run && j.section_at_run !== j.section_label
              ? `<span>При запуске — ${esc(j.section_at_run)}</span>` : ''}
            <span>${compare ? 'Заимствования и ГОСТ' : 'Только ГОСТ'}</span>
            ${compare && searched ? `<span>Область поиска — ${esc(searched)}</span>` : ''}
            ${ord ? `<span>${j.save_memory ? 'С сохранением в базе' : 'Без записи в базу заимствований'}</span>` : ''}
            ${compare ? `<span>Порог: <b class="mono">${thr}%</b></span>` : ''}
          </div>
          <div class="detail-actions">
            ${j.status === 'done' ? `
              <a class="btn primary" href="/report/${esc(j.id)}" target="_blank" rel="noopener">Открыть отчёт</a>
              <a class="btn" href="/export/${esc(j.id)}">Скачать PDF</a>
              <button class="btn" id="fb-all">${ord ? 'Отзывы по документам' : 'Отзывы студентам'}</button>` : ''}
            ${j.status === 'processing' && ownsJob
              ? `<button class="btn danger" data-stop="${esc(j.id)}">Прервать проверку</button>` : ''}
            ${canOrganize && ownsJob && j.status !== 'processing' && sectionSelect.options.length > 2
              ? `<button class="btn" type="button" data-move="${esc(j.id)}">Переместить</button>` : ''}
            ${mayDeleteJob ? `<button class="btn danger" data-del="${esc(j.id)}"
              ${j.status === 'processing' ? 'disabled title="Дождитесь завершения"' : ''}>Удалить</button>` : ''}
          </div>
        </div>`;

      if (j.status === 'processing') {
        pane.innerHTML = head + `
          <div class="section-body">
            <div class="progress-step"><span>${esc(j.step || '')}</span><span class="mono">${j.progress || 0}%</span></div>
            <div class="track big"><div class="fill" style="width:${j.progress || 0}%;--tone:var(--brand)"></div></div>
            <div class="stat-row">
              <span class="stat-chip">Извлечено: <b>${j.done_files || 0} / ${j.total || 0}</b></span>
              ${compare ? `<span class="stat-chip">Пар текста: <b>${j.text_pairs || 0}</b></span>
              <span class="stat-chip">Дублей изображений: <b>${j.img_pairs || 0}</b></span>` : ''}
            </div>
            <p class="hint" style="margin:14px 0 0;">Можно закрыть страницу – проверка продолжится на сервере,
              результат появится в списке.</p>
          </div>`;
        wireDelete(); wireStop(); return;
      }

      if (j.status === 'cancelled') {
        pane.innerHTML = head + `
          <div class="section-body">
            <div class="note" style="margin:0;">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><path d="M12 7.6v.1M12 11v5" stroke-linecap="round"/></svg>
              <span><b>Проверка прервана.</b><br>${esc(j.step || '')}</span>
            </div>
            <div style="margin-top:14px;"><a class="btn primary" href="${newCheckUrl(ownsJob && j.section_id)}">Загрузить заново</a></div>
          </div>`;
        wireDelete(); return;
      }

      if (j.status === 'error') {
        pane.innerHTML = head + `
          <div class="section-body">
            <div class="note bad" style="margin:0;">
              <span style="flex:none;width:16px;height:16px;color:var(--crit)">${ICON.crit}</span>
              <span><b>Проверка не выполнена.</b><br>${esc(j.step || 'Неизвестная ошибка')}</span>
            </div>
            <div style="margin-top:14px;"><a class="btn primary" href="${newCheckUrl(ownsJob && j.section_id)}">Загрузить заново</a></div>
          </div>`;
        wireDelete(); return;
      }

      const gt = gostTone(s.gost), pt = s.plag == null ? 'idle' : plagTone(s.plag, thr, s.plag_flagged);
      const works = s.students || [];
      const advisoryOnly = works.some(st => st.advisory_only);
      const withIssues = works.filter(st => st.error || st.no_text || st.fails.length).length;
      const withAdvice = works.filter(st => st.recommendations?.length).length;
      const gostStatus = gt === 'idle' ? (advisoryOnly ? 'Без оценки' : 'ГОСТ не проверялся')
        : ord ? (withIssues ? 'Есть замечания' : withAdvice ? 'Есть рекомендации' : 'В норме')
        : gt === 'ok' ? 'В норме' : gt === 'warn' ? 'Есть замечания' : 'Много нарушений';
      const mark = s.grade == null ? null : s.grade;
      const mt = mark == null ? 'idle' : gostTone(mark);
      const markMeter = mark == null ? '' : `
          <div>
            <div class="meter-top"><span class="meter-label">Рекомендуемая оценка за оформление</span>
              <span class="meter-val" style="color:${toneVar(mt)}">${mark}%</span></div>
            <div class="track"><div class="fill" style="width:${mark}%;--tone:${toneVar(mt)}"></div></div>
            <div class="meter-note">${s.grade_score != null
                ? `${s.grade_score} из ${s.scale} · среднее по проверке`
                : 'Среднее по проверке'}
              ${s.weighted ? chip('warn', 'Веса изменены') : chip('ok', 'Веса равные')}</div>
          </div>`;
      const meters = `
        <div class="meters">
          <div>
            <div class="meter-top"><span class="meter-label">Соответствие ${standardName(j.standard)}</span>
              <span class="meter-val" style="color:${toneVar(gt)}">${gostScore(s.gost)}</span></div>
            <div class="track"><div class="fill" style="width:${s.gost || 0}%;--tone:${toneVar(gt)}"></div></div>
            <div class="meter-note">Средняя доля пройденных критериев
              ${chip(gt, gostStatus)}</div>
          </div>
          ${markMeter}
          ${compare ? `<div>
            <div class="meter-top"><span class="meter-label">Максимальное заимствование</span>
              <span class="meter-val" style="color:${toneVar(pt)}">${s.plag == null ? '–' : s.plag + '%'}</span></div>
            <div class="track"><div class="fill" style="width:${s.plag || 0}%;--tone:${toneVar(pt)}"></div></div>
            <div class="meter-note">Порог ${thr}%
              ${chip(pt, s.plag == null ? 'Текст не проверен' : pt === 'crit' ? 'Порог достигнут' : pt === 'warn' ? 'Близко к порогу'
                : thr === 0 ? 'Нет сравнимых пар' : 'Ниже порога')}</div>
          </div>` : ''}
        </div>`;

      const students = works.map((st, i) => {
        const fb = `<td class="act"><button class="btn sm" data-fb="${i}">Отзыв</button></td>`;
        const name = esc(ord ? st.filename || st.fio : st.fio);
        if (st.error) {
          return `<tr><td>${name}</td><td class="num">–</td><td class="num">–</td>
            ${compare ? '<td class="num">–</td>' : ''}
            <td><span class="code">не обработан: ${esc(st.error)}</span></td>${fb}</tr>`;
        }
        const a = gostTone(st.gost);
        const g = st.no_text ? {} : (st.grade || {});
        const mt2 = g.pct == null ? 'idle' : gostTone(g.pct);
        /* При нехватке текста «0 %» читалось бы как «проверено, чисто». */
        const plagCell = st.plag == null
          ? `<td class="num" title="Недостаточно текста для сравнения">–</td>`
          : `<td class="num" style="color:${toneVar(plagTone(st.plag, thr, st.plag_flagged))}">${st.plag}%</td>`;
        return `<tr>
          <td>${name}${st.group ? `<br><span class="sub mono">${esc(st.group)}</span>` : ''}</td>
          <td class="num" style="color:${toneVar(a)}">${gostScore(st.gost)}</td>
          <td class="num" style="color:${toneVar(mt2)}"><b>${g.pct == null ? '–' : g.pct + '%'}</b>
            ${g.score != null ? `<br><span class="sub mono">${g.score} из ${g.scale}</span>` : ''}</td>
          ${compare ? plagCell : ''}
          <td>${st.no_text
            ? '<span class="code">недостаточно текста – проверить вручную</span> '
            : st.fails.length
            ? '<span class="sub">не пройдено:</span> ' + st.fails.map(c => `<span class="code">${esc(c)}</span>`).join(' ')
            : st.advisory_only ? '<span class="sub">Только рекомендации</span>'
            : st.gost == null ? '<span class="sub">ГОСТ не проверялся</span>'
            : `<span class="code pass">${ord ? 'все оцениваемые критерии пройдены' : 'все критерии пройдены'}</span>`}
            ${st.recommendations?.length ? `<br><span class="sub">Проверить вручную —
              ${st.recommendations.map(r => `<span class="mono" title="${esc(r.text)}">${esc(r.code)}</span>`).join(', ')}</span>` : ''}
            ${compare && st.short_text ? '<br><span class="sub">Мало текста для сравнения</span>' : ''}</td>
          ${fb}
        </tr>`;
      }).join('');

      // Совпадений может быть десятки тысяч – в дайджесте лежат самые заметные.
      const shownMatches = (s.matches || []).length;
      const totalMatches = s.matches_total != null ? s.matches_total : shownMatches;
      const moreMatches = totalMatches > shownMatches
        ? `<p class="sub" style="padding:12px var(--space-5);margin:0;">Показаны ${shownMatches}
             самых заметных совпадений из ${totalMatches}. Полный список – в отчёте.</p>`
        : '';
      const people = compare ? groupMatches(s.matches, s.students) : [];
      const matches = people.length ? people.map(p => `
        <div class="fold">
          <button class="fold-head" type="button" data-mfold="${esc(p.key)}"
                  aria-expanded="${matchOpen.has(p.key)}">
            <span class="fold-arrow">▸</span>
            <span>${esc(p.fio)}${p.group ? ` <span class="sub mono">${esc(p.group)}</span>` : ''}</span>
            <span class="spacer"></span>
            <span class="eyebrow">${p.links.length}
              ${plural(p.links.length, ['совпадение', 'совпадения', 'совпадений'])}</span>
            ${p.top == null ? chip('crit', 'дубликат') : chip(plagTone(p.top, thr), p.top + '%')}
          </button>
          <div class="fold-body"><div>
            <div class="tbl-wrap"><table>
              <thead><tr><th>Совпала с</th><th>Что совпало</th><th>Где найдено</th>
                <th class="num">Доля</th></tr></thead>
              <tbody>${matchRows(p, thr)}</tbody>
            </table></div>
          </div></div>
        </div>`).join('')
        : s.plag == null ? '<div class="empty">Недостаточно текста для сравнения.</div>'
          : '<div class="empty">Совпадений, достигших порога, не найдено.</div>';

      const fails = (s.fail_counts || []);
      const workCount = plural(works.length, ord ? ['файл', 'файла', 'файлов'] : ['работа', 'работы', 'работ']);
      pane.innerHTML = head + meters + `
        <div class="fold">
          <button class="fold-head" type="button" id="students-fold" aria-expanded="${foldOpen}">
            <span class="fold-arrow">▸</span>
            <span>${ord ? 'Документы' : 'Отчёты студентов'}</span>
            <span class="spacer"></span>
            <span class="eyebrow">${works.length} ${workCount}${withIssues
              ? ` · ${withIssues} с замечаниями` : s.gost == null || withAdvice ? '' : ' · без замечаний'}${withAdvice
              ? ` · ${withAdvice} с рекомендациями` : ''}</span>
          </button>
          <div class="fold-body"><div>
            <div class="tbl-wrap"><table>
              <thead><tr><th>${ord ? 'Файл' : 'Студент'}</th><th class="num">ГОСТ</th><th class="num">Оценка</th>
                ${compare ? '<th class="num">Заимств.</th>' : ''}<th>Замечания</th><th></th></tr></thead>
              <tbody>${students || `<tr><td colspan="${compare ? 6 : 5}" class="empty">Нет данных.</td></tr>`}</tbody>
            </table></div>
          </div></div>
        </div>
        ${compare ? `<div class="section-head"><h2>Совпадения</h2><span class="spacer"></span>
          ${people.length ? `<span class="eyebrow">${people.length}
            ${plural(people.length, ['работа', 'работы', 'работ'])} с совпадениями</span>` : ''}</div>
        <div class="match-list">${matches}</div>
        ${moreMatches}` : ''}
        ${fails.length ? `<details class="violations">
          <summary>Какие критерии ГОСТ чаще всего не пройдены в этой пачке</summary>
          <div class="viol-body">${fails.map(([code, n]) => `<span class="code">${esc(code)} · ${n}</span>`).join('')}</div>
        </details>` : ''}`;
      wireDelete();
      wireFold();
      wireMatchFolds();
      wireFeedback(s, thr);
    }

    /* Раскрытые работы переживают перерисовку: список обновляется каждые две
       секунды, пока проверка идёт. */
    function wireMatchFolds() {
      $$('#detail-pane [data-mfold]').forEach(b => {
        b.onclick = () => {
          const open = b.getAttribute('aria-expanded') !== 'true';
          if (open) matchOpen.add(b.dataset.mfold); else matchOpen.delete(b.dataset.mfold);
          b.setAttribute('aria-expanded', open);
        };
      });
    }

    /* Готовый отзыв: то же, что видно в таблице, но словами и одним куском –
       преподаватель копирует его на портал, ничего не переписывая. */
    function wireFeedback(s, thr) {
      const list = s.students || [];
      $$('#detail-pane [data-fb]').forEach(b => {
        b.onclick = () => showFeedback(list[+b.dataset.fb], thr);
      });
      const all = $('#fb-all');
      if (all) all.onclick = () => showFeedback(list, thr);
    }

    function showFeedback(target, thr) {
      const many = Array.isArray(target);
      if (many && !target.length) { toast('В этой проверке нет работ'); return; }
      const build = det => many
        ? target.map(st => feedbackText(st, thr, det)).join('\n\n––––––––\n\n')
        : feedbackText(target, thr, det);

      confirmAction({
        title: many ? 'Отзывы по всей пачке' : 'Отзыв по файлу',
        sub: many ? `${target.length} ${plural(target.length, ['файл', 'файла', 'файлов'])}, подряд одним текстом`
                  : (target.fio || '') + (target.group ? ` · ${target.group}` : ''),
        body: `
          <label class="check" style="margin-bottom:10px;">
            <input type="checkbox" id="fb-details">
            <span>С подробностями проверки – что именно нашлось</span>
          </label>
          <textarea id="fb-text" class="fb-text" rows="${many ? 16 : 11}"
            aria-label="Текст отзыва">${esc(build(false))}</textarea>
          <p class="hint" style="margin:8px 0 0;">Текст можно поправить прямо здесь – копируется то,
            что осталось в поле.</p>`,
        okText: 'Копировать',
        cancelText: 'Закрыть',
        wide: true,
        onOk: () => copyText($('#fb-text').value,
                             many ? 'Отзывы скопированы' : 'Отзыв скопирован'),
      });

      const box = $('#fb-details');
      if (box) box.onchange = () => { $('#fb-text').value = build(box.checked); };
    }

    /* Список студентов свёрнут по умолчанию; состояние переживает
       перерисовку при опросе выполняющейся проверки. */
    function wireFold() {
      const head = $('#students-fold');
      if (!head) return;
      head.onclick = () => {
        foldOpen = head.getAttribute('aria-expanded') !== 'true';
        head.setAttribute('aria-expanded', foldOpen);
      };
    }

    /* Прервать идущую проверку: партию загрузили не ту, порог задали не тот –
       ждать полчаса до конца, чтобы начать заново, незачем. */
    function wireStop() {
      const b = $('#detail-pane [data-stop]');
      if (!b) return;
      b.onclick = () => confirmAction({
        title: 'Прервать проверку?',
        sub: 'Если сервер подтвердит отмену, проверка остановится. Отчёт не будет сохранён, '
           + 'отпечатки в базу не попадут.',
        body: `<p style="margin:0;font-size:13px;">Проверка <b class="mono">${jobLabel(b.dataset.stop)}</b></p>`,
        okText: 'Прервать', danger: true,
        onOk: async () => {
          if (await postAction(`/jobs/${b.dataset.stop}/cancel`)) { toast('Останавливаем проверку…'); load(); }
        },
      });
    }

    function wireDelete() {
      const b = $('#detail-pane [data-del]');
      if (!b || b.disabled) return;
      b.onclick = () => confirmAction({
        title: 'Удалить проверку?',
        sub: 'Отчёт и запись в истории будут удалены.' + (records[b.dataset.del]?.save_memory === false
          ? '' : ' Сохранённые отпечатки останутся в базе – их удаляют отдельно.'),
        body: `<p style="margin:0;font-size:13px;">Проверка <b class="mono">${jobLabel(b.dataset.del)}</b></p>`,
        okText: 'Удалить', danger: true,
        onOk: async () => {
          if (await postAction(`/jobs/${b.dataset.del}/delete`)) {
            toast('Проверка удалена');
            bumpNavCount(-1);
            selected = null;
            load();
          }
        },
      });
    }

    $('#detail-pane').addEventListener('click', event => {
      const button = event.target.closest('[data-move]');
      if (!button) return;
      const id = button.dataset.move;
      confirmAction({
        title: 'Переместить проверку ' + jobLabel(id),
        sub: 'Вместе с проверкой переместятся сохранённые отпечатки. Результат проверки не изменится.',
        body: '<div class="field"><label for="move-section">Раздел</label><select id="move-section"></select>'
          + '<span class="hint" id="move-visibility" aria-live="polite"></span></div>',
        okText: 'Переместить',
        onOk: async () => {
          const target = $('#move-section').value;
          try {
            await changeSection('/api/v1/jobs/' + id + '/section', 'PATCH', { section_id: target });
            window.location.assign(sectionUrl(target, id));
          } catch (err) { toast(err.message); }
        },
      });
      const select = $('#move-section');
      for (const option of sectionSelect.options) {
        if (option.value !== 'all') select.add(option.cloneNode(true));
      }
      select.value = records[id].section_id || '';
      select.onchange = () => {
        $('#move-visibility').textContent = select.selectedOptions[0]?.dataset.team
          ? 'Участники выбранной группы получат доступ к сохранённым отпечаткам.' : '';
      };
      select.onchange();
      select.focus();
    });

    const search = $('#job-search');
    if (search) search.oninput = e => { query = e.target.value.trim(); render(); };

    const clearOwnBtn = $('#clear-own');
    if (clearOwnBtn) clearOwnBtn.onclick = () => confirmAction({
      title: 'Очистить мои историю и базу отпечатков?',
      sub: 'Будут удалены только ваши проверки, их отчёты и сохранённые вами отпечатки. Отменить нельзя.',
      okText: 'Очистить мои данные', danger: true,
      onOk: async () => {
        if (await postAction('/jobs/clear')) { toast('Ваши история и база очищены'); load(); }
      },
    });

    const clearGlobalBtn = $('#clear-global');
    if (clearGlobalBtn) clearGlobalBtn.onclick = () => confirmAction({
      title: 'Удалить данные ВСЕХ преподавателей?',
      sub: 'Будут безвозвратно удалены все проверки, HTML-отчёты и отпечатки всей установки.',
      body: `<div class="field">
        <label for="clear-confirm-login">Для подтверждения введите свой логин <b class="mono">${esc(login)}</b></label>
        <input id="clear-confirm-login" type="text" autocomplete="off" spellcheck="false">
      </div>`,
      okText: 'Удалить всё', danger: true,
      onOk: async () => {
        const input = $('#clear-confirm-login');
        if (await postAction('/jobs/clear/all', { confirm_login: input ? input.value : '' })) {
          toast('Данные всех преподавателей удалены'); selected = null; load();
        }
      },
    });

    function showSection() {
      const id = sectionId();
      const all = sectionSelect.value === 'all';
      // Массовая очистка всегда затрагивает все разделы.
      if (clearOwnBtn) clearOwnBtn.hidden = !all;
      if (clearGlobalBtn) clearGlobalBtn.hidden = !all;
      $('#t-scope').textContent = all ? (seesAll ? 'по всем преподавателям' : 'ваших')
        : id ? 'в выбранном разделе' : 'без раздела';
      load();
    }
    showSection();
  }

  /* ── Экран «Новая проверка» ── */

  const uploadForm = $('#upload-form');
  if (uploadForm) initUpload();

  function initUpload() {
    const input = $('#file-input');
    const zone = $('#dropzone');
    const folder = $('#folder-input');
    const fileList = $('#file-list');
    const startBtn = $('#start-btn');
    const thr = $('#threshold');
    const modes = $$('input[name="mode"]');
    const selectedMode = () => modes.find(input => input.checked).value;
    const standard = $('#standard');
    const documentType = $('#document-type');
    const isOrd = () => standard.value === ORD_STANDARD;
    const selectedCriteria = () => activeInputs('.gost-cb:checked');

    const comparison = $('#comparison-scope');
    let preferredScope;
    function scopeOptions(preferred) {
      const selected = sectionSelect.selectedOptions[0];
      const nested = !!selected?.dataset.parent;
      comparison.replaceChildren();
      if (sectionId()) {
        comparison.add(new Option(nested ? 'Только в этом задании' : 'В разделе и всех его заданиях', 'section'));
        if (nested) comparison.add(new Option('Во всём родительском разделе', 'course'));
      }
      comparison.add(new Option('Во всей доступной базе', 'all'));
      comparison.add(new Option('Только внутри партии', 'batch'));
      if ([...comparison.options].some(o => o.value === preferred)) comparison.value = preferred;
    }
    function updateSection() {
      const selected = sectionSelect.selectedOptions[0];
      const shared = !!selected?.dataset.team;
      const full = uploadForm.dataset.sharesAll === '1';
      const visibility = [];
      if (sectionId()) visibility.push(selected.text + '.');
      if (shared) visibility.push('Участники выбранной группы смогут видеть и выгружать сохранённые отпечатки.');
      if (full) visibility.push('Ваши группы с обменом всем архивом также получат доступ к сохранённым отпечаткам.');
      if (!shared && !full) visibility.push('Сохранённые отпечатки не будут доступны коллегам по группе.');
      $('#section-hint').textContent = visibility.join(' ');
      const source = shared ? 'Работы участников выбранной группы' : 'Ваши работы';
      $('#memory-hint').textContent = {
        section: source + (selected?.dataset.parent ? ' по этому заданию.' : ' по разделу и всем вложенным заданиям.'),
        course: source + ' по всей дисциплине, включая другие задания.',
        all: 'Ваш архив и доступные по правилам групп работы коллег.',
        batch: 'Загруженные файлы сравниваются только между собой.',
      }[comparison.value];
      $('.btn-new').href = newCheckUrl(sectionId());
    }
    scopeOptions();
    sectionSelect.onchange = () => {
      window.history.replaceState(null, '', newCheckUrl(sectionId()));
      scopeOptions(preferredScope);
      updateSection();
    };
    comparison.onchange = () => {
      preferredScope = comparison.value;
      updateSection();
    };

    const mb = bytes => (bytes / 1048576).toFixed(1);
    const limitMb = parseInt(uploadForm.dataset.maxMb || '0', 10);

    /* Свой список выбранного, а не input.files: FileList доступен только для
       чтения, а файлы нужно проверять при добавлении, докладывать в несколько
       заходов и убирать по одному. Отправляется тоже он. */
    const OK_NAME = /\.(pdf|docx|odt|doc|zip)$/i;
    let picked = [];
    let overLimit = false;
    let locked = false;

    let readingFolders = 0;
    const updateStart = () => {
      const needsCriterion = selectedMode() === 'gost_only' && !selectedCriteria().length;
      $('#gost-required').hidden = !needsCriterion;
      startBtn.disabled = locked || readingFolders > 0 || !picked.length || overLimit || needsCriterion;
    };
    const updateMode = () => {
      const compare = selectedMode() === 'full';
      $('#comparison-settings').hidden = !compare;
      $('#scope-field').hidden = !compare;
      thr.disabled = !compare || locked;
      comparison.disabled = !compare || locked;
      updateSection();
      updateStart();
    };
    modes.forEach(input => input.addEventListener('change', updateMode));
    updateMode();
    const droppedPaths = new WeakMap();
    const filePath = f => droppedPaths.get(f) || f.webkitRelativePath || f.name;
    const same = (a, b) => filePath(a) === filePath(b) && a.size === b.size
      && a.lastModified === b.lastModified;

    const listNames = names => names.slice(0, 3).map(n => `«${n}»`).join(', ')
      + (names.length > 3 ? ` и ещё ${names.length - 3}` : '');

    /* Формат проверяем до отправки: перетащить можно что угодно, а узнавать об
       отказе после получаса загрузки – обидно. */
    const addFiles = list => {
      if (locked) return;
      const wrong = [], empty = [], dup = [];
      for (const f of list) {
        if (!OK_NAME.test(f.name)) wrong.push(f.name);
        else if (!f.size) empty.push(f.name);
        else if (picked.some(p => same(p, f))) dup.push(f.name);
        else picked.push(f);
      }
      if (wrong.length) toast(`Принимаются PDF, DOCX, ODT, DOC и ZIP. Не взято: ${listNames(wrong)}`);
      else if (empty.length) toast(`Пустой файл, брать нечего: ${listNames(empty)}`);
      else if (dup.length) toast(`Уже в списке: ${listNames(dup)}`);
      showFiles();
    };

    const showFiles = () => {
      const total = picked.reduce((s, f) => s + f.size, 0);
      overLimit = !!limitMb && total / 1048576 > limitMb;
      fileList.innerHTML = !picked.length ? '' :
        '<div class="stat-row">' + picked.map((f, i) =>
          `<span class="stat-chip">${esc(filePath(f))} · <b>${mb(f.size)} МБ</b>` +
          `<button type="button" class="chip-x" data-drop="${i}" title="Убрать файл"` +
          ` aria-label="Убрать ${esc(filePath(f))}">×</button></span>`).join('') + '</div>' +
        `<p class="hint" style="margin:8px 0 0;">Выбрано файлов: ${picked.length} · ${mb(total)} МБ` +
        (overLimit ? ` – больше допустимых ${limitMb} МБ, уберите лишние` : '') + '</p>';

      $$('#file-list [data-drop]').forEach(b => {
        b.disabled = locked;
        b.onclick = () => { picked.splice(+b.dataset.drop, 1); showFiles(); };
      });
      updateStart();
    };

    for (const picker of [input, folder]) {
      picker.addEventListener('change', () => {
        addFiles(picker.files);
        picker.value = '';
      });
    }
    const folderButton = $('#choose-folder');
    folderButton.hidden = !('webkitdirectory' in folder);
    folderButton.onclick = () => folder.click();

    async function readEntry(entry, files) {
      if (entry.isFile) {
        const file = await new Promise((ok, fail) => entry.file(ok, fail));
        droppedPaths.set(file, entry.fullPath.replace(/^\//, ''));
        files.push(file);
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        while (true) {
          const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail));
          if (!batch.length) break;
          for (const child of batch) await readEntry(child, files);
        }
      }
    }

    ['dragenter', 'dragover'].forEach(ev =>
      zone.addEventListener(ev, e => { e.preventDefault(); if (!locked) zone.classList.add('over'); }));
    ['dragleave', 'drop'].forEach(ev =>
      zone.addEventListener(ev, e => { e.preventDefault(); zone.classList.remove('over'); }));
    zone.addEventListener('drop', async e => {
      if (locked) return;
      // The browser makes the drag data store inaccessible after the event.
      const items = Array.from(e.dataTransfer.items || []).filter(item => item.kind === 'file');
      if (!items.length) { addFiles(e.dataTransfer.files); return; }
      const sources = items.map(item => ({
        entry: item.webkitGetAsEntry?.(), file: item.getAsFile(),
      }));
      readingFolders++;
      showFiles();
      try {
        const files = [];
        for (const {entry, file} of sources) {
          if (entry) await readEntry(entry, files);
          else if (file) files.push(file);
        }
        addFiles(files);
      } catch {
        toast('Не удалось прочитать папку. Выберите её через «Выбрать папку» или загрузите ZIP.');
      } finally {
        readingFolders--;
        showFiles();
      }
    });

    if (thr) thr.oninput = () => { $('#thr-val').textContent = thr.value + '%'; };

    const countGost = () => {
      const n = selectedCriteria().length;
      $('#gost-count').textContent = `${n} из ${activeInputs('.gost-cb').length}`;
      recalcWeights();
      updateStart();
    };
    $$('.gost-cb').forEach(cb => cb.onchange = countGost);
    $('#gost-all').onclick = () => { activeInputs('.gost-cb').forEach(c => c.checked = true); countGost(); };
    $('#gost-none').onclick = () => { activeInputs('.gost-cb').forEach(c => c.checked = false); countGost(); };

    const updateStandard = () => {
      $('#ord-settings').hidden = !isOrd();
      $('#archive-hint').hidden = isOrd();
      $('#criteria-title').textContent = 'Критерии ' + standardName(standard.value);
      $('#criteria-status').hidden = !isOrd();
      $$('[data-standard]').forEach(section => { section.hidden = section.dataset.standard !== standard.value; });
      $$('[data-document-types]').forEach(row => {
        row.hidden = !row.dataset.documentTypes.split(' ').includes(documentType.value);
      });
      // Не позволяем валидации скрытых полей заблокировать отправку другой формы.
      $$('.gost-cb,.w-in,#ord-settings input,#ord-settings select').forEach(el => {
        el.disabled = locked || !!el.closest('[hidden]');
      });
      countGost();
    };
    standard.onchange = documentType.onchange = updateStandard;
    updateStandard();

    /* Веса скрыты, пока преподаватель их не открыл: обычный запуск – это
       три клика, а не настройка формулы. */
    const wBtn = $('#gost-weights');
    if (wBtn) wBtn.onclick = () => {
      const on = wBtn.getAttribute('aria-pressed') !== 'true';
      wBtn.setAttribute('aria-pressed', on);
      wBtn.classList.toggle('primary', on);
      $$('.crit-list').forEach(l => l.classList.toggle('weighing', on));
      $('#weights-panel').hidden = !on;
      recalcWeights();
    };

    /* Пока партия загружается и проверяется, поля формы заперты: параметры уже
       ушли на сервер вместе с файлами, и сдвинутый ползунок или снятая галочка
       на идущую проверку не влияют – а выглядит так, будто влияют. Кнопку
       «Прервать» и показ весов не трогаем: смотреть и останавливать можно. */
    const LOCKABLE = '#file-input,#folder-input,#choose-folder,input[name="mode"],#standard,'
      + '#section-select,#section-create,'
      + '#grade-scale,#gost-all,#gost-none,#w-equal';

    const setLocked = on => {
      locked = on;
      $$(LOCKABLE).forEach(el => { el.disabled = on; });
      updateStandard();
      updateMode();
      zone.classList.toggle('off', on);
      uploadForm.classList.toggle('locked', on);
      showFiles();          // крестики «убрать файл» и кнопка запуска – там же
    };

    /* Полоса идёт сквозная: первые UPLOAD_SHARE процентов – передача файлов на
       сервер, остальное – сама проверка. Иначе при загрузке пачки отчётов
       страница минутами стоит на нуле: fetch не сообщает, сколько уже ушло. */
    const UPLOAD_SHARE = 15;

    const setBar = (pct, step) => {
      const v = Math.max(0, Math.min(100, Math.round(pct)));
      $('#run-pct').textContent = v + '%';
      $('#run-bar').style.width = v + '%';
      if (step != null) $('#run-step').textContent = step;
    };

    /* Идущий запрос: по нему «Прервать» обрывает передачу файлов, пока сама
       проверка ещё не запущена и останавливать на сервере нечего. Отдельная
       отметка нужна потому, что между кусками запроса нет – оборвать в этот
       миг нечего, а решение уже принято. */
    let sending = null;
    let aborting = false;

    /* Запрос с телом: XHR, а не fetch, – нужен ход отправки. */
    const send = (url, data, onSent) => new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      sending = xhr;
      xhr.open('POST', url);
      xhr.setRequestHeader('X-CSRF-Token', CSRF);
      xhr.setRequestHeader('Accept', 'application/json');
      if (onSent) xhr.upload.onprogress = e => {
        if (e.lengthComputable) onSent(e.loaded);
      };
      xhr.onloadend = () => { sending = null; };
      xhr.onabort = () => {
        const err = new Error('Загрузка прервана');
        err.aborted = true;      // повторять нечего: оборвали сами
        reject(err);
      };
      xhr.onload = () => {
        let out;
        try { out = JSON.parse(xhr.responseText); } catch { /* Render the response error below. */ }
        if (xhr.status < 200 || xhr.status >= 300 || !out || typeof out !== 'object') {
          const err = new Error(out?.error || (xhr.status >= 400 ? `Сервер ответил ${xhr.status}`
            : 'Сервер не подтвердил загрузку. Обновите страницу и проверьте вход в систему.'));
          err.status = xhr.status;
          reject(err);
        } else resolve(out);
      };
      xhr.onerror = () => reject(new Error('Связь с сервером прервалась'));
      xhr.ontimeout = () => reject(new Error('Сервер не ответил вовремя'));
      xhr.send(data);
    });

    /* Файлы уходят кусками: партия за курс – это гигабайты, одним запросом
       столько не проходит (лимит nginx, таймаут, память). Куски пишутся на
       сервере в один каталог, проверка запускается после последнего. */
    const sendFiles = async (files, extra) => {
      const start = await send('/upload/start', new FormData());
      if (!start.upload_id) throw new Error('Сервер не подтвердил начало загрузки.');
      const chunkSize = start.chunk_size || 16 * 1048576;
      const totalBytes = files.reduce((s, f) => s + f.size, 0);
      let doneBytes = 0;

      const show = sent => setBar(
        totalBytes ? (doneBytes + sent) / totalBytes * UPLOAD_SHARE : 0,
        `Загрузка на сервер – ${mb(doneBytes + sent)} из ${mb(totalBytes)} МБ…`);

      /* Кусок помечен смещением, поэтому повтор после обрыва связи не
         задваивает байты – сервер узнаёт уже записанное и пропускает его. */
      const stopped = () => Object.assign(new Error('Загрузка прервана'), { aborted: true });

      const sendChunk = async (f, idx, off) => {
        for (let attempt = 1; ; attempt++) {
          if (aborting) throw stopped();
          const part = new FormData();
          part.append('upload_id', start.upload_id);
          part.append('name', f.name);
          /* Номер файла в партии: по одному имени сервер не отличит второй
             «отчет.pdf» от повтора куска первого – и молча терял работу. */
          part.append('idx', String(idx));
          part.append('offset', String(off));
          part.append('chunk', f.slice(off, off + chunkSize), 'part');
          try {
            const reply = await send('/upload/part', part, sent => show(sent));
            if (reply.ok !== true) throw new Error('Сервер не подтвердил получение файла.');
            return;
          } catch (err) {
            // Отказ по сути – не тот файл, нет прав, превышен объём – повторять
            // бессмысленно. Повтор только для обрыва связи и сбоя сервера.
            const worth = !err.aborted && (!err.status || err.status >= 500);
            if (!worth || attempt >= 3) throw err;
            setBar(totalBytes ? doneBytes / totalBytes * UPLOAD_SHARE : 0,
              `Связь прервалась, повтор ${attempt} из 3…`);
            await new Promise(r => setTimeout(r, 1500 * attempt));
          }
        }
      };

      try {
        for (const [idx, f] of files.entries()) {
          for (let off = 0; off < f.size || off === 0; off += chunkSize) {
            await sendChunk(f, idx, off);
            doneBytes += Math.min(chunkSize, f.size - off);
            show(0);
          }
        }
        // Прервать могли и на последнем куске: файлы у сервера целиком, но
        // запускать по ним проверку уже не надо – здесь их ещё уберут.
        if (aborting) throw stopped();
      } catch (err) {
        const cancel = new FormData();
        cancel.append('upload_id', start.upload_id);
        send('/upload/cancel', cancel).catch(() => { /* уже неважно */ });
        throw err;
      }

      /* Прерывать больше нечего: куски у сервера, остаётся получить номер
         проверки. Кнопка вернётся, когда прерывать станет что – саму проверку. */
      cancelBtn.hidden = true;
      setBar(UPLOAD_SHARE, 'Файлы приняты, готовим проверку…');
      extra.append('upload_id', start.upload_id);
      const out = await send('/upload/finish', extra);
      if (!out.job_id) throw new Error('Не удалось начать проверку');
      return out.job_id;
    };

    /* ── Лист ожидания ── */

    const panel = $('#run-panel');
    const runTitle = $('#run-title');
    const runHint = $('#run-hint');
    const uploadHint = runHint.textContent;
    const cancelBtn = $('#run-cancel');
    const openLink = $('#run-open');
    const reportLink = $('#run-report');
    let watched = null;

    const showRun = j => {
      $('#run-section').hidden = !j.section_label;
      $('#run-section').textContent = j.section_label || '';
      openLink.href = sectionUrl(j.section_id || 'all', watched);
      openLink.textContent = j.section_id ? 'К проверкам раздела' : 'Ко всем проверкам';
      setBar(UPLOAD_SHARE + (j.progress || 0) * (100 - UPLOAD_SHARE) / 100, j.step || '');
      $$('[data-run-comparison]').forEach(el => { el.hidden = j.mode === 'gost_only'; });
      $('#run-files').textContent = `${j.done_files || 0} / ${j.total || 0}`;
      $('#run-pairs').textContent = j.text_pairs || 0;
      $('#run-imgs').textContent = j.img_pairs || 0;
    };

    /* redirect – проверку только что запустили с этой страницы: дождались конца
       и ушли к результату. Восстановленную после перезагрузки никуда не уводим,
       иначе набранная рядом следующая партия пропала бы. */
    const watch = (jobId, redirect, nextSection = sectionId()) => {
      watched = jobId;
      runHint.hidden = false;
      runHint.textContent = 'Страницу можно закрыть. Проверка продолжится на сервере, результат появится в списке проверок.';
      panel.hidden = false;
      cancelBtn.hidden = false;
      openLink.hidden = false;
      reportLink.hidden = true;
      setLocked(true);        // и при запуске отсюда, и при восстановлении

      const finish = j => {
        watched = null;
        if (redirect) { window.location.href = sectionUrl(j.section_id || 'all', jobId); return; }
        // Согласие на сохранение прошлой партии не переносим на новую.
        $('#save-memory').checked = false;
        sectionSelect.value = nextSection;
        scopeOptions();
        setLocked(false);
        runHint.hidden = true;
        cancelBtn.hidden = true;
        runTitle.textContent = j.status === 'done' ? 'Проверка завершена'
          : j.status === 'cancelled' ? 'Проверка прервана' : 'Проверка не выполнена';
        if (j.status === 'done') {
          reportLink.href = `/report/${jobId}`;
          reportLink.hidden = false;
        }
        toast(runTitle.textContent);
      };

      const poll = async () => {
        if (watched !== jobId) return;      // за это время запустили следующую
        let j;
        try {
          j = await requestJson(`/status/${jobId}`);
          if (!['processing', 'done', 'cancelled', 'error'].includes(j.status)) {
            throw new Error('Сервер не вернул статус проверки.');
          }
        } catch (err) {
          if (watched !== jobId) return;
          if (err.status === 404 || accessDenied(err)) {
            watched = null;
            sectionSelect.value = nextSection;
            scopeOptions();
            setLocked(false);
            cancelBtn.hidden = true;
            runHint.hidden = true;
            runTitle.textContent = 'Статус проверки недоступен';
            $('#run-step').textContent = err.status === 404 ? 'Проверка не найдена.' : err.message;
          } else {
            $('#run-step').textContent = err.message + ' Повторяем запрос статуса…';
            setTimeout(poll, 2000);
          }
          return;
        }
        if (watched !== jobId) return;
        showRun(j);
        if (j.status === 'processing') { setTimeout(poll, 1500); return; }
        finish(j);
      };
      poll();
    };

    /* Проверка идёт на сервере и переживает перезагрузку страницы. Без этого
       после обновления оставалась пустая форма, и по ней нельзя было понять,
       идёт ли проверка вообще. */
    const restore = async () => {
      if (locked || watched) return;
      let list;
      try {
        list = await requestJson('/jobs/active');
      } catch (err) {
        if (accessDenied(err)) toast(err.message);
        else setTimeout(restore, 2000);
        return;
      }
      if (!list.length || watched || locked) return;
      modes.forEach(input => { input.checked = input.value === (list[0].mode || 'full'); });
      // Преподаватель мог открыть форму из другого раздела для следующей партии.
      const nextSection = sectionId();
      sectionSelect.value = list[0].section_id || '';
      scopeOptions(list[0].comparison_scope || (list[0].use_memory === false ? 'batch' : null));
      standard.value = list[0].standard || '7.32-2017';
      if (isOrd()) {
        documentType.value = list[0].document_type || 'generic';
        $('#long-term').checked = !!list[0].long_term;
        $('#save-memory').checked = !!list[0].save_memory;
      }
      showRun(list[0]);
      watch(list[0].job_id, false, nextSection);
    };
    restore();

    cancelBtn.onclick = () => {
      // Номер берём на нажатии: пока висит вопрос, проверка могла и закончиться.
      const jobId = watched;
      if (jobId) {
        confirmAction({
          title: 'Прервать проверку?',
          sub: 'Если сервер подтвердит отмену, проверка остановится. Отчёт не будет сохранён, '
             + 'отпечатки в базу не попадут.',
          okText: 'Прервать проверку', danger: true,
          onOk: async () => {
            if (await postAction(`/jobs/${jobId}/cancel`)) toast('Останавливаем проверку…');
          },
        });
        return;
      }
      confirmAction({
        title: 'Прервать загрузку файлов?',
        sub: 'Переданные куски будут удалены с сервера, проверка не начнётся.',
        okText: 'Прервать загрузку', danger: true,
        onOk: () => { aborting = true; if (sending) sending.abort(); },
      });
    };

    uploadForm.addEventListener('submit', async e => {
      e.preventDefault();
      if (locked || readingFolders) return;
      const files = picked.slice();
      if (!files.length) { toast('Сначала выберите документы'); return; }
      if (overLimit) {
        const totalMb = files.reduce((s, f) => s + f.size, 0) / 1048576;
        toast(`Выбрано ${totalMb.toFixed(0)} МБ – больше допустимых ${limitMb} МБ`);
        return;
      }

      const data = new FormData();
      const mode = selectedMode();
      const criteria = selectedCriteria();
      if (mode === 'gost_only' && !criteria.length) {
        toast('Выберите хотя бы один критерий ГОСТ.');
        return;
      }
      data.append('mode', mode);
      data.append('section_id', sectionId());
      data.append('standard', standard.value);
      if (isOrd()) {
        data.append('document_type', documentType.value);
        data.append('long_term', $('#long-term').checked ? '1' : '0');
        data.append('save_memory', $('#save-memory').checked ? '1' : '0');
      }
      if (mode === 'full') {
        data.append('threshold', (thr.value / 100).toFixed(2));
        data.append('comparison_scope', comparison.value);
      }
      data.append('gost', criteria.map(c => c.value).join(','));
      data.append('weights', activeInputs('.w-in').map(i => `${i.dataset.code}:${i.value || 0}`).join(','));
      const scale = $('#grade-scale');
      if (scale) data.append('scale', scale.value);

      setLocked(true);
      watched = null;
      aborting = false;
      panel.hidden = false;
      showRun({mode, section_id: sectionId(),
               section_label: sectionId() ? sectionSelect.selectedOptions[0].text : ''});
      /* Кнопка запуска – внизу длинной формы, а лист ожидания появляется
         вверху. Без прокрутки казалось бы, что нажатие ничего не сделало.
         Прокручивается не окно, а .scroll: у .app высота в экран. */
      (panel.closest('.scroll') || document.scrollingElement).scrollTo({
        top: 0,
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      });
      runTitle.textContent = 'Загрузка файлов';
      runHint.hidden = false;
      runHint.textContent = uploadHint;
      cancelBtn.hidden = false;
      openLink.hidden = true;         // уход со страницы оборвал бы передачу
      reportLink.hidden = true;
      setBar(0, 'Загрузка файлов на сервер…');

      let jobId;
      try {
        jobId = await sendFiles(files, data);
      } catch (err) {
        panel.hidden = true;
        setLocked(false);
        toast(err.aborted ? 'Загрузка прервана' : err.message);
        return;
      }

      runTitle.textContent = 'Идёт проверка';
      bumpNavCount(1);        // проверка уже в истории, а страница не менялась
      watch(jobId, true);
    });
  }

  /* ── Экран «База отчётов» ── */

  const baseSearch = $('#base-search');
  if (baseSearch) {
    baseSearch.oninput = () => {
      const q = baseSearch.value.trim().toLowerCase();
      $$('#base-body tr[data-hay]').forEach(tr => {
        tr.hidden = !!q && !tr.dataset.hay.includes(q);
      });
    };
  }

  $$('[data-forget]').forEach(btn => {
    btn.onclick = () => confirmAction({
      title: 'Удалить отпечаток из базы?',
      sub: 'Работа перестанет участвовать в поиске заимствований. Готовые отчёты не изменятся.',
      body: `<p style="margin:0;font-size:13px;">${esc(btn.dataset.who)}</p>`,
      okText: 'Удалить', danger: true,
      onOk: async () => {
        if (await postAction('/memory/delete', { key: btn.dataset.forget })) {
          toast('Отпечаток удалён'); btn.closest('tr').remove();
        }
      },
    });
  });

  /* ── Экран «Обзор»: график и полосы ── */

  const lineWrap = $('#line-chart');
  if (lineWrap) {
    const data = JSON.parse(lineWrap.dataset.series || '[]');   // [["25.07.2026", 12], …]

    function draw() {
      if (!data.length) { lineWrap.innerHTML = '<div class="empty">Пока нет проверок.</div>'; return; }
      const w = lineWrap.clientWidth || 460, h = 190;
      const pad = { l: 32, r: 10, t: 10, b: 24 };
      const values = data.map(d => d[1]);
      const max = Math.max(4, ...values);
      const x = i => data.length === 1 ? pad.l + (w - pad.l - pad.r) / 2
        : pad.l + i * (w - pad.l - pad.r) / (data.length - 1);
      const y = v => pad.t + (1 - v / max) * (h - pad.t - pad.b);
      const line = data.map((d, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(d[1]).toFixed(1)}`).join('');
      const grid = [0, max / 2, max].map(v =>
        `<line x1="${pad.l}" x2="${w - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line-soft)" stroke-width="1"/>
         <text x="0" y="${y(v) + 4}" font-size="10" fill="var(--muted)">${Math.round(v)}</text>`).join('');
      const last = data.length - 1;

      lineWrap.innerHTML =
        `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Число проверок по дням">
          ${grid}
          <text x="${x(0)}" y="${h - 5}" font-size="10" fill="var(--muted)" text-anchor="${last ? 'start' : 'middle'}">${data[0][0].slice(0, 5)}</text>
          ${last ? `<text x="${x(last)}" y="${h - 5}" font-size="10" fill="var(--muted)" text-anchor="end">${data[last][0].slice(0, 5)}</text>` : ''}
          <path d="${line}L${x(last)},${y(0)}L${x(0)},${y(0)}Z" fill="var(--brand)" opacity=".09"/>
          <path d="${line}" fill="none" stroke="var(--brand)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
          <circle cx="${x(last)}" cy="${y(data[last][1])}" r="3.4" fill="var(--brand)" stroke="var(--surface)" stroke-width="2"/>
          <line id="cross" x1="0" x2="0" y1="${pad.t}" y2="${h - pad.b}" stroke="var(--muted)" stroke-width="1" opacity="0"/>
        </svg>
        <div class="tip" id="line-tip"></div>`;

      const svg = lineWrap.querySelector('svg');
      const tip = $('#line-tip', lineWrap);
      const cross = svg.querySelector('#cross');
      svg.addEventListener('pointermove', ev => {
        const r = svg.getBoundingClientRect();
        const px = (ev.clientX - r.left) / r.width * w;
        let i = data.length === 1 ? 0
          : Math.round((px - pad.l) / ((w - pad.l - pad.r) / (data.length - 1)));
        i = Math.max(0, Math.min(data.length - 1, i));
        cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i));
        cross.setAttribute('opacity', '.35');
        tip.style.opacity = 1;
        tip.style.left = (x(i) / w * 100) + '%';
        tip.style.top = (y(data[i][1]) / h * r.height) + 'px';
        tip.innerHTML = `${esc(data[i][0])} · <span class="mono">${data[i][1]}</span>`;
      });
      svg.addEventListener('pointerleave', () => {
        tip.style.opacity = 0; cross.setAttribute('opacity', '0');
      });
    }

    draw();
    window.redrawCharts = draw;
    addEventListener('resize', draw);
  }
})();
