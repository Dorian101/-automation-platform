const billingStyle = el('style');
billingStyle.textContent = `
  .billing-bar, .billing-row, .billing-actions { display:flex; align-items:center; gap:.65rem; flex-wrap:wrap; }
  .billing-bar { margin-bottom:1.6rem; }
  .billing-bar .btn { font-size:.85rem; padding:.5rem .7rem; }
  .billing-bar .btn:last-child { margin-left:auto; }
  .billing-bar [aria-pressed=true] { color:var(--text); border-color:var(--accent); }
  .billing-date { margin:1.5rem 0 .5rem; font-size:.9rem; color:var(--muted); }
  .billing-date.late { color:#da4545; }
  .billing-date.today { color:#cf7415; }
  .billing-row { border:1px solid var(--border); border-radius:10px; padding:.85rem 1rem; margin:.5rem 0; }
  .billing-row button:not(.btn) { font:inherit; text-align:left; background:none; color:inherit; cursor:pointer; border:0; padding:0; flex:1 1 11rem; overflow-wrap:anywhere; }
  .billing-row small { display:block; color:var(--muted); margin-top:.3rem; }
  .billing-row strong { font-variant-numeric:tabular-nums; }
  .billing-row .btn { padding:.4rem .65rem; font-size:.85rem; }
  .billing-modal { width:min(28rem,90vw); max-height:88dvh; color:var(--text); overflow:auto; box-sizing:border-box; }
  .billing-modal::backdrop { background:rgba(10,12,16,.6); }
  .billing-modal .field { margin-bottom:.7rem; }
  .billing-modal input,.billing-modal select { width:100%; box-sizing:border-box; }
  .billing-modal h2 { overflow-wrap:anywhere; }
  .billing-modal a { color:var(--accent); }
  .billing-modal .billing-actions { margin-top:1rem; }
  .billing-modal .err { color:#da4545; }
  @media(max-width:550px) {
    .billing-row button:not(.btn) { flex-basis:100%; }
    .billing-row strong { margin-right:auto; }
    .billing-bar .btn { font-size:.8rem; padding:.4rem; }
  }
`;
document.head.appendChild(billingStyle);

function billingButton(label, run, primary = false) {
  const button = el('button', primary ? 'btn' : 'btn ghost', label);
  button.type = 'button';
  button.onclick = () => run(button);
  return button;
}

function billingDate(day) {
  return new Date(day + 'T12:00:00').toLocaleDateString('ru-RU', {
    day: 'numeric', month: 'long', year: 'numeric',
  });
}

function billingDialog(mode, item = {}) {
  const data = view.subscriptions;
  const tab = view.keep.tab;
  const dialog = el('dialog', 'dialog billing-modal dialog-overlay-active');
  const form = el('form');
  const head = el('div', 'dhead');
  const title = mode === 'add' ? 'Новая подписка' : mode === 'edit' ? 'Изменить подписку' : item.name;
  const close = billingButton('×', () => dialog.close());
  close.setAttribute('aria-label', 'Закрыть');
  head.append(el('h2', null, title), close);
  const actions = el('div', 'billing-actions');
  const error = el('div', 'err');
  error.setAttribute('role', 'alert');
  const key = item.id ? { id: item.id, revision: item.revision } : {};
  function field(name, label, value, options, type = 'text') {
    const wrap = el('div', 'field');
    const caption = el('label', null, label);
    const input = el(options ? 'select' : 'input');
    input.name = name;
    input.id = 'billing-' + name;
    caption.htmlFor = input.id;
    if (options) {
      for (const [id, text] of Object.entries(options)) input.add(new Option(text, id));
    } else {
      input.type = type;
      input.required = name !== 'url';
      if (name === 'amount' || name === 'rubles') input.inputMode = 'decimal';
    }
    input.value = value || '';
    wrap.append(caption, input);
    form.appendChild(wrap);
  }
  async function submit(action, body, button) {
    await send(action, { ...key, ...body }, button);
    if (message.hidden) dialog.close();
    else error.textContent = message.textContent;
  }
  if (mode === 'menu') {
    if (item.url) {
      const link = el('a', null, 'Управлять на сайте сервиса ↗');
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      form.append(link);
    }
    actions.append(billingButton('Изменить', () => {
      dialog.close();
      billingDialog('edit', item);
    }));
    const labels = { active: 'Возобновить', paused: 'Приостановить', archived: 'В архив' };
    for (const status of tab === 'archived' ? ['active'] : ['active', 'paused', 'archived']) {
      if (status !== tab) actions.append(billingButton(labels[status], b => submit('status', {status}, b)));
    }
    actions.append(billingButton('Удалить', b => {
      if (confirm('Удалить подписку «' + item.name + '»?')) submit('delete', {}, b);
    }));
    form.onsubmit = e => e.preventDefault();
  } else {
    if (mode === 'pay') {
      key.payable = item.payable;
      form.append(el('p', null, billingDate(item.payable) + ' · ' + item.price));
      if (item.category_id && item.currency !== 'RUB') field('rubles', 'Фактически списано, ₽');
      form.append(el('p', 'hint', item.category_id
        ? 'Расход попадёт в категорию «' + (data.categories[item.category_id] || 'недоступна') + '».'
        : 'Категория не выбрана. В расходы платёж не попадёт.'));
    } else {
      field('name', 'Название', item.name);
      field('amount', 'Сумма', item.amount);
      field('currency', 'Валюта', item.currency || 'RUB', data.currencies);
      field('period', 'Периодичность', item.period || 'month', data.periods);
      field('due', 'Следующее списание', item.due || data.today, null, 'date');
      field('payment', 'Тип оплаты', item.payment || 'auto', data.payments);
      field('category_id', 'Категория расходов', item.category_id, {'': 'Не записывать в расходы', ...data.categories});
      field('url', 'Ссылка на управление', item.url, null, 'url');
      form.append(el('p', 'hint', 'Напоминание за день до платежа в 09:00.'));
    }
    const save = el('button', 'btn', mode === 'pay' ? 'Подтвердить оплату' : 'Сохранить');
    actions.append(save, billingButton('Отмена', () => dialog.close()));
    form.onsubmit = e => {
      e.preventDefault();
      submit(mode, Object.fromEntries(new FormData(form)), save);
    };
  }
  form.append(error, actions);
  dialog.append(head, form);
  document.body.append(dialog);
  dialog.onclose = () => dialog.remove();
  dialog.showModal();
  (form.querySelector('input') || close).focus();
}

function drawSubscriptions(data) {
  const tab = view.keep.tab;
  const active = tab === 'active';
  const bar = el('div', 'billing-bar');
  for (const [id, label] of Object.entries(data.tabs)) {
    const button = billingButton(label, b => send('view', {tab:id}, b));
    button.setAttribute('aria-pressed', String(id === tab));
    bar.append(button);
  }
  bar.append(billingButton('+ Добавить', () => billingDialog('add'), true));
  root.append(bar);
  if (!data.items.length) root.append(el('p', 'empty', active ? 'Добавьте первую подписку или регулярный платёж.' : 'Здесь пока нет подписок.'));
  let last;
  for (const item of data.items) {
    if (active && item.due !== last) {
      const state = item.due < data.today ? 'late' : item.due === data.today ? 'today' : '';
      const prefix = state === 'late' ? 'Просрочено · ' : state === 'today' ? 'Сегодня · ' : '';
      root.append(el('h2', 'billing-date ' + state, prefix + billingDate(item.due)));
      last = item.due;
    }
    const row = el('div', 'billing-row');
    const edit = el('button');
    edit.onclick = () => billingDialog('edit', item);
    const info = [data.periods[item.period], data.payments[item.payment], data.categories[item.category_id]];
    edit.append(el('b', null, item.name), el('small', null, info.filter(Boolean).join(' · ')));
    row.append(edit, el('strong', null, item.price));
    if (active && item.payable) {
      const label = item.payment === 'manual' ? 'Оплачено' : 'Подтвердить списание';
      row.append(billingButton(label, () => billingDialog('pay', item), true));
    }
    const menu = billingButton('•••', () => billingDialog('menu', item));
    menu.setAttribute('aria-label', 'Управление — ' + item.name);
    row.append(menu);
    root.append(row);
  }
}
SECTIONS.push(['subscriptions', drawSubscriptions]);
draw();
