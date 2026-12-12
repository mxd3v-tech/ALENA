<div align="center">

<img src="au_logo.png" alt="АЛЁНА" width="120">

# АЛЁНА

**А**втоматический **Л**овец **Ё**рничества, **Н**ебрежности и **А**утентичности

*Проверка студенческих отчётов: заимствования, дубли изображений и ГОСТ 7.32-2017 – за один проход*

[![Tests](https://github.com/mxd3v-tech/ALENA/actions/workflows/tests.yml/badge.svg)](https://github.com/mxd3v-tech/ALENA/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-опционально-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker Hub](https://img.shields.io/docker/image-size/mxd3v/alena/latest?logo=docker&logoColor=white&label=Docker%20Hub&color=2496ED)](https://hub.docker.com/r/mxd3v/alena)
[![License](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

**Русский** · [English](#english)

</div>

---

## Что это

Преподаватель загружает папку или ZIP с работами группы – АЛЁНА возвращает один
самодостаточный HTML-отчёт, в котором по каждому студенту видно: что списано,
какие картинки повторяются, какие пункты ГОСТ нарушены и какая оценка за
оформление получается.

Принимаются **PDF, DOCX, ODT и DOC**. Постоянная база отпечатков позволяет
сравнивать новую партию не только между собой, но и со всеми прошлыми сессиями –
работа, сданная в сентябре, будет узнана в декабре.

При запуске выберите режим. **Заимствования и ГОСТ** сравнивает текст и
изображения и проверяет оформление. **Только ГОСТ** выдаёт замечания по
выбранным критериям и оценку за оформление. Оба режима сохраняют отпечатки
работ для будущего поиска заимствований.

---

## Возможности

| | Проверка | Как устроено |
|---|---|---|
| 📝 | **Заимствование текста** | Шинглы из 5-грамм слов: доля текста меньшей работы, найденная в другой, – переписанная в отчёт методичка не тонет в скриншотах и самостоятельной части. Порог настраивается. Отчёт показывает максимальное сходство каждой работы и дословные общие фрагменты. Для набора до 32 работ включительно, считая подходящие работы из базы, он также выводит попарную матрицу |
| 🖼 | **Дублирование изображений** | Перцептуальный хеш pHash 12×12 (144 бита) в трёх масштабах кадрирования – обрезанный по краям скриншот всё равно опознаётся |
| 📐 | **ГОСТ 7.32-2017** | 22 критерия: 10 структурных и 12 по оформлению – от полей страницы до подписей рисунков |
| 🎓 | **Рекомендуемая оценка** | Веса критериев нормируются к 100; готовый отзыв студенту формулируется словами замечания, а не пунктами стандарта |
| 🗂 | **База отпечатков** | Отпечатки живут между проверками и изолированы по преподавателям |
| 👥 | **Учётные записи** | Роли, гранулярные права, журнал действий, политика паролей |
| 🔌 | **REST API** | `/api/v1` с доступом по ключу – для встраивания в LMS и свои сервисы |
| 📄 | **Экспорт** | Автономный HTML (открывается без сети) и PDF через WeasyPrint |

### Что именно ловит детектор изображений

Скриншоты интерфейсов (Zabbix, терминал, IDE) у разных студентов похожи
**по устройству**, а не потому, что их списали. Для таких изображений порог
строже, и пограничные пары помечаются как «похожий интерфейс, проверьте
вручную», а не как копия.

Если после нормализации осталось меньше 30 слов, оформление проверяют вручную.
Система пропускает текстовое сравнение и критерии ГОСТ, но сохраняет отпечаток
и в полном режиме сравнивает доступные изображения. Ошибки чтения PDF и сбои
конвертации видны в ведомости. Такие файлы не получают оценку, не учитываются
в среднем и не попадают в базу отпечатков.

---

## Как это работает

```text
   ZIP или папка: PDF, DOCX, ODT, DOC
                    |
                    v
LibreOffice: все форматы приводятся к PDF
                    |
                    v
Извлечение: текст, шрифты, поля, изображения
        |           |            |
        v           v            v
      ГОСТ        Текст     Изображения
   22 критерия  5-граммы       pHash
        |           |            |
        |           +-----+------+
        |                 |
        |  База отпечатков: читается перед
        |  сравнением, пополняется после
        |                 |
        +--------+--------+
                 |
                 v
    HTML-отчёт, при желании PDF
```

**Почему всё приводится к PDF.** Половина критериев ГОСТ измеряется на
свёрстанной странице: поля – по краям чернил букв, номер страницы – как
отдельная строка в поле, титульный лист опознаётся постранично. У DOCX страниц
нет, пока его не сверстают, поэтому разбор XML отвечал бы на другие вопросы и
давал бы другой вердикт для той же работы. Приведение к PDF – единственный
способ сдержать обещание «все форматы судятся одинаково».

**Своё не считается списанным.** Студенты из текущей партии исключаются из
исторического списка перед сравнением – иначе работа совпала бы со своим же
отпечатком с прошлой сессии.

---

## Быстрый старт

### Docker (рекомендуется)

```bash
cp .env.example .env
# отредактируйте .env: задайте AU_PASSWORD, POSTGRES_PASSWORD, соответствующий DATABASE_URL и SECRET_KEY
docker compose up --build
```

Откройте <http://localhost:5000> и войдите под учётной записью из `AU_USERNAME`
и `AU_PASSWORD`. Для новой установки задайте уникальный пароль минимум из 10 символов
с буквами и цифрами. При обновлении существующей базы используются сохранённые учётные записи.

Образ уже содержит LibreOffice, шрифты Microsoft и библиотеки WeasyPrint –
ничего доустанавливать не нужно. Собирать его самому не обязательно: сборки с
ветки `main` выкладываются на Docker Hub.

```bash
docker pull mxd3v/alena:latest
```

### Локально

```bash
pip install -r requirements.txt
read -rsp "AU_PASSWORD: " AU_PASSWORD && export AU_PASSWORD && echo
python app.py            # http://localhost:5000
python app.py 8080       # другой порт
```

Без `DATABASE_URL` приложение работает на JSON-хранилище в `memory/` –
PostgreSQL для запуска не обязателен.

### На сервере

```bash
gunicorn --workers=1 --threads=8 --timeout=300 -b 0.0.0.0:5000 app:app
```

> ⚠️ **`--workers=1` – требование, а не настройка производительности.**
> Частичные загрузки и состояние идущих проверок лежат в памяти процесса.
> Со вторым воркером куски одной партии попадают в разные процессы и загрузка
> обрывается сообщением «Загрузка не найдена». Параллелизм даёт `--threads`.
> За одним nginx задайте `AU_TRUSTED_PROXY_COUNT=1` и запретите клиентам прямой
> доступ к порту приложения; без прокси оставьте безопасное значение `0`.

---

## Настройка

Все параметры – переменные окружения; полный список с пояснениями лежит в
[`.env.example`](.env.example).

| Переменная | Назначение |
|---|---|
| `AU_USERNAME` · `AU_PASSWORD` · `AU_FIO` | Первый администратор. Используются только при пустом списке учётных записей |
| `SECRET_KEY` | Секрет сессий. **Обязателен в продакшене** – без него ключ генерируется при старте и каждый перезапуск разлогинивает всех |
| `AU_API_KEY` | Ключ для `/api/v1`, выдаётся первому администратору при развёртывании |
| `AU_HTTPS` | `1` за HTTPS: cookie сессии помечается `Secure` |
| `AU_TRUSTED_PROXY_COUNT` | Число доверенных reverse proxy для определения IP клиента (по умолчанию `0`) |
| `DATABASE_URL` | PostgreSQL. Пусто: JSON-хранилище в `memory/` |
| `AU_MAX_UPLOAD_MB` | Предел объёма загружаемой партии, МиБ (по умолчанию 5120). До 5000 документов на партию. Их суммарный размер с учётом распаковки всех ZIP ограничен удвоенным значением этого параметра |
| `AU_TMP_DIR` | Где разворачиваются загрузки. Проверьте, что это диск, а не tmpfs – иначе многогигабайтная партия пишется в RAM |
| `AU_SOFFICE` | Путь к LibreOffice, если он вне `PATH` |
| `PORT` | Порт веб-интерфейса (по умолчанию 5000) |

Настройки уровня приложения – порог сходства по умолчанию, набор критериев,
веса для оценки, шкала, срок хранения проверок, политика паролей и блокировки –
задаются в интерфейсе: **Администрирование**, раздел **Настройки**.

---

## Интерфейс

| Раздел | Что там |
|---|---|
| **Проверки** | Загруженные партии, прогресс, отчёты, остановка идущей проверки |
| **Новая проверка** | Выбор режима, загрузка папки или ZIP, критерии ГОСТ и их веса, порог для поиска заимствований |
| **Обзор** | Сводка: успеваемость, частые нарушения, динамика |
| **База отпечатков** | Что хранится, выгрузка таблицей или JSON-дампом, удаление записей |
| **Пользователи** | Учётные записи, права, выдача ключей API |
| **Журнал** | Кто что делал и когда |
| **Настройки** | Значения по умолчанию, пароли, состояние системы |
| **Миграция базы** | Перенос данных между JSON и PostgreSQL в обе стороны |

### Роли и права

По умолчанию преподаватель изолирован: свои проверки, своя база отпечатков,
заимствования ищутся только внутри неё. Ключи отпечатков включают владельца,
поэтому два преподавателя с однофамильцами-студентами не пересекаются.

Права выдаются **по учётной записи**, а не по роли:

| Право | Что разрешает |
|---|---|
| `run_checks` | Запускать новые проверки |
| `delete_own` | Удалять свои проверки |
| `delete_all` | Удалять данные всех преподавателей; действует только вместе с ролью `admin` |
| `manage_base` | Удалять записи из базы отпечатков |
| `see_all` | Видеть проверки других преподавателей |
| `use_api` | Пользоваться API по ключу |

Снятие `run_checks` останавливает новые проверки, но не прячет собственную
историю учётной записи. `see_all` даёт только чтение и никогда не расширяет
область удаления. Глобальная очистка вынесена в отдельное действие, требует
`delete_all` и подтверждения логином текущего администратора.
У учётных записей, созданных до появления `delete_all`, это право выключено:
администратор включает его явно в разделе **Пользователи**.

Удаление отдельной проверки сохраняет её отпечатки. Массовая очистка своих
данных по праву `delete_own` удаляет также собственные отпечатки. История,
HTML-файлы и выбранные для очистки отпечатки удаляются вместе. При сбое
хранилища изменения откатываются.

### Группы преподавателей

Кафедра ведёт один курс вдвоём, и работа, сданная одному преподавателю, для
второго невидима. Раздел **Группы преподавателей** (только у администратора,
`/admin/teams`) объединяет базы отпечатков нескольких учётных записей:
участники ищут заимствования по работам друг друга.

Объединяется **только база**. Проверки, отчёты и история остаются личными –
группа их не открывает. Чужой отпечаток участник видит в разделе «База», но
удалить не может: он нужен коллеге для его собственных проверок.

Преподаватель может состоять в нескольких группах – тогда его база это
объединение всех. Роспуск группы ничего не удаляет: отпечатки принадлежат
своим владельцам, и база просто снова становится личной.

При сравнении текста и изображений система пропускает пары работ одного
студента по ФИО и группе, в том числе при пересдаче другому преподавателю.
Архивная версия по-прежнему участвует в проверке работ остальных студентов партии.
Если имя не распознано (даже когда известна только группа), из сравнения
исключается лишь точное совпадение с прошлой версией по имени файла и SHA-256
нормализованного текста; для скана без текста используются точные pHash его
изображений. Остальные обезличенные работы продолжают сравниваться между собой.

---

## Критерии ГОСТ 7.32-2017

<details>
<summary><b>Структурные элементы (S1–S9, S5A)</b></summary>

| Код | Критерий |
|---|---|
| `S1` | Титульный лист |
| `S2` | Задание на практику или курсовую |
| `S3` | Реферат |
| `S4` | Содержание |
| `S5` | Введение и актуальность |
| `S5A` | Цель, задачи, ход работы |
| `S6` | Главы (нумерованные разделы) |
| `S7` | Подглавы (подразделы) |
| `S8` | Заключение |
| `S9` | Список использованных источников |

`S3` обязателен для отчёта о НИР и ВКР; для отчёта по практике и курсовой обычно
не требуется – снимите критерий, если он не нужен.

</details>

<details>
<summary><b>Оформление (F1–F12)</b></summary>

| Код | Критерий |
|---|---|
| `F1` | Нумерация страниц |
| `F2` | Шрифт Times New Roman |
| `F3` | Основной текст 14 пт |
| `F4` | Текст рисунков и таблиц не больше 14 пт |
| `F5` | Шрифт номеров страниц |
| `F6` | Подписи рисунков: «Рисунок 1 – Название» |
| `F7` | Ссылки на рисунки в тексте |
| `F8` | Подписи таблиц: «Таблица 1 – Название» |
| `F9` | Точки в конце заголовков |
| `F10` | Ссылки на источники `[N]` |
| `F11` | Поля страницы: 30 / 15 / 20 / 20 мм |
| `F12` | Прописные заголовки структурных элементов |

Титульный лист и лист задания освобождены от правил размера и полей, но не от
правила гарнитуры: на них текст обычно выровнен по центру, а вот шрифт должен
быть тем же. Если задание не уместилось на один лист, продолжение освобождено
вместе с ним: своего заголовка на нём нет, а свёрстано оно по той же рамке –
листы до первого структурного заголовка считаются титульным разделом.

</details>

Любой критерий можно отключить для конкретной проверки. Критерий с весом `0`
по-прежнему проверяется и попадает в отзыв – он просто не двигает оценку.

---

## API

REST-слой `/api/v1` возвращает JSON, включая ошибки. Полная спецификация –
[`API_REFERENCE.md`](API_REFERENCE.md).

```bash
# запустить проверку
curl -X POST http://localhost:5000/api/v1/jobs \
     -H "X-API-Key: $AU_API_KEY" \
     -F "files=@Иванов.pdf" -F "files=@Петров.docx" \
     -F "threshold=0.6" -F "gost=S1,S4,F2,F3,F11"

# следить за прогрессом
curl -H "X-API-Key: $AU_API_KEY" http://localhost:5000/api/v1/jobs/<job_id>

# забрать отчёт
curl -H "X-API-Key: $AU_API_KEY" http://localhost:5000/api/v1/jobs/<job_id>/export -o отчёт.pdf
```

| Метод | Путь | Действие |
|---|---|---|
| `GET` | `/health` | Проверка живости, без авторизации |
| `POST` | `/jobs` | Запустить проверку |
| `GET` | `/jobs` · `/jobs/<id>` | Список проверок · состояние одной |
| `POST` | `/jobs/<id>/cancel` | Остановить идущую проверку |
| `GET` | `/jobs/<id>/report` · `/export` | HTML-отчёт · PDF |
| `DELETE` | `/jobs/<id>` · `/jobs?scope=own\|all` | Удалить проверку · очистить свои или все данные |
| `GET` | `/memory` | Содержимое базы отпечатков |
| `DELETE` | `/memory/<key>` | Удалить запись из базы |

Для `DELETE /jobs` параметр `scope` обязателен. `scope=all` доступен только
администратору с `delete_all` и требует `confirm_login=<логин администратора>`.

Авторизация – заголовок `X-API-Key` либо сессия браузера (тогда изменяющие
вызовы дополнительно требуют `X-CSRF-Token`). Каждый вызов действует **от имени
учётной записи** и видит только её данные.

---

## Хранилище

Каждый модуль работает одинаково: **PostgreSQL**, если задан `DATABASE_URL`,
иначе **JSON-файлы** в `memory/`. Переключение – вопрос одной переменной, а
перенос данных в обе стороны делается через **Администрирование**, раздел
**Миграция базы**.

В JSON-режиме каждая проверка хранится в `memory/jobs/<id>.json`. Старый общий
`memory/jobs.json` переносится в этот формат автоматически при первом запуске.

Импортёр разбирает дамп собственным парсером и **никогда его не исполняет** –
«восстановить базу» не означает «выполнить произвольный SQL».
Режим **Полная замена** удаляет текущие данные, поэтому требует `delete_all`,
ввода логина администратора и отсутствия выполняющихся проверок.
Перед записью приложение проверяет полноту и структуру дампа. Реквизиты администратора,
выполняющего импорт, сохраняются.

При объединении одинаковые проверки и отпечатки пропускаются. Если номер проверки
или ключ отпечатка уже занят записью с другими данными, весь импорт отменяется.
При полной замене удаляются HTML-файлы исключённых и изменённых проверок.
Скопируйте нужные HTML-файлы из той же резервной копии в `reports/`. У новых
проверок сервер сверяет SHA-256 файла перед выдачей HTML и PDF.

JSON из раздела **База отчётов** загружается на той же странице. В новых файлах
`owner_ids` связывает логины с идентификаторами учётных записей. Если идентификатор
отсутствует или отличается, приложение попросит сверить владельцев. Убедитесь,
что по обе стороны переноса это одни и те же люди, и введите нужные логины
через запятую в поле **Подтверждение владельцев для JSON**. Подтверждение не
разрешает перезапись. Создайте нужные учётные записи до переноса, так как
отсутствующие логины резервируются за архивом.
Если используется обратный прокси, его лимит размера
запроса для страницы импорта должен вмещать файл дампа.

После установки этой версии пользователям понадобится один раз войти заново.
При самостоятельной смене пароля сохраняется вход только в текущем браузере.
Сброс администратором и блокировка отзывают все сессии учётной записи.
Восстановление SQL не возвращает старые сессии. Смена пароля не отзывает
ключи API. В хранилище и новых дампах сохраняются их хеши.
Логин удалённой учётной записи резервируется,
чтобы её история оставалась за прежним владельцем.

Каталоги `memory/`, `reports/` и файл `.env` – это состояние времени
выполнения, а не код; они исключены из репозитория.

---

## Требования

| | |
|---|---|
| **Python** | 3.11+ |
| **LibreOffice** | Для DOCX / ODT / DOC. Без него эти форматы отклоняются по файлу, PDF в той же партии проверяются как обычно |
| **Шрифты Microsoft** | **Обязательны рядом с LibreOffice.** Без них подставляется метрически совместимый Liberation Serif: вёрстка не съезжает, но в готовом PDF гарнитура называется уже им – и критерии `F2`/`F5` проваливала бы каждая работа в DOCX |
| **Pango / Cairo** | Для WeasyPrint. Без них приложение работает, а экспорт в PDF возвращает `501` |
| **PostgreSQL** | Опционально |

Всё перечисленное уже собрано в [`Dockerfile`](Dockerfile).

---

## Разработка

```bash
python -m unittest discover -s tests -t .              # весь набор
python -m unittest tests.test_gost -v                  # один файл
pip install -r requirements-dev.txt && ruff check .    # линтер
```

Тестам не нужны ни сеть, ни PostgreSQL, ни LibreOffice: хранилища подменяются
временным каталогом, PDF для разбора собирается на лету через PyMuPDF, а
работа для проверок ГОСТа задаётся словарём. Написаны они на стандартном
`unittest` – сверх `requirements.txt` не требуется ничего.

Критерии ГОСТа проверяются дифференциально: эталонная работа из
[`tests/fixtures.py`](tests/fixtures.py) проходит все 22 критерия, а каждый
тест портит в ней ровно одну вещь и требует падения именно того критерия,
который эту вещь стережёт. Такой тест переживает правку формулировок и порогов
внутри проверки.

GitHub Actions гоняет набор и линтер на каждый push и pull request
([`tests.yml`](.github/workflows/tests.yml)), а с ветки `main` собирает образ и
выкладывает его на Docker Hub ([`docker.yml`](.github/workflows/docker.yml)) –
после отдельного прогона тестов. Публикации нужны два секрета репозитория:
`DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN`. Набор правил линтера
([`ruff.toml`](ruff.toml)) намеренно узкий: он ищет ошибки, а не расхождения со
вкусами – в проекте свой сложившийся стиль.

### Версии и журнал изменений

При подготовке выпуска добавьте в начало [журнала](checker/changelog.json)
номер в формате `X.Y.Z` и список изменений для пользователей. Первую запись
используют интерфейс и новые отчёты. Создайте тег `vX.Y.Z` на этом коммите.
При отправке тега GitHub Actions проверяет версию, запускает тесты и публикует
GitHub Release с описанием из журнала. Тогда кнопка в разделе «Настройки → О
системе» увидит выпуск. При первом посещении после обновления пользователь
видит изменения в отдельном окне. Просмотр сохраняется в его учётной записи.
Журнал установленной версии доступен по ссылке в боковом меню даже без сети.

Комментарии в коде объясняют **почему**, а не что делает строка, и часто
называют ошибку, ради которой код написан. Новый критерий ГОСТ – это строка в
таблице `GOST_CHECKS`, функция `_check_*` в `check_gost()` и запись в
`FLAW_TEXT`; всё остальное выводится из таблицы. Он обязан пройти на эталонной
работе: если падает – либо критерий строже стандарта, либо эталон пора
дополнить. При добавлении сохраняемого поля его нужно провести по обоим
хранилищам – по колонкам PostgreSQL и по словарю JSON, – и по кортежам в
`checker/sqlmigrate.py`.

---

## Лицензия

[GNU AGPL-3.0](LICENSE) · `#au_team`

---
---

<div align="center">

<img src="au_logo.png" alt="ALENA" width="120">

# <a name="english"></a>АЛЁНА / ALENA

**А**втоматический **Л**овец **Ё**рничества, **Н**ебрежности и **А**утентичности

*The Russian acronym spells out the given name Alena. It carries over letter for
letter: **A**utomatic **L**ocator of **E**vasion, **N**egligence and
**A**uthenticity.*

*Student report checking: borrowing, duplicated images and GOST 7.32-2017 – in a single pass*

[Русский](#алёна) · **English**

</div>

> The interface, comments and all user-facing strings are in Russian – the tool
> is built for Russian-language academic reports and the GOST standard they are
> graded against. This section documents it for readers who do not read Russian.

---

## What it is

A teacher uploads a folder or ZIP of a group's work – ALENA returns one
self-contained HTML report showing, per student: what was copied, which images
repeat, which GOST clauses are violated, and what formatting grade follows.

**PDF, DOCX, ODT and DOC** are accepted. A persistent fingerprint base compares
each new batch not only against itself but against every earlier session – work
submitted in September is recognised in December.

Choose a mode for each batch. **Borrowing and GOST** compares text and images
and checks formatting. **GOST only** reports on the selected criteria and
recommends a formatting grade. Both modes save fingerprints for future
borrowing checks.

---

## Features

| | Check | How it works |
|---|---|---|
| 📝 | **Text borrowing** | 5-gram word shingles scored as the share of the smaller work found in the other – a manual pasted into a report is not diluted by screenshots and the student's own part. Configurable threshold. The report shows the highest similarity for each work and the verbatim shared passages. It also includes a pairwise matrix for up to 32 works including relevant archive entries |
| 🖼 | **Duplicated images** | 12×12 perceptual hash (144-bit) at three crop scales – a screenshot trimmed at the edges is still recognised |
| 📐 | **GOST 7.32-2017** | 22 criteria: 10 structural and 12 formatting – from page margins to figure captions |
| 🎓 | **Recommended grade** | Per-criterion weights normalised to 100; the student-facing feedback is phrased as a remark, not as a clause number |
| 🗂 | **Fingerprint base** | Fingerprints persist between checks and are isolated per teacher |
| 👥 | **Accounts** | Roles, granular permissions, audit log, password policy |
| 🔌 | **REST API** | `/api/v1` with key access – for embedding into an LMS or your own services |
| 📄 | **Export** | Standalone HTML (opens offline) and PDF via WeasyPrint |

### What the image detector actually catches

Interface screenshots (Zabbix, a terminal, an IDE) from different students look
alike **by design**, not because they were copied. Those get a stricter bar, and
borderline pairs are flagged as "similar interface, check manually" rather than
as a copy.

Reports with fewer than 30 words after normalization require manual grading.
They skip text comparison and GOST checks. Their fingerprints are stored and
full mode still compares any extracted images. Files that fail to open or
convert appear with an error in the roster. They receive no grade, contribute
to no average and add no fingerprints.

---

## How it works

```text
   ZIP or folder: PDF, DOCX, ODT, DOC
                    |
                    v
 LibreOffice: every format becomes a PDF
                    |
                    v
Extraction: text, fonts, margins, images
        |           |            |
        v           v            v
      GOST        Text        Images
   22 criteria   5-grams       pHash
        |           |            |
        |           +-----+------+
        |                 |
        | Fingerprint base: read before the
        | comparison, appended to after it
        |                 |
        +--------+--------+
                 |
                 v
    HTML report, PDF on request
```

**Why everything becomes a PDF.** Half the GOST criteria are measured on a
laid-out page: margins from the ink extents of glyphs, the page number as its own
line in the margin band, title sheets recognised page by page. A DOCX has no
pages at all until it is laid out, so parsing its XML would answer different
questions and return a different verdict on the same work. Converting to PDF is
the only way the promise "every format is judged the same" can hold.

**Your own work is not plagiarism.** Students present in the current batch are
excluded from the historical list before comparison – otherwise a student would
match their own stored fingerprint from last session.

---

## Quick start

### Docker (recommended)

```bash
cp .env.example .env
# edit .env: set AU_PASSWORD, POSTGRES_PASSWORD, the matching DATABASE_URL and SECRET_KEY
docker compose up --build
```

Open <http://localhost:5000> and sign in with `AU_USERNAME` / `AU_PASSWORD`.
A new installation requires a unique password of at least 10 characters with letters
and digits. Existing installations use the accounts already in storage.

The image already contains LibreOffice, the Microsoft fonts and the WeasyPrint
libraries – nothing else to install. Building it yourself is optional: every
build from `main` is published to Docker Hub.

```bash
docker pull mxd3v/alena:latest
```

### Local

```bash
pip install -r requirements.txt
read -rsp "AU_PASSWORD: " AU_PASSWORD && export AU_PASSWORD && echo
python app.py            # http://localhost:5000
python app.py 8080       # another port
```

Without `DATABASE_URL` the app runs on the JSON store in `memory/` – PostgreSQL
is not required to start.

### On a server

```bash
gunicorn --workers=1 --threads=8 --timeout=300 -b 0.0.0.0:5000 app:app
```

> ⚠️ **`--workers=1` is a requirement, not a performance setting.**
> In-flight chunked uploads and live job state live in process memory. With a
> second worker, chunks of one batch reach different processes and the upload
> fails with «Загрузка не найдена». Concurrency comes from `--threads`.
> Behind one nginx proxy, set `AU_TRUSTED_PROXY_COUNT=1` and prevent clients
> from reaching the application port directly; keep the safe default `0`
> without a proxy.

---

## Configuration

Everything is an environment variable; the full annotated list is in
[`.env.example`](.env.example).

| Variable | Purpose |
|---|---|
| `AU_USERNAME` · `AU_PASSWORD` · `AU_FIO` | First administrator. Used only while the account list is empty |
| `SECRET_KEY` | Session secret. **Required in production** – without it a key is generated at startup and every restart logs everyone out |
| `AU_API_KEY` | Key for `/api/v1`, assigned to the first administrator at bootstrap |
| `AU_HTTPS` | `1` behind HTTPS: the session cookie is marked `Secure` |
| `AU_TRUSTED_PROXY_COUNT` | Number of trusted reverse proxies used to resolve the client IP (default `0`) |
| `DATABASE_URL` | PostgreSQL. Empty: JSON store in `memory/` |
| `AU_MAX_UPLOAD_MB` | Upload limit per batch, MiB (default 5120). A batch may contain up to 5000 documents. Their combined size after unpacking all ZIPs is limited to twice this setting |
| `AU_TMP_DIR` | Where uploads are staged. Check it is on disk, not tmpfs – otherwise a multi-gigabyte batch is written straight into RAM |
| `AU_SOFFICE` | Path to LibreOffice if it is outside `PATH` |
| `PORT` | Web UI port (default 5000) |

Application-level settings – the default similarity threshold, the criteria set,
grade weights and scale, retention period, password and lockout policy – are set
in the UI under **Администрирование**, section **Настройки** (Administration,
Settings).

---

## The interface

| Section | Contents |
|---|---|
| **Проверки** (Checks) | Uploaded batches, progress, reports, stopping a running check |
| **Новая проверка** (New check) | Choose a mode, upload a folder or ZIP, pick GOST criteria and weights, and set the threshold for borrowing checks |
| **Обзор** (Overview) | Digest: performance, frequent violations, trends |
| **База отпечатков** (Fingerprint base) | What is stored, spreadsheet or JSON-dump export, record deletion |
| **Пользователи** (Users) | Accounts, permissions, API key issuance |
| **Журнал** (Log) | Who did what, and when |
| **Настройки** (Settings) | Defaults, passwords, system state |
| **Миграция базы** (Migration) | Move data between JSON and PostgreSQL, both ways |

### Roles and permissions

By default a teacher is isolated: own checks, own fingerprint base, borrowing
searched only inside that base. Fingerprint keys are owner-scoped, so two
teachers with namesake students never collide.

Permissions are read **per account**, not per role:

| Permission | Grants |
|---|---|
| `run_checks` | Start new checks |
| `delete_own` | Delete own checks |
| `delete_all` | Delete every teacher's data; effective only with the `admin` role |
| `manage_base` | Delete fingerprint-base records |
| `see_all` | See other teachers' checks |
| `use_api` | Use the API with a key |

Revoking `run_checks` stops new checks; it does not hide the account's own
history. `see_all` is read-only and never widens deletion scope. Global cleanup
is a separate action that requires `delete_all` and confirmation with the
current administrator's login.
Accounts created before `delete_all` was introduced do not receive it
implicitly; enable it explicitly under **Пользователи** (Users).

Deleting one check keeps its fingerprints. Clearing the caller's own data with
`delete_own` also deletes their fingerprints. History, HTML reports and the selected
fingerprints are removed together. A storage failure rolls back the operation.

### Teacher groups

Two teachers running one course cannot see each other's submissions: the
fingerprint base is per account. **Группы преподавателей** (admin only,
`/admin/teams`) merges the base across several accounts – members search
borrowing across each other's stored works.

Only the base is shared. Checks, reports and history stay personal. A member
sees a colleague's entry on the «База» page but cannot delete it – the colleague
needs it for their own checks.

A teacher may belong to several groups; the base is then the union of all of
them. Disbanding a group deletes nothing: fingerprints belong to their owners
and the base simply becomes personal again.

A student who resubmits to another teacher in the group is not accused of
plagiarism: the batch's own students are excluded from the historical list by
name and student group rather than by record owner.
When no student name is recognized (even if only the group is known), only the
exact previous version with the same filename and SHA-256 of normalized text is
skipped. A textless scan uses the exact pHashes of its images instead. Other
anonymous works are still compared with one another.

---

## GOST 7.32-2017 criteria

<details>
<summary><b>Structural elements (S1–S9, S5A)</b></summary>

| Code | Criterion |
|---|---|
| `S1` | Title page |
| `S2` | Internship / coursework assignment sheet |
| `S3` | Abstract (реферат) |
| `S4` | Table of contents |
| `S5` | Introduction and relevance |
| `S5A` | Aim, objectives, course of work |
| `S6` | Numbered chapters |
| `S7` | Subsections |
| `S8` | Conclusion |
| `S9` | List of references |

`S3` is mandatory for research reports and theses; internship reports and
coursework usually do not need it – deselect the criterion when it does not
apply.

</details>

<details>
<summary><b>Formatting (F1–F12)</b></summary>

| Code | Criterion |
|---|---|
| `F1` | Page numbering |
| `F2` | Times New Roman typeface |
| `F3` | Body text exactly 14 pt |
| `F4` | Figure and table text no larger than 14 pt |
| `F5` | Page-number typeface |
| `F6` | Figure captions: «Рисунок 1 – Название» |
| `F7` | In-text references to figures |
| `F8` | Table captions: «Таблица 1 – Название» |
| `F9` | No full stop at the end of headings |
| `F10` | Source references in brackets `[N]` |
| `F11` | Page margins: 30 / 15 / 20 / 20 mm |
| `F12` | Uppercase structural-element headings |

Title pages and assignment sheets are exempt from the size and margin rules but
not from the typeface rule: their text is usually centred, but the font must
still be right. An assignment sheet that spills onto a second page is exempt
along with it: the continuation carries no heading of its own but sits in the
same frame, so every page before the first structural heading counts as front
matter.

</details>

Any criterion can be switched off for a given check. A criterion weighted `0` is
still evaluated and still appears in the feedback – it simply does not move the
grade.

---

## API

The `/api/v1` REST layer returns JSON, errors included. Full specification in
[`API_REFERENCE.md`](API_REFERENCE.md).

```bash
# start a check
curl -X POST http://localhost:5000/api/v1/jobs \
     -H "X-API-Key: $AU_API_KEY" \
     -F "files=@Ivanov.pdf" -F "files=@Petrov.docx" \
     -F "threshold=0.6" -F "gost=S1,S4,F2,F3,F11"

# poll progress
curl -H "X-API-Key: $AU_API_KEY" http://localhost:5000/api/v1/jobs/<job_id>

# fetch the report
curl -H "X-API-Key: $AU_API_KEY" http://localhost:5000/api/v1/jobs/<job_id>/export -o report.pdf
```

| Method | Path | Action |
|---|---|---|
| `GET` | `/health` | Liveness check, no auth |
| `POST` | `/jobs` | Start a check |
| `GET` | `/jobs` · `/jobs/<id>` | List checks · one check's state |
| `POST` | `/jobs/<id>/cancel` | Stop a running check |
| `GET` | `/jobs/<id>/report` · `/export` | HTML report · PDF |
| `DELETE` | `/jobs/<id>` · `/jobs?scope=own\|all` | Delete a check · clear own or all data |
| `GET` | `/memory` | Fingerprint-base contents |
| `DELETE` | `/memory/<key>` | Delete a base record |

`DELETE /jobs` requires an explicit `scope`. `scope=all` is restricted to an
administrator with `delete_all` and also requires
`confirm_login=<administrator login>`.

Authorization is the `X-API-Key` header or a browser session (state-changing
calls then also need `X-CSRF-Token`). Every call acts **on behalf of an account**
and sees only its data.

---

## Storage

Every persistence module works the same way: **PostgreSQL** when `DATABASE_URL`
is set, otherwise **JSON files** in `memory/`. Switching is one variable, and
moving data either way is done in **Администрирование**, section **Миграция
базы** (Administration, Database migration).

In JSON mode each check is stored in `memory/jobs/<id>.json`. The legacy shared
`memory/jobs.json` is migrated to this layout automatically on first start.

The importer parses the dump with its own parser and **never executes it** –
"restore the base" is not "run arbitrary SQL".
**Полная замена** (full replacement) is destructive and therefore requires
`delete_all`, the administrator's typed login, and no processing checks.
The importer validates the backup before applying it and preserves the credentials
of the administrator performing the import.

Merge skips identical jobs and fingerprints. Different data under an existing job ID
or fingerprint key cancels the entire import. Full replacement removes the HTML
files of changed and removed jobs. Copy the corresponding files from the same
backup into `reports/`. For new jobs the server verifies the HTML file's SHA-256
before serving HTML or generating a PDF.

The same page imports fingerprint JSON from **База отчётов**. New exports include
`owner_ids` mapping logins to account IDs. When IDs are absent or differ, check
that these logins belong to the same people on both installations. Enter the
verified logins, separated by commas, under **Подтверждение владельцев для JSON**.
Confirmation cannot override a fingerprint conflict. Create accounts before
importing, as missing logins are reserved for archived records.
For a large backup, allow its request size on the import route at the reverse proxy.

Users sign in again once after upgrading to versioned sessions. A password change
keeps only the changing browser signed in. An administrator reset or account block
revokes all of the account's browser sessions. SQL restore cannot reactivate old
sessions. Password changes leave API keys in place.
Storage and new backups hold their hashes. Deleted logins stay reserved so their
history stays with the original owner.

`memory/`, `reports/` and `.env` are runtime state, not code, and are excluded
from the repository.

---

## Requirements

| | |
|---|---|
| **Python** | 3.11+ |
| **LibreOffice** | For DOCX / ODT / DOC. Without it those formats are refused per file, and PDFs in the same batch are still checked |
| **Microsoft fonts** | **Mandatory next to LibreOffice.** Without them the metric-compatible Liberation Serif is substituted: the layout holds, but the typeface in the produced PDF is renamed to it – and `F2`/`F5` would fail on every DOCX |
| **Pango / Cairo** | For WeasyPrint. Without them the app still runs and PDF export returns `501` |
| **PostgreSQL** | Optional |

All of it is already assembled in the [`Dockerfile`](Dockerfile).

---

## Development

```bash
python -m unittest discover -s tests -t .              # the whole suite
python -m unittest tests.test_gost -v                  # a single file
pip install -r requirements-dev.txt && ruff check .    # linter
```

The tests need no network, no PostgreSQL and no LibreOffice: the stores are
redirected to a temporary directory, the PDF under test is built on the fly with
PyMuPDF, and the report the GOST checks read is a plain dict. They are written
against the standard-library `unittest` and need nothing beyond
`requirements.txt`.

The GOST criteria are tested differentially: the reference report in
[`tests/fixtures.py`](tests/fixtures.py) passes all 22 criteria, and each test
breaks exactly one thing in it and demands that precisely the criterion guarding
that thing fails. Such a test survives rewording and re-tuning inside the check.

GitHub Actions runs the suite and the linter on every push and pull request
([`tests.yml`](.github/workflows/tests.yml)); from `main` it builds the image and
publishes it to Docker Hub ([`docker.yml`](.github/workflows/docker.yml)) after a
separate test run. Publishing needs two repository secrets,
`DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`. The linter rule set
([`ruff.toml`](ruff.toml)) is deliberately narrow: it looks for bugs, not for
disagreements about taste – the project has a settled style of its own.

Comments explain **why**, not what the line does, and often name the bug the code
exists to prevent. A new GOST criterion is one row in the `GOST_CHECKS` table, a
`_check_*` function wired into `check_gost()`, and a `FLAW_TEXT` entry –
everything else is derived from the table. It must pass on the reference report:
if it fails there, either the criterion is stricter than the standard or the
reference is due an update. A newly persisted field must be carried through both
backends – the PostgreSQL column list and the JSON dict – and through the column
tuples in `checker/sqlmigrate.py`.

---

## License

[GNU AGPL-3.0](LICENSE) · `#au_team`
