Рейтинговая работа. Обучение работе с Git.

## Проектирование системы учёта техники

[Проект информационной системы](docs/design/README.md) включает требования, архитектуру, модели, техническое задание, план испытаний и внедрения. В папке проекта доступны [схемы draw.io](docs/design/diagrams/inventory-system.drawio) и [скриншоты АРМ](docs/design/screenshots/).

## Запуск АРМ с учебными данными

Выполните из корня репозитория в PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r docs/requrements.md
$env:INVENTORY_DB = Join-Path $PWD 'database/demo.sqlite'
.\.venv\Scripts\python.exe -m flask --app src/main.py seed-workspace
.\.venv\Scripts\python.exe -m flask --app src/main.py run
```

Откройте [http://127.0.0.1:5000/workspace](http://127.0.0.1:5000/workspace). Команда `seed-workspace` заполняет пустую учебную базу один раз. Для повторного запуска достаточно задать `INVENTORY_DB` и запустить сервер. АРМ сохраняет карточки, историю операций и результаты инвентаризации в этой базе. Маршрут `/inventory` показывает тот же реестр через API первой работы.

Приложение использует Flask, HTML, JavaScript и SQLite. В проектной документации описаны планируемые разграничение прав и интеграция с корпоративным каталогом.
