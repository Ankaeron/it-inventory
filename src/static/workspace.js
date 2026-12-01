const screen = document.querySelector('#screen');
const feedback = document.querySelector('#feedback');
const select = selector => document.querySelector(selector);
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]
));
const options = values => values.map(value => '<option>' + escape(value) + '</option>').join('');
const badge = value => '<span class="tag">' + escape(value) + '</span>';
const headings = ['Инв. номер', 'Модель', 'Местоположение', 'Ответственный', 'Состояние'];
const findings = ['Не проверено', 'Подтверждено', 'Не найдено', 'Другое место'];
let data;
let view = 'registry';
let selected;
let busy = false;

function table(head, rows) {
    return '<div class="scroll"><table><thead><tr>' +
        head.map(value => '<th scope="col">' + value + '</th>').join('') +
        '</tr></thead><tbody>' + rows.map(row =>
            '<tr>' + row.map(cell => '<td>' + cell + '</td>').join('') + '</tr>'
        ).join('') + '</tbody></table></div>';
}

function notice(message = '', kind = '') {
    feedback.textContent = message;
    feedback.className = kind;
}

async function request(path, body) {
    const response = await fetch('/workspace/' + path, body === undefined ? { cache: 'no-store' } : {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || 'Запрос не выполнен.');
    return payload;
}

async function update(path, body, next, message) {
    if (busy) return;
    busy = true;
    notice();
    const controls = screen.querySelectorAll('button:enabled, input:enabled, select:enabled');
    controls.forEach(control => { control.disabled = true; });
    try {
        const result = await request(path, body);
        data = await request('data');
        if (result.id) selected = result.id;
        render(next);
        notice(message);
    } catch (error) {
        notice(error.message || 'Не удалось сохранить данные.', 'error');
    } finally {
        controls.forEach(control => { control.disabled = false; });
        busy = false;
    }
}

function registry() {
    const devices = data.devices;
    screen.innerHTML = '<div class="heading"><h1>Реестр техники</h1><button class="action" id="create">Добавить технику</button></div>' +
        '<div class="summary"><div><b>' + devices.length + '</b>Всего в реестре</div><div><b>' +
        devices.filter(d => d.state === 'В эксплуатации').length + '</b>В эксплуатации</div><div><b>' +
        devices.filter(d => d.state === 'В ремонте').length + '</b>В ремонте</div></div>' +
        '<div class="toolbar"><input id="search" type="search" aria-label="Поиск по номеру, модели или серийному номеру" placeholder="Номер, модель или серийный номер">' +
        '<select id="status" aria-label="Статус">' + options(['Все статусы', ...Object.keys(data.transitions)]) +
        '</select></div><div class="panel table" id="results"></div>';
    function filter() {
        const query = select('#search').value.trim().toLowerCase();
        const state = select('#status').value;
        const rows = devices.filter(d => (state === 'Все статусы' || d.state === state) &&
            [d.id, d.name, d.serial].some(value => value.toLowerCase().includes(query)));
        select('#results').innerHTML = rows.length ? table(headings, rows.map(d => [
            '<button class="link" data-equipment="' + escape(d.id) + '">' + escape(d.id) + '</button>',
            escape(d.name), escape(d.location), escape(d.person || '—'), badge(d.state)
        ])) : '<p class="panel">Техника по этим условиям не найдена.</p>';
        document.querySelectorAll('[data-equipment]').forEach(button => button.onclick = () => {
            selected = button.dataset.equipment;
            render('card');
        });
    }
    select('#search').oninput = filter;
    select('#status').onchange = filter;
    select('#create').onclick = () => render('create');
    filter();
}

function create() {
    screen.innerHTML = '<h1>Добавление техники</h1><div class="panel"><form id="create-form">' +
        '<label>Инвентарный номер<input name="id" required maxlength="24"></label><label>Тип<select name="type">' +
        options(['Ноутбук', 'Системный блок', 'Монитор', 'Принтер', 'Другое']) +
        '</select></label><label>Модель<input name="name" required maxlength="80"></label>' +
        '<label>Серийный номер<input name="serial" maxlength="80"></label><button class="action">Сохранить</button>' +
        '<button type="button" id="cancel">Отмена</button></form></div>';
    select('#cancel').onclick = () => render('registry');
    select('#create-form').onsubmit = event => {
        event.preventDefault();
        update('equipment', Object.fromEntries(new FormData(event.target)), 'card', 'Карточка создана.');
    };
}

function card() {
    const d = data.devices.find(device => device.id === selected);
    if (!d) return render('registry');
    const actions = Object.keys(data.transitions[d.state]);
    screen.innerHTML = '<div class="heading"><h1>' + escape(d.id) + ' · ' + escape(d.name) +
        '</h1><button id="back">К реестру</button></div><div class="grid"><div class="panel">' +
        '<h2>Карточка техники</h2><dl><dt>Тип</dt><dd>' + escape(d.type) + '</dd><dt>Серийный номер</dt><dd>' +
        escape(d.serial || '—') + '</dd><dt>Местоположение</dt><dd>' + escape(d.location) +
        '</dd><dt>Ответственный</dt><dd>' + escape(d.person || '—') + '</dd><dt>Состояние</dt><dd>' +
        badge(d.state) + '</dd></dl></div><div class="panel"><h2>Учётная операция</h2>' +
        (actions.length ? '<form id="operation"><label>Операция<select id="action">' + options(actions) +
            '</select></label><div id="destination"></div><label>Основание<input id="basis" required maxlength="80" placeholder="Номер документа"></label>' +
            '<button class="action">Провести</button></form>' : '<p class="muted">Техника списана. Доступна история операций.</p>') +
        '</div></div><div class="panel table"><h2>История операций</h2>' + (d.events.length ?
            table(['Дата', 'Операция', 'Куда или кому', 'Основание'], [...d.events].reverse().map(e => e.map(escape))) :
            '<p class="panel">Записей пока нет.</p>') + '</div>';
    select('#back').onclick = () => render('registry');
    if (!actions.length) return;
    function destination() {
        const needsPerson = ['Выдача', 'Перемещение'].includes(select('#action').value);
        select('#destination').innerHTML = needsPerson ?
            '<label>Новое место<select id="place">' + options(Object.keys(data.destinations)) +
            '</select></label><label>Ответственный<select id="person"></select></label>' : '';
        if (needsPerson) {
            const people = () => { select('#person').innerHTML = options(data.destinations[select('#place').value]); };
            select('#place').onchange = people;
            people();
        }
    }
    select('#action').onchange = destination;
    destination();
    select('#operation').onsubmit = event => {
        event.preventDefault();
        update('equipment/' + d.key + '/operations', {
            operation: select('#action').value, basis: select('#basis').value,
            place: select('#place')?.value, person: select('#person')?.value
        }, 'card', 'Операция проведена. История обновлена.');
    };
}

function inventory() {
    const session = data.session;
    const rows = session?.lines ?? [];
    screen.innerHTML = '<div class="heading"><h1>Инвентаризация' +
        (session ? ' ИНВ-' + String(session.id).padStart(3, '0') : '') + '</h1>' +
        (session ? badge(session.closed ? 'Закрыта' : 'Открыта') : '') + '</div>' +
        (session ? '<p class="muted">Проверено ' + rows.filter(row => row.finding).length + ' из ' + rows.length +
            '</p><div class="panel table">' + table(['Инв. номер', 'Модель', 'По данным реестра', 'Результат проверки'],
                rows.map(row => [escape(row.id), escape(row.name), escape(row.location), session.closed ? escape(row.finding) :
                    '<select data-count="' + escape(row.id) + '" aria-label="Результат для ' + escape(row.id) + '">' +
                    options(findings) + '</select>'])) + '</div>' : '<p class="muted">Инвентаризация ещё не открыта.</p>') +
        (session && !session.closed ? '<button class="action" id="close-count">Закрыть инвентаризацию</button>' :
            (session ? '<p>Расхождения зафиксированы. Исправления оформляются отдельными операциями.</p>' : '') +
            '<button class="action" id="open-count">Начать инвентаризацию</button>');
    document.querySelectorAll('[data-count]').forEach(control => {
        const row = rows.find(row => row.id === control.dataset.count);
        control.value = row.finding || findings[0];
        control.onchange = () => update('count/' + session.id, {
            id: row.id, finding: control.value === findings[0] ? null : control.value
        }, 'inventory', 'Результат сохранён.');
    });
    if (select('#close-count')) {
        select('#close-count').onclick = () => update('count/' + session.id, { close: true }, 'inventory', 'Инвентаризация закрыта.');
    } else {
        select('#open-count').onclick = () => update('count', {}, 'inventory', 'Инвентаризация открыта.');
    }
}

function reports() {
    const summary = Object.keys(data.transitions).map(state => [
        state, data.devices.filter(d => d.state === state).length
    ]);
    const discrepancies = data.session?.closed ? data.session.lines.filter(row => row.finding !== 'Подтверждено') : [];
    screen.innerHTML = '<h1>Отчёты</h1><div class="panel"><div class="heading"><h2>Сводка по состояниям</h2>' +
        '<button class="action" id="export">Скачать CSV</button></div>' +
        table(['Состояние', 'Количество'], summary.map(row => row.map(escape))) +
        '</div><div class="panel"><h2>Расхождения по инвентаризации</h2>' +
        (discrepancies.length ? table(['Инв. номер', 'Модель', 'Результат'],
            discrepancies.map(row => [row.id, row.name, row.finding].map(escape))) :
            '<p class="muted">' + (data.session?.closed ? 'Расхождений нет.' : 'Отчёт появится после закрытия инвентаризации.') + '</p>') + '</div>';
    select('#export').onclick = () => {
        const csv = 'Состояние;Количество\r\n' + summary.map(row => row.join(';')).join('\r\n');
        const url = URL.createObjectURL(new Blob(['\ufeff', csv], { type: 'text/csv;charset=utf-8' }));
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = 'сводка-по-технике.csv';
        anchor.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
}

function render(next) {
    view = next;
    notice();
    document.querySelectorAll('nav button').forEach(button => {
        const tab = ['create', 'card'].includes(view) ? 'registry' : view;
        button.setAttribute('aria-current', button.dataset.view === tab ? 'page' : 'false');
    });
    ({ registry, create, card, inventory, reports })[view]();
}

request('data').then(result => {
    data = result;
    document.querySelectorAll('nav button').forEach(button => {
        button.onclick = () => { if (!busy) render(button.dataset.view); };
    });
    render('registry');
}).catch(error => notice(error.message || 'Не удалось загрузить реестр.', 'error'));
