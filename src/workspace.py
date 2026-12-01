from contextlib import closing
from datetime import date
import os
import sqlite3

from click import ClickException
from flask import jsonify, render_template, request

from inventory import get_db


TRANSITIONS = {
    'На складе': {'Выдача': 'В эксплуатации', 'Списание': 'Списано'},
    'В эксплуатации': {'Перемещение': 'В эксплуатации', 'Возврат на склад': 'На складе',
                         'Передача в ремонт': 'В ремонте', 'Списание': 'Списано'},
    'В ремонте': {'Возврат из ремонта': 'На складе', 'Списание': 'Списано'},
    'Списано': {},
}
DESTINATIONS = {'ИТ-отдел': ['Сотр. 014', 'Сотр. 018'], 'Отдел закупок': ['Сотр. 028', 'Сотр. 031']}
FIXED_LOCATIONS = {'На складе': 'Склад ИТ', 'В ремонте': 'Сервисная зона', 'Списано': 'Архив'}
LEGACY_STATUS = {'В эксплуатации': 'В работе', 'В ремонте': 'На ремонте'}
WORKSPACE_STATUS = {value: key for key, value in LEGACY_STATUS.items()}
FINDINGS = ('Подтверждено', 'Не найдено', 'Другое место')


def devices(conn):
    history = {}
    for row in conn.execute('SELECT * FROM workspace_event ORDER BY id'):
        history.setdefault(row['equipment_id'], []).append(
            [row['event_date'], row['kind'], row['destination'], row['basis']]
        )
    result = []
    for row in conn.execute('''
        SELECT inventory.*, workspace_details.inventory_no, workspace_details.person
        FROM inventory LEFT JOIN workspace_details ON inventory.id = workspace_details.equipment_id
        ORDER BY inventory.id
    '''):
        state = WORKSPACE_STATUS.get(row['status'], row['status'])
        if state not in TRANSITIONS:
            state = 'На складе'
        result.append(dict(
            key=row['id'], id=row['inventory_no'] or f"LEG-{row['id']:05}", name=row['name'],
            type=row['type'] or 'Другое', serial=row['serial'] or '', state=state,
            location=row['department'] or FIXED_LOCATIONS.get(state, '—'),
            person=row['person'] or '', events=history.get(row['id'], []),
        ))
    return result


def current_session(conn):
    session = conn.execute('SELECT id, closed FROM workspace_count ORDER BY id DESC LIMIT 1').fetchone()
    if session is None:
        return None
    lines = conn.execute('''
        SELECT inventory_no AS id, model AS name, location, finding
        FROM workspace_count_line WHERE session_id = ? ORDER BY inventory_no
    ''', (session['id'],)).fetchall()
    return dict(id=session['id'], closed=bool(session['closed']), lines=[dict(line) for line in lines])


def open_count(conn, equipment):
    session_id = conn.execute('INSERT INTO workspace_count DEFAULT VALUES').lastrowid
    conn.executemany('''
        INSERT INTO workspace_count_line (session_id, inventory_no, model, location)
        VALUES (?, ?, ?, ?)
    ''', [(session_id, d['id'], d['name'], d['location']) for d in equipment if d['state'] != 'Списано'])


def save_event(conn, equipment_id, kind, place, person, basis, event_date=None):
    conn.execute('''
        INSERT INTO workspace_event (equipment_id, event_date, kind, destination, basis)
        VALUES (?, ?, ?, ?, ?)
    ''', (equipment_id, event_date or date.today().strftime('%d.%m.%Y'), kind,
          ' · '.join(filter(None, (place, person))), basis))


def add_equipment(conn, inventory_no, kind, model, serial, state='На складе', place='Склад ИТ', person=''):
    key = conn.execute('''
        INSERT INTO inventory (name, type, serial, status, department) VALUES (?, ?, ?, ?, ?)
    ''', (model, kind, serial or None, LEGACY_STATUS.get(state, state), place)).lastrowid
    conn.execute('INSERT INTO workspace_details VALUES (?, ?, ?)', (key, inventory_no, person))
    return key


def text_field(data, key):
    value = data.get(key)
    return value.strip() if isinstance(value, str) else ''


def reject(message, status=400):
    return jsonify(error=message), status


def register_workspace(app):
    with closing(get_db()) as conn, conn:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS workspace_details (
                equipment_id INTEGER PRIMARY KEY REFERENCES inventory(id) ON DELETE CASCADE,
                inventory_no TEXT NOT NULL UNIQUE COLLATE NOCASE,
                person TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS workspace_event (
                id INTEGER PRIMARY KEY,
                equipment_id INTEGER NOT NULL REFERENCES inventory(id) ON DELETE CASCADE,
                event_date TEXT NOT NULL,
                kind TEXT NOT NULL,
                destination TEXT NOT NULL,
                basis TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspace_count (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                closed INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS workspace_count_line (
                session_id INTEGER NOT NULL REFERENCES workspace_count(id),
                inventory_no TEXT NOT NULL,
                model TEXT NOT NULL,
                location TEXT NOT NULL,
                finding TEXT,
                PRIMARY KEY (session_id, inventory_no)
            );
        ''')

    @app.get('/workspace')
    def workspace():
        return render_template('workspace.html')

    @app.get('/workspace/data')
    def workspace_data():
        with closing(get_db()) as conn:
            conn.execute('BEGIN')
            return jsonify(devices=devices(conn), session=current_session(conn),
                           destinations=DESTINATIONS, transitions=TRANSITIONS)

    @app.post('/workspace/equipment')
    def workspace_create():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return reject('Требуются данные карточки.')
        number = text_field(data, 'id').upper()
        model = text_field(data, 'name')
        kind = text_field(data, 'type')
        serial = text_field(data, 'serial')
        if not number or number.startswith('LEG-') or len(number) > 24 or not model or len(model) > 80:
            return reject('Укажите модель и инвентарный номер до 24 символов без префикса LEG-.')
        if not kind or len(kind) > 80 or len(serial) > 80:
            return reject('Проверьте тип техники и серийный номер.')
        try:
            with closing(get_db()) as conn, conn:
                key = add_equipment(conn, number, kind, model, serial)
                save_event(conn, key, 'Постановка на учёт', 'Склад ИТ', '', '—')
        except sqlite3.IntegrityError:
            return reject('Инвентарный или серийный номер уже используется.', 409)
        return jsonify(id=number), 201

    @app.post('/workspace/equipment/<int:key>/operations')
    def workspace_operation(key):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return reject('Требуются данные операции.')
        operation, basis = text_field(data, 'operation'), text_field(data, 'basis')
        if not basis or len(basis) > 80:
            return reject('Укажите основание операции длиной до 80 символов.')
        with closing(get_db()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            d = next((d for d in devices(conn) if d['key'] == key), None)
            if d is None:
                return reject('Карточка не найдена.', 404)
            state = TRANSITIONS[d['state']].get(operation)
            if state is None:
                return reject('Операция недоступна для текущего состояния.', 409)
            if state == 'В эксплуатации':
                place, person = text_field(data, 'place'), text_field(data, 'person')
                if person not in DESTINATIONS.get(place, ()):
                    return reject('Выберите рабочее место и ответственного.')
            else:
                place, person = FIXED_LOCATIONS[state], ''
            if (state, place, person) == (d['state'], d['location'], d['person']):
                return reject('Выберите другое место или другого ответственного.')
            conn.execute('UPDATE inventory SET status = ?, department = ? WHERE id = ?',
                         (LEGACY_STATUS.get(state, state), place, key))
            conn.execute('''
                INSERT INTO workspace_details VALUES (?, ?, ?)
                ON CONFLICT(equipment_id) DO UPDATE SET person = excluded.person
            ''', (key, d['id'], person))
            save_event(conn, key, operation, place, person, basis)
        return jsonify(id=d['id']), 201

    @app.post('/workspace/count')
    def workspace_count_open():
        with closing(get_db()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            session = current_session(conn)
            if session and not session['closed']:
                return reject('Уже есть открытая инвентаризация.', 409)
            equipment = devices(conn)
            if not any(d['state'] != 'Списано' for d in equipment):
                return reject('В реестре нет техники для проверки.')
            open_count(conn, equipment)
        return jsonify(ok=True), 201

    @app.post('/workspace/count/<int:session_id>')
    def workspace_count_update(session_id):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return reject('Требуются данные инвентаризации.')
        with closing(get_db()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            session = current_session(conn)
            if not session or session['id'] != session_id or session['closed']:
                return reject('Инвентаризация уже закрыта или недоступна.', 409)
            if data.get('close') is True:
                if any(line['finding'] is None for line in session['lines']):
                    return reject('Укажите результат проверки для всех позиций.', 409)
                conn.execute('UPDATE workspace_count SET closed = 1 WHERE id = ?', (session_id,))
            else:
                number = text_field(data, 'id')
                finding = data.get('finding')
                if finding is not None and finding not in FINDINGS:
                    return reject('Укажите допустимый результат.')
                updated = conn.execute('''
                    UPDATE workspace_count_line SET finding = ?
                    WHERE session_id = ? AND inventory_no = ?
                ''', (finding, session_id, number))
                if updated.rowcount != 1:
                    return reject('Позиция не найдена.', 404)
        return jsonify(ok=True)

    @app.cli.command('seed-workspace')
    def seed_workspace():
        if not os.environ.get('INVENTORY_DB'):
            raise ClickException('Укажите отдельную учебную базу через INVENTORY_DB.')
        with closing(get_db()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if conn.execute('SELECT 1 FROM inventory LIMIT 1').fetchone() or current_session(conn):
                raise ClickException('Учебное наполнение требует пустой базы.')
            fixtures = [
                ('ИТ-00017', 'Ноутбук', 'Lenovo ThinkPad E14', 'DEMO-E14-017', 'В эксплуатации', 'ИТ-отдел', 'Сотр. 014'),
                ('ИТ-00018', 'Системный блок', 'Dell OptiPlex 7010', 'DEMO-DL-018', 'На складе', 'Склад ИТ', ''),
                ('ИТ-00019', 'Монитор', 'AOC 24B2XH', 'DEMO-AOC-019', 'В эксплуатации', 'Отдел закупок', 'Сотр. 028'),
                ('ИТ-00020', 'Принтер', 'HP LaserJet Pro 400', 'DEMO-HP-020', 'В ремонте', 'Сервисная зона', ''),
            ]
            for entry in fixtures:
                key = add_equipment(conn, *entry)
                save_event(conn, key, 'Постановка на учёт', 'Склад ИТ', '', 'Накладная ДЕМО-01', '01.10.2026')
                if entry[4] != 'На складе':
                    save_event(conn, key, 'Выдача', entry[5] if entry[6] else 'ИТ-отдел',
                               entry[6] or 'Сотр. 018', 'Акт ДЕМО-02', '03.10.2026')
                if entry[4] == 'В ремонте':
                    save_event(conn, key, 'Передача в ремонт', entry[5], '', 'Акт ДЕМО-03', '09.10.2026')
            open_count(conn, devices(conn))
