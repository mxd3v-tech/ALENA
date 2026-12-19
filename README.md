<div align="center">

<img src="au_logo.png" alt="АЛЁНА" width="120">

# АЛЁНА

**А**втоматический **Л**овец **Ё**рничества, **Н**ебрежности и **А**утентичности

*Проверка отчётов и деловых документов по ГОСТ 7.32-2017 и ГОСТ Р 7.0.97-2025 (beta), поиск заимствований и дублей изображений*

[![Tests](https://github.com/mxd3v-tech/ALENA/actions/workflows/tests.yml/badge.svg)](https://github.com/mxd3v-tech/ALENA/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-опционально-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker Hub](https://img.shields.io/docker/image-size/mxd3v/alena/latest?logo=docker&logoColor=white&label=Docker%20Hub&color=2496ED)](https://hub.docker.com/r/mxd3v/alena)
[![License](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

**Русский** · [English](#english) · [GitHub Wiki](https://github.com/mxd3v-tech/ALENA/wiki) · [REST API](API_REFERENCE.md)

</div>

---

## Что это

Преподаватель загружает отдельные работы, папку или ZIP с файлами **PDF, DOCX,
ODT и DOC**. АЛЁНА собирает один автономный HTML-отчёт по партии. В нём можно
проверить совпадения текста и изображений, разобрать замечания по оформлению
и скопировать отзыв для каждого студента. Причину совпадений оценивает преподаватель.

При запуске выберите режим. **Заимствования и ГОСТ** сравнивает текст и
изображения и проверяет оформление. **Только ГОСТ** выдаёт замечания по
выбранным критериям и оценку за оформление.

В **Новой проверке** выберите стандарт для всей партии. По умолчанию действует
**ГОСТ 7.32-2017** для отчётов. Для писем и приказов выберите
**ГОСТ Р 7.0.97-2025 (beta)** и укажите вид документа. В обоих режимах отпечатки
студенческих отчётов сохраняются в базе заимствований, а для деловых документов
сохранение нужно включить отдельно. История проверки и HTML-отчёт остаются
доступны в обоих случаях.

Руководство описывает ветку `main`. Режим **Только ГОСТ** и номера новых
проверок из пяти символов появились в [v1.0.1](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.0.1).
Проверка деловых документов по ГОСТ Р 7.0.97-2025 (beta) доступна с
[v1.1.0](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.0).
Проверка расположения реквизитов бланка (`D13`) появилась в
[v1.1.1](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.1).
Личные разделы для проверок по дисциплинам и заданиям доступны с
[v1.1.2](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.2).
Групповые разделы и отдельный выбор области поиска совпадений появились в
[v1.1.3](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.3).

---

## Возможности

| | Проверка | Как устроено |
|---|---|---|
| 📝 | **Сходство текста** | Сравнение последовательностей из пяти слов с поправкой для коротких текстов. В отчёте видны максимальное сходство каждой работы и общие фрагменты для пар, достигших порога. Матрица вмещает от 2 до 32 работ, включая отобранные архивные |
| 🖼 | **Дублирование изображений** | pHash 12×12 (144 бита) для целого изображения и двух центральных фрагментов. Для скриншотов интерфейсов сравниваются только целые изображения |
| 📐 | **ГОСТ 7.32-2017** | 22 критерия: 10 структурных и 12 по оформлению – от полей страницы до подписей рисунков |
| 📄 | **ГОСТ Р 7.0.97-2025 (beta)** | До 13 критериев для деловых документов. Оценка и рекомендации для ручной проверки выводятся отдельно |
| 🎓 | **Рекомендуемая оценка** | Взвешенная доля пройденных критериев оформления и готовый отзыв студенту |
| 🗂 | **База отпечатков** | Собственный архив преподавателя и работы коллег из общих групп |
| 👥 | **Учётные записи** | Роли, индивидуальные права, журнал входов, политика паролей |
| 🔌 | **REST API** | `/api/v1` с доступом по ключу – для встраивания в LMS и свои сервисы |
| 📄 | **Экспорт** | Автономный HTML (открывается без сети) и PDF через WeasyPrint |

### Когда нужна ручная проверка

Скриншоты одного интерфейса могут совпадать у разных студентов. Пограничные
пары получают пометку «похожий интерфейс – проверьте вручную». В число
дублей они не входят.

Если после нормализации осталось меньше 30 слов, приложение пропускает
текстовое сравнение и проверку по ГОСТ 7.32-2017. По ГОСТ Р 7.0.97-2025
проверяются и короткие документы с извлекаемым текстом. Сканы без текста
требуют ручной проверки. В полном режиме сравниваются и изображения.
Ошибки чтения PDF и сбои
конвертации видны в ведомости. Такие файлы не получают оценку, не учитываются
в среднем и не попадают в базу отпечатков.

---

## Как это работает

```mermaid
flowchart TD
    accTitle: Как АЛЁНА проверяет документы
    accDescr: АЛЁНА проверяет оформление по ГОСТ. В полном режиме она также сравнивает текст и изображения. На всю партию создаётся один HTML-отчёт.

    batch(["Файлы, папка или ZIP"])
    batch --> pdf("PDF<br/>Без конвертации")
    batch --> office("DOCX · ODT · DOC<br/>LibreOffice → PDF")
    pdf & office --> pages("Разбор страниц PDF")

    pages --> gost("Проверка по ГОСТ<br/>Структура и вёрстка")
    pages -.-> match("Поиск совпадений<br/>Текст и изображения")
    gost --> report(["HTML-отчёт по партии<br/>PDF по запросу"])
    match -.-> report

    classDef default fill:#f6f8fa,stroke:#8c979e,color:#1a1f1b
    classDef check fill:#e8f1ea,stroke:#578568,color:#174124
    classDef result fill:#015d1e,stroke:#35794a,color:#fff,font-weight:bold
    class gost,match check
    class report result
```

Пунктиром показан поиск совпадений. В режиме **Только ГОСТ** АЛЁНА пропускает
этот этап. В режиме **Заимствования и ГОСТ** она сравнивает работы внутри
партии и, по выбору, с архивом. Для текста используются последовательности
из пяти слов, для изображений — pHash. Отпечатки для будущих проверок можно
сохранять в обоих режимах.

Для проверки полей, шрифтов и нумерации нужны свёрстанные страницы.
Если важна исходная вёрстка, загрузите PDF из редактора автора.
LibreOffice может иначе разбить документ на страницы.

**Пересдачи.** Если распознанные ФИО и группа совпадают, АЛЁНА пропускает
эту пару. Архивная версия остаётся доступной для сравнения с работами других
студентов. [Как интерпретировать совпадения](https://github.com/mxd3v-tech/ALENA/wiki/Результаты).

---

## Быстрый старт

### Docker (рекомендуется)

`docker compose` читает `.env` из каталога проекта. На новой установке
создайте его по образцу и замените демонстрационные значения до запуска.

```bash
cp .env.example .env
# Задайте AU_PASSWORD, SECRET_KEY, POSTGRES_PASSWORD и соответствующий DATABASE_URL
docker compose up -d --build
docker compose ps
```

Откройте <http://localhost:5000> и войдите под учётной записью из `AU_USERNAME`
и `AU_PASSWORD`. Для новой установки задайте уникальный пароль минимум из 10 символов
с буквами и цифрами. При первом входе система по умолчанию попросит сменить
пароль. При обновлении используются сохранённые учётные записи.

Образ содержит LibreOffice, шрифты Microsoft и библиотеки WeasyPrint.
Для запуска готового образа с Docker Hub вместо локальной сборки выполните
после настройки `.env` следующие команды.

```bash
docker compose pull web
docker compose up -d --no-build
```

### Локально

Пример для Bash и Python 3.11+. Передайте настройки в окружении процесса.
При запуске `python app.py` приложение само не читает `.env`.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
read -rsp "AU_PASSWORD: " AU_PASSWORD && export AU_PASSWORD && echo
python app.py            # http://localhost:5000
# python app.py 8080     # другой порт
```

Без `DATABASE_URL` приложение работает на JSON-хранилище в `memory/` –
PostgreSQL для запуска не обязателен. Логин по умолчанию — `admin`.
Встроенный сервер слушает все сетевые интерфейсы.

### На сервере

```bash
gunicorn --workers=1 --threads=8 --timeout=300 -b 0.0.0.0:5000 app:app
```

> ⚠️ **Используйте один рабочий процесс Gunicorn (`--workers=1`).**
> Частичные загрузки и состояние идущих проверок лежат в памяти процесса.
> Со вторым воркером куски одной партии попадают в разные процессы и загрузка
> обрывается сообщением «Загрузка не найдена». Параллелизм даёт `--threads`.
> За одним nginx задайте `AU_TRUSTED_PROXY_COUNT=1` и запретите клиентам прямой
> доступ к порту приложения. Без прокси оставьте значение `0`.

---

## Настройка

Параметры запуска приведены в [`.env.example`](.env.example).

| Переменная | Назначение |
|---|---|
| `AU_USERNAME` · `AU_PASSWORD` · `AU_FIO` | Первый администратор. Используются только при пустом списке учётных записей |
| `SECRET_KEY` | Постоянный секрет сессий для рабочего сервера. При пустом значении или шаблоне из примера ключ генерируется при запуске и после перезапуска нужно войти заново |
| `AU_API_KEY` | Ключ для `/api/v1`, выдаётся первому администратору при развёртывании |
| `AU_HTTPS` | `1` за HTTPS: cookie сессии помечается `Secure` |
| `AU_TRUSTED_PROXY_COUNT` | Число доверенных reverse proxy для определения IP клиента (по умолчанию `0`) |
| `DATABASE_URL` | PostgreSQL. Пусто: JSON-хранилище в `memory/` |
| `AU_MAX_UPLOAD_MB` | Размер партии в МиБ (по умолчанию 5120). Максимум 5000 документов, а после распаковки всех ZIP суммарный размер документов ограничен удвоенным значением параметра. Запрос API целиком ограничен 600 МиБ. Браузер загружает файлы частями |
| `AU_TMP_DIR` | Где разворачиваются загрузки. Проверьте, что это диск, а не tmpfs – иначе многогигабайтная партия пишется в RAM |
| `AU_SOFFICE` | Путь к LibreOffice, если он вне `PATH` |
| `PORT` | Внешний порт Compose (по умолчанию 5000). В контейнере Gunicorn слушает порт 5000. Для `app.py` порт задаётся аргументом |
| `POSTGRES_USER` · `POSTGRES_PASSWORD` · `POSTGRES_DB` | Параметры сервиса `db` в Compose. Даже при пустом `DATABASE_URL` сервис запускается и требует непустой пароль |

В разделе **Администрирование → Настройки** задаются порог и набор критериев
для веб-формы, веса, шкала, срок хранения проверок и политика паролей.
Критерии и веса настраиваются отдельно для каждого стандарта. В API без
`threshold` и `gost` используются порог 60% и все применимые критерии
выбранного стандарта. Веса и шкала по умолчанию берутся из настроек.

---

## Интерфейс

| Раздел | Что там |
|---|---|
| **Проверки** | Загруженные партии, прогресс, отчёты, остановка идущей проверки |
| **Разделы** | Личные и групповые дисциплины и задания, переход к истории и запуск проверки |
| **Новая проверка** | Выбор стандарта и режима, загрузка папки или ZIP, критерии ГОСТ и их веса, порог для поиска заимствований |
| **Обзор** | Сводка: успеваемость, частые нарушения, динамика |
| **База отчётов** | Отпечатки работ, выгрузка списка в CSV или данных в JSON, удаление записей |
| **Пользователи** | Учётные записи, права, выдача ключей API |
| **Группы преподавателей** | Участники, ответственные за разделы, правила обмена отпечатками |
| **Журнал входов** | Попытки входа, экспорт SQL и импорт базы |
| **Настройки** | Значения по умолчанию, пароли, состояние системы |
| **Миграция базы** | Перенос данных между JSON и PostgreSQL в обе стороны |

### Проверки по дисциплинам и заданиям

1. Откройте **Разделы** в левом меню. На вкладке **Личные** доступны ваши разделы. На вкладке **Групповые** выберите группу преподавателей.
2. Нажмите **Создать раздел** и введите название дисциплины, например «Базы данных». Раскройте её и нажмите **Добавить задание** для создания «ЛР 1». Отдельное задание можно оставить на верхнем уровне.
3. Нажмите название для просмотра истории или **Проверить** для запуска в выбранном разделе. В **Новой проверке** раздел можно выбрать или создать и после добавления файлов.

В каталоге число ваших проверок показано отдельно от числа работ в базе для сравнения.
Отпечатки могут сохраняться после удаления проверки. Счётчики дисциплины и фильтр
истории по ней включают вложенные задания.

В полном режиме выберите **Куда сохранить проверку** и **Где искать совпадения**.
По умолчанию поиск ограничен выбранным разделом или заданием. Без раздела
используется вся доступная база. Изменение области поиска не меняет место сохранения.

| Область поиска | С какими работами сравниваются текст и изображения |
|---|---|
| Только в этом задании | С работами этого задания у вас или у всех участников выбранной группы |
| Весь раздел | С работами дисциплины и всех её заданий у вас или у группы |
| Вся доступная база | Со своим архивом и отпечатками, доступными по правилам общих групп |
| Только внутри партии | Между загруженными файлами, без обращения к архиву |

В полном режиме файлы одной партии всегда сравниваются между собой.
В режиме **Только ГОСТ** поиск совпадений отключён.

В **Проверках** доступны общая история и фильтр **Без раздела**. **Переместить**
переносит свою проверку вместе с отпечатками. При переносе в групповой раздел
участники получают доступ к этим отпечаткам. Переименование и перенос сохраняют
готовый отчёт и название при запуске. При удалении раздела проверки и отпечатки
всех его участников переходят в **Без раздела** у своих владельцев. Сначала
удалите вложенные задания и дождитесь завершения затронутых проверок.

### Роли и права

По умолчанию преподаватель видит свои проверки и собственный архив.
Ключи отпечатков включают владельца, поэтому записи разных преподавателей
хранятся отдельно даже для одного и того же студента.

Роль `admin` открывает разделы администрирования. Остальные действия зависят
от прав учётной записи.

| Право | Что разрешает |
|---|---|
| `run_checks` | Запускать проверки, управлять своими разделами и перемещать свои проверки |
| `delete_own` | Удалять свои проверки |
| `delete_all` | С ролью `admin` удалять чужие проверки, очищать данные всех преподавателей и выполнять полную замену базы |
| `manage_base` | Удалять отдельные отпечатки. Для чужого отпечатка нужны также `admin` и `delete_all` |
| `see_all` | Видеть все проверки и отчёты, просматривать и выгружать отпечатки всех преподавателей |
| `use_api` | Пользоваться API по ключу |

Снятие `run_checks` останавливает новые проверки, но не прячет собственную
историю учётной записи. Остановить проверку может только её владелец.
`see_all` не расширяет поиск заимствований и не даёт прав на удаление.
Глобальная очистка вынесена в отдельное действие, требует
`delete_all` и подтверждения логином текущего администратора.
У учётных записей, созданных до появления `delete_all`, это право выключено:
администратор включает его явно в разделе **Пользователи**.

Удаление отдельной проверки сохраняет её отпечатки. Массовая очистка своих
данных по праву `delete_own` удаляет также собственные отпечатки. История,
HTML-файлы и выбранные для очистки отпечатки удаляются вместе. При сбое
хранилища изменения откатываются.

### Группы преподавателей

В **Администрирование → Группы преподавателей** (`/admin/teams`) администратор
назначает ответственных и задаёт режим обмена. При создании и редактировании
группы введите часть ФИО или логина в поле **Добавить участника**, выберите
человека из результатов и сохраните группу. Пустое поле не показывает список пользователей.

- **Только групповые разделы** — по умолчанию у новых групп. Участники могут искать, просматривать и выгружать отпечатки из разделов этой группы.
- **Весь архив участников** — сохраняется у ранее созданных групп до изменения настройки. Включает работы без раздела, из личных разделов и других групп. Названия личных и недоступных групповых разделов скрыты.

Права от разных групп складываются. Назначенный ответственный с `run_checks`
и администратор управляют общей структурой. Для запуска проверки или переноса
в групповой раздел нужны членство и `run_checks`. Участие в группе само по себе
не открывает чужие проверки, HTML-отчёты и удаление чужих записей.

При исключении участника его проверки и отпечатки из этой группы переходят в
**Без раздела**. Роспуск удаляет структуру группы и снимает привязку у всех
участников. Готовые отчёты и доступ через другие группы сохраняются.

При сравнении текста и изображений система пропускает пары работ одного
студента по ФИО и группе, в том числе при пересдаче другому преподавателю.
Архивная версия по-прежнему участвует в проверке работ остальных студентов партии.
Если имя не распознано (даже когда известна только группа), из сравнения
исключается лишь точное совпадение с прошлой версией по имени файла и SHA-256
нормализованного текста. Для скана без текста используются имя файла, номера
страниц и точные pHash изображений. Остальные обезличенные работы сравниваются между собой.

---

## Критерии ГОСТ Р 7.0.97-2025 (beta)

Пометка **beta** относится к модулю АЛЁНЫ. Он проверяет часть требований
[стандарта для организационно-распорядительных документов](https://protect.gost.ru/gost/details/360994e3-9a70-47b9-ab3a-cf21809e26ed).

1. Откройте **Новая проверка → Стандарт оформления** и выберите **ГОСТ Р 7.0.97-2025 (beta)**.
2. Укажите один вид для всей партии — письмо, приказ, протокол, акт или справку.
   Для общих требований выберите **Другой документ**.
3. Чтобы проверить только оформление, выберите **Только ГОСТ**. Оставьте
   **Сохранить в базе заимствований** выключенным, если текст и миниатюры
   не должны пополнять архив. История и отчёт при этом сохраняются.
4. Загрузите файлы и нажмите **Запустить проверку**. В отчёте документы
   перечислены по именам файлов. ФИО из адресата или подписи не используется
   для поиска пересдач.

| Код | Что проверяет АЛЁНА | Влияет на оценку |
|---|---|---|
| `D1` | Формат и календарная корректность распознанной даты | Да |
| `D2` | Наименование вида документа для приказа, протокола, акта и справки | Да |
| `D3` | Признаки регистрационного номера | Нет |
| `D4` | Расшифровка подписи или текст отметки об электронной подписи | Нет |
| `D5` | Возможный адресат письма, форма изложения в приказе или протоколе | Нет |
| `D6` | Форматы А4 и А5. Для А6 в категории «Другой документ» нужна ручная проверка | Да |
| `D7` | Видимые границы текста на каждом листе. Минимум слева 20 мм, справа 10 мм, сверху и снизу 20 мм | Да |
| `D8` | Порядок и расположение номеров со второй страницы, сверху по центру в 10 мм от края | Да |
| `D9` | Преобладающий размер шрифта и рекомендуемые 12, 13 и 14 пт | Нет |
| `D10` | Оценка абзацного отступа 1,25 см | Нет |
| `D11` | Оценка межстрочного интервала | Нет |
| `D12` | Признаки выравнивания текста по ширине | Нет |
| `D13` | Расположение реквизитов на первом листе. Для письма ориентир — угловой бланк, для приказа, протокола, акта и справки — продольный | Нет |

Для `D13` АЛЁНА определяет положение реквизитов автора по тексту PDF.
Если бланк не удалось распознать или он отличается от выбранного образца,
в отчёте появится рекомендация сверить его с правилами организации.
В категории **Другой документ** проверка пропускается.
[Пункт 6.4 ГОСТа](https://storage.consultant.ru/site20/202507/29/rosstandart_290725-gost.pdf#page=19)
описывает оба варианта, а в приложении В показаны и
[угловой](https://storage.consultant.ru/site20/202507/29/rosstandart_290725-gost.pdf#page=25),
и [продольный](https://storage.consultant.ru/site20/202507/29/rosstandart_290725-gost.pdf#page=26)
бланки письма.

Параметр **Срок хранения свыше 10 лет** увеличивает минимум левого поля
до 30 мм. Он не меняет срок хранения файлов в АЛЁНЕ. Для одного листа
`D8` пропускается. Если дату не удалось распознать или измерить поля
невозможно, приложение предлагает ручную проверку без потери баллов.
Когда остались только рекомендации, оценка не выставляется.

Например, у одностраничного письма с распознанной датой и измеримыми полями
в оценку могут войти три пункта — дата, формат листа и поля. Результат
**3/3** совместим с рекомендацией вручную проверить адресата или подпись.

Система оценивает видимую вёрстку PDF. Параметры стилей, подлинность подписи,
соответствие локальным правилам организации и полноту реквизитов нужно сверять
отдельно. Процент показывает долю выполненных оцениваемых критериев.
[Текст стандарта, разделы 3, 5 и 6](https://storage.consultant.ru/site20/202507/29/rosstandart_290725-gost.pdf).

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
| `S5A` | Цель и задачи. Ход работы отдельно не проверяется |
| `S6` | Главы (нумерованные разделы) |
| `S7` | Подглавы (подразделы) |
| `S8` | Заключение |
| `S9` | Список использованных источников |

Подберите критерии под требования курса. Например, снимите `S3`, если в отчёте
по практике не требуется реферат.

</details>

<details>
<summary><b>Оформление (F1–F12)</b></summary>

| Код | Критерий |
|---|---|
| `F1` | Нумерация страниц |
| `F2` | Шрифт Times New Roman |
| `F3` | Основной текст 14 пт |
| `F4` | Подписи и текст таблиц не крупнее 14 пт |
| `F5` | Шрифт номеров страниц |
| `F6` | Подписи рисунков: «Рисунок 1 – Название» |
| `F7` | Ссылки на рисунки в тексте |
| `F8` | Подписи таблиц: «Таблица 1 – Название» |
| `F9` | Отсутствие точки в конце заголовка |
| `F10` | Ссылки на источники `[N]` |
| `F11` | Поля страницы: 30 / 15 / 20 / 20 мм |
| `F12` | Прописные заголовки структурных элементов |

`F2` учитывает весь документ. При проверке кегля и полей приложение обычно
пропускает титульный лист, задание и распознанные листы его продолжения.
[Как работают критерии и допуски](https://github.com/mxd3v-tech/ALENA/wiki/Критерии-ГОСТ).

</details>

**Балл ГОСТ** — доля выполненных критериев. **Рекомендуемая оценка** учитывает
их веса. Критерий с нулевым весом остаётся в балле ГОСТ и замечаниях. Если
все выбранные веса равны нулю, приложение считает их равными. В полном режиме
можно снять все критерии. В режиме «Только ГОСТ» нужен хотя бы один.

---

## API

Базовый путь — `/api/v1`. Метаданные и ошибки приходят в JSON.
Для примера нужны Bash, Python 3, файл `report.pdf` и ключ с правами
`use_api` и `run_checks`. Запрос создаёт проверку и читает её состояние один раз.

```bash
BASE=http://localhost:5000/api/v1
read -rsp "API key: " AU_API_KEY && echo
job=$(curl -fsS "$BASE/jobs" -H "X-API-Key: $AU_API_KEY" \
    -F 'files=@report.pdf' -F 'threshold=0.6' -F 'gost=S1,S4,F2,F3,F11' \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["job_id"])') &&
curl -fsS "$BASE/jobs/$job" -H "X-API-Key: $AU_API_KEY"
```

Дождитесь `status=done` перед выгрузкой отчёта. В [справочнике API](API_REFERENCE.md)
есть пример с опросом статуса, обработкой ошибок и скачиванием результата.

| Метод | Путь | Действие |
|---|---|---|
| `GET` | `/health` | Проверка живости, без авторизации |
| `GET` | `/section-groups` | Группы текущего преподавателя и права управления |
| `GET` · `POST` | `/sections` | Список личных и групповых разделов · создать раздел |
| `PATCH` · `DELETE` | `/sections/<id>` | Переименовать · удалить раздел |
| `PATCH` | `/jobs/<id>/section` | Переместить проверку с отпечатками |
| `POST` | `/jobs` | Запустить проверку |
| `GET` | `/jobs` · `/jobs/<id>` | Список проверок · состояние одной |
| `POST` | `/jobs/<id>/cancel` | Остановить идущую проверку |
| `GET` | `/jobs/<id>/report` · `/jobs/<id>/export` | HTML-отчёт · PDF |
| `DELETE` | `/jobs/<id>` · `/jobs?scope=own\|all` | Удалить проверку · очистить свои или все данные |
| `GET` | `/memory` | Метаданные доступных отпечатков |
| `DELETE` | `/memory/<key>` | Удалить запись из базы |

Для `DELETE /jobs` параметр `scope` обязателен. `scope=all` доступен только
администратору с `delete_all` и требует `confirm_login=<логин администратора>`.

Используйте заголовок `X-API-Key` или сессию браузера. Для изменяющих запросов
по сессии передайте `X-CSRF-Token` или поле формы `csrf_token`. Доступ к данным
определяют права учётной записи и группы преподавателей.

---

## Хранилище

Непустой `DATABASE_URL` включает **PostgreSQL**, пустой — **JSON** в `memory/`.
Смена переменной сама по себе не переносит данные. Для [переноса](https://github.com/mxd3v-tech/ALENA/wiki/Перенос-данных)
используйте **Администрирование → Миграция базы**. В обоих режимах HTML
хранится отдельно в `reports/`. Сохраните этот каталог вместе с SQL-дампом.

В JSON-режиме каждая проверка хранится в `memory/jobs/<id>.json`. Старый общий
`memory/jobs.json` переносится в этот формат автоматически при первом запуске.
Разделы хранятся в `memory/sections.json`. SQL-дамп включает и пустые разделы.
JSON из базы отчётов включает доступные названия разделов и их родителей.
Состав групп в JSON не переносится. Для импорта групповых разделов нужны
соответствующие группы с теми же идентификаторами и владельцы в их составе.
Для переноса всей структуры вместе с группами используйте SQL-дамп.

При импорте приложение извлекает данные известных таблиц без выполнения
загруженного SQL. Объединение может обновить учётные записи, группы и настройки.
Если при этом группа потеряет участника с работами в её разделах, сначала
исключите его на странице «Группы преподавателей».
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

При переходе на версионированные сессии потребуется один раз войти заново.
При самостоятельной смене пароля сохраняется вход только в текущем браузере.
Сброс администратором и блокировка отзывают все сессии учётной записи.
Восстановление SQL не возвращает старые сессии. Смена пароля не отзывает
ключи API. В хранилище и новых дампах сохраняются их хеши.
Логин удалённой учётной записи резервируется,
чтобы её история оставалась за прежним владельцем.

Каталоги `memory/`, `reports/` и файл `.env` исключены из репозитория.
Срок хранения проверок применяется при запуске сервера и не затрагивает отпечатки.
В выгрузке JSON есть нормализованные тексты работ и миниатюры изображений.

---

## Требования

| | |
|---|---|
| **Python** | 3.11+ |
| **LibreOffice** | Для DOCX / ODT / DOC. Без него эти форматы отклоняются по файлу, PDF в той же партии проверяются как обычно |
| **Times New Roman** | Нужен для точной конвертации документов с этой гарнитурой. Если LibreOffice подставит другой шрифт, это может повлиять на `F2` и `F5` |
| **Библиотеки WeasyPrint** | Нужны для экспорта в PDF. Если WeasyPrint не удаётся загрузить, экспорт возвращает `501` |
| **PostgreSQL** | Опционально |

[`Dockerfile`](Dockerfile) собирает приложение на Python 3.15.
[`docker-compose.yml`](docker-compose.yml) запускает PostgreSQL 16 отдельным сервисом.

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

Эталон из [`tests/fixtures.py`](tests/fixtures.py) проходит все 22 критерия ГОСТ 7.32-2017.
В [тестах ГОСТ](tests/test_gost.py) отдельные нарушения проверяются на изменённых
копиях эталона.

[`tests.yml`](.github/workflows/tests.yml) запускает Ruff на Python 3.11 и тесты
на 3.11 и 3.13 при push в `main`, при pull request и вручную.
[`docker.yml`](.github/workflows/docker.yml) отдельно проверяет сборки из `main`
и тегов `v*`, поддерживает ручной запуск и публикует образ после успешных тестов.
Для Docker Hub нужны секреты `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN`.

### Версии и журнал изменений

При подготовке выпуска добавьте в начало [журнала](checker/changelog.json)
номер в формате `X.Y.Z` и список изменений для пользователей. Первую запись
используют интерфейс и новые отчёты. Создайте тег `vX.Y.Z` на этом коммите.
При отправке тега GitHub Actions проверяет версию, запускает тесты и публикует
GitHub Release с описанием из журнала. Тогда кнопка в разделе «Настройки → О
системе» увидит выпуск. При первом посещении после обновления пользователь
видит изменения в отдельном окне. Просмотр сохраняется в его учётной записи.
Журнал установленной версии доступен по ссылке в боковом меню даже без сети.

При добавлении критерия обновите `GOST_CHECKS`, список вызовов в `check_gost()`
и `FLAW_TEXT` в модуле нужного стандарта — [`checker/gost.py`](checker/gost.py)
или [`checker/gost_7097.py`](checker/gost_7097.py). Для новых сохраняемых
полей проверьте оба хранилища и перенос данных в
[`checker/sqlmigrate.py`](checker/sqlmigrate.py).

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

*Check reports and business documents against GOST 7.32-2017 and GOST R 7.0.97-2025 (beta) and find matching text and images*

[Русский](#алёна) · **English** · [GitHub Wiki (RU)](https://github.com/mxd3v-tech/ALENA/wiki) · [REST API](API_REFERENCE.md)

</div>

> The web interface and reports are in Russian. This guide describes `main`.
> GOST-only mode and five-character job IDs are available starting with
> [v1.0.1](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.0.1).
> GOST R 7.0.97-2025 checks for business documents (beta) are available starting with
> [v1.1.0](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.0).
> The advisory letterhead layout check (`D13`) is available starting with
> [v1.1.1](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.1).
> Personal sections for checks by course and assignment are available starting with
> [v1.1.2](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.2).
> You can use group sections and choose where to search for matches starting with
> [v1.1.3](https://github.com/mxd3v-tech/ALENA/releases/tag/v1.1.3).

---

## What it is

Upload individual files, a folder or a ZIP containing **PDF, DOCX, ODT or DOC**
reports. ALENA creates one standalone HTML report per batch. Teachers can
review matching passages and images, check formatting and copy feedback for
each student. A match needs a teacher's judgment.

**Borrowing and GOST** compares text and images and checks formatting.
**GOST only** reports on the selected criteria and recommends a formatting
grade. Choose one standard for the batch. Both modes archive fingerprints
by default for student reports (GOST 7.32-2017). For business documents
using the **GOST R 7.0.97-2025 (beta)** profile, archiving requires opting in. Job history and the
HTML report are saved in both cases.

---

## Features

| | Check | How it works |
|---|---|---|
| 📝 | **Text similarity** | Sets of five-word sequences with an adjustment for short texts. The report shows the highest similarity per work and shared passages for pairs reaching the threshold. The matrix covers 2–32 works, including relevant archive entries |
| 🖼 | **Duplicated images** | 144-bit pHash for the whole image and two centre crops. Interface screenshots use only the whole image |
| 📐 | **GOST 7.32-2017** | 22 criteria: 10 structural and 12 formatting – from page margins to figure captions |
| 📄 | **GOST R 7.0.97-2025 (beta)** | Up to 13 checks for business documents, including a separate section for manual review |
| 🎓 | **Recommended grade** | Weighted percentage of passed criteria and feedback for each student |
| 🗂 | **Fingerprint base** | A teacher's own archive plus entries from colleagues in shared groups |
| 👥 | **Accounts** | Roles, individual permissions, login history, password policy |
| 🔌 | **REST API** | `/api/v1` with key access – for embedding into an LMS or your own services |
| 📄 | **Export** | Standalone HTML (opens offline) and PDF via WeasyPrint |

### When to review manually

Screenshots of the same interface can look alike even when students worked
independently. Borderline pairs are flagged for manual review and excluded
from the duplicate count.

Documents with fewer than 30 normalized words skip text comparison and
GOST 7.32-2017 checks. GOST R 7.0.97-2025 still checks short documents
with extractable text. Textless scans need manual review. Full mode still
compares any extracted images. Files that fail to open or
convert appear with an error in the roster. They receive no grade, contribute
to no average and add no fingerprints.

---

## How it works

```mermaid
flowchart TD
    accTitle: How ALENA checks documents
    accDescr: ALENA checks formatting against GOST. Full mode also compares text and images. ALENA creates one HTML report for the batch.

    batch(["Files, folder or ZIP"])
    batch --> pdf("PDF<br/>No conversion")
    batch --> office("DOCX · ODT · DOC<br/>LibreOffice → PDF")
    pdf & office --> pages("Read PDF pages")

    pages --> gost("GOST checks<br/>Structure and layout")
    pages -.-> match("Similarity checks<br/>Text and images")
    gost --> report(["HTML report per batch<br/>PDF on request"])
    match -.-> report

    classDef default fill:#f6f8fa,stroke:#8c979e,color:#1a1f1b
    classDef check fill:#e8f1ea,stroke:#578568,color:#174124
    classDef result fill:#015d1e,stroke:#35794a,color:#fff,font-weight:bold
    class gost,match check
    class report result
```

The dotted arrows show the similarity checks. **GOST only** skips this step.
In **Borrowing and GOST** mode, ALENA compares submissions within the batch
and optionally against the archive. It compares five-word sequences for text
and pHash values for images. Both modes can save fingerprints for future checks.

Margins, fonts and page numbers are measured on laid-out pages. LibreOffice
may paginate the document differently from the author's editor. Upload a PDF
from that editor to preserve the original layout.

**Resubmissions** are handled per pair. When the identified student name and
group match, ALENA skips that comparison. Other students' submissions can still
match the same archive entry.

---

## Quick start

### Docker (recommended)

For a new installation, create `.env` in the project directory and replace
the example values before starting Compose.

```bash
cp .env.example .env
# Set AU_PASSWORD, SECRET_KEY, POSTGRES_PASSWORD and the matching DATABASE_URL
docker compose up -d --build
docker compose ps
```

Open <http://localhost:5000> and sign in with `AU_USERNAME` / `AU_PASSWORD`.
Use a unique password of at least 10 characters with letters and digits.
By default the first sign-in prompts you to change it. Existing installations
use the accounts already in storage.

The image includes LibreOffice, Microsoft fonts and the WeasyPrint libraries.
To use the published Docker Hub image instead of building locally, configure
`.env` as above and run these commands.

```bash
docker compose pull web
docker compose up -d --no-build
```

### Local

Use Bash and Python 3.11+. Pass settings in the process environment.
Running `python app.py` does not load `.env` automatically.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
read -rsp "AU_PASSWORD: " AU_PASSWORD && export AU_PASSWORD && echo
python app.py            # http://localhost:5000
# python app.py 8080     # another port
```

Without `DATABASE_URL` the app uses the JSON store in `memory/`. The initial
login defaults to `admin`. The development server listens on all interfaces.

### On a server

```bash
gunicorn --workers=1 --threads=8 --timeout=300 -b 0.0.0.0:5000 app:app
```

> ⚠️ **Use a single Gunicorn worker (`--workers=1`).**
> In-flight chunked uploads and live job state live in process memory. With a
> second worker, chunks of one batch reach different processes and the upload
> fails with «Загрузка не найдена». Concurrency comes from `--threads`.
> Behind one nginx proxy, set `AU_TRUSTED_PROXY_COUNT=1` and prevent clients
> from reaching the application port directly. Keep `0` without a proxy.

---

## Configuration

Startup settings are documented in
[`.env.example`](.env.example).

| Variable | Purpose |
|---|---|
| `AU_USERNAME` · `AU_PASSWORD` · `AU_FIO` | First administrator. Used only while the account list is empty |
| `SECRET_KEY` | Set a persistent session secret in production. An empty value or the example placeholder generates a new key at startup, requiring users to sign in again after a restart |
| `AU_API_KEY` | Key for `/api/v1`, assigned to the first administrator at bootstrap |
| `AU_HTTPS` | `1` behind HTTPS: the session cookie is marked `Secure` |
| `AU_TRUSTED_PROXY_COUNT` | Number of trusted reverse proxies used to resolve the client IP (default `0`) |
| `DATABASE_URL` | PostgreSQL. Empty: JSON store in `memory/` |
| `AU_MAX_UPLOAD_MB` | Upload limit per batch, MiB (default 5120). A batch may contain up to 5000 documents. Their combined size after unpacking all ZIPs is limited to twice this setting. The API request limit is 600 MiB including multipart overhead. The browser uploads in chunks |
| `AU_TMP_DIR` | Where uploads are staged. Check it is on disk, not tmpfs – otherwise a multi-gigabyte batch is written straight into RAM |
| `AU_SOFFICE` | Path to LibreOffice if it is outside `PATH` |
| `PORT` | Compose host port (default 5000). Gunicorn listens on 5000 in the container. Pass the port as an argument to `app.py` |
| `POSTGRES_USER` · `POSTGRES_PASSWORD` · `POSTGRES_DB` | Compose database settings. The `db` service starts and requires a password even with an empty `DATABASE_URL` |

Use **Администрирование → Настройки** (Administration → Settings) for web form
defaults, grade weights and scale, retention, password and lockout policies.
Each standard has its own criteria and weights. API requests that omit
`threshold` and `gost` use 60% and all applicable criteria for the selected standard.
Default weights and scale come from the administrator's settings.

---

## The interface

| Section | Contents |
|---|---|
| **Проверки** (Checks) | Uploaded batches, progress, reports, stopping a running check |
| **Разделы** (Sections) | Personal and group courses and assignments, history and launch shortcuts |
| **Новая проверка** (New check) | Choose a standard and mode, upload a folder or ZIP, pick GOST criteria and weights, and set the threshold for borrowing checks |
| **Обзор** (Overview) | Digest: performance, frequent violations, trends |
| **База отчётов** (Fingerprint base) | Fingerprints, CSV listing, JSON export, record deletion |
| **Пользователи** (Users) | Accounts, permissions, API key issuance |
| **Группы преподавателей** (Teacher groups) | Shared fingerprint access |
| **Журнал входов** (Login history) | Sign-in attempts, SQL exports and database imports |
| **Настройки** (Settings) | Defaults, passwords, system state |
| **Миграция базы** (Migration) | Move data between JSON and PostgreSQL, both ways |

### Checks by course and assignment

Open **Разделы** in the sidebar. Choose **Личные** for personal sections or
**Групповые** and a teacher group for shared sections. Use **Создать раздел**
for a course or standalone assignment and **Добавить задание** for a child.
Click a name to open history or **Проверить** to start a check. You can still
choose or create a section on **Новая проверка** after picking files.

Course totals include all assignments. The catalog separates the number of
your checks from the number of stored works available for comparison.
In full mode choose where to file a job and where to search independently.
By default the comparison uses the selected assignment or course, including
its children. Personal sections use your work, group sections use the
group's work. You can expand to the parent course, search your whole
accessible archive (default for unfiled checks) or compare the current
batch only. Files in the same batch always compare with each other in full mode.

**Без раздела** in history finds unfiled checks. **Переместить** moves a job
with its fingerprints. Moving into a group section shares those fingerprints.
Reports retain the original results and section name. Deleting a section
unfiles the checks and fingerprints of all its contributors. Remove assignments
first and wait for affected jobs to finish.

### Roles and permissions

By default a teacher sees their own checks and archive. Fingerprint keys
include the owner so entries for the same student stay separate across teachers.

The `admin` role grants access to the administration pages. Other actions
depend on the permissions set for each account.

| Permission | Grants |
|---|---|
| `run_checks` | Start checks, manage personal sections and move own jobs |
| `delete_own` | Delete own checks |
| `delete_all` | With the `admin` role, delete other teachers' jobs, clear all teachers' data and perform a full restore |
| `manage_base` | Delete individual fingerprints. Deleting a colleague's entry also requires `admin` and `delete_all` |
| `see_all` | Read all checks and reports, view and export all fingerprints |
| `use_api` | Use the API with a key |

Revoking `run_checks` leaves the account's history accessible. Only the owner
can cancel a check. `see_all` does not expand the comparison pool or grant
deletion rights. Global cleanup requires `admin`, `delete_all` and confirmation
with the current administrator's login.
Accounts created before `delete_all` was introduced do not receive it
implicitly. Enable it explicitly under **Пользователи** (Users).

Deleting one check keeps its fingerprints. Clearing the caller's own data with
`delete_own` also deletes their fingerprints. History, HTML reports and the selected
fingerprints are removed together. A storage failure rolls back the operation.

### Teacher groups

At **Группы преподавателей** (`/admin/teams`), administrators designate section
managers and set the sharing policy. When creating or editing a group, type part
of a name or login in **Добавить участника**, choose a match and save the group.
An empty search shows no suggestions. New groups share only
fingerprints filed in that group's sections. Pre-existing groups keep sharing
all members' fingerprints, including personal, unfiled and other groups'
entries, until explicitly changed. Unrelated section names stay private.

Access from different groups combines. Membership allows viewing, exporting
and comparing shared fingerprints. It grants no access to colleagues' history
or reports and no permission to delete their entries. Administrators and
designated members with `run_checks` can manage group sections. Filing a job
there requires both membership and `run_checks`.

Removing a member unfiles their jobs and fingerprints in that group's sections.
Disbanding a group removes its sections and unfiles all their contents. Owners
keep their reports and fingerprints. Other group grants remain in effect.

For text and images, matching student names and groups exclude that pair only,
even if the student resubmits to another teacher in the group.
When no student name is recognized (even if only the group is known), only the
exact previous version with the same filename and SHA-256 of normalized text is
skipped. A textless scan uses the filename, image pHashes and page numbers. Other
anonymous works are still compared with one another.

---

## GOST R 7.0.97-2025 criteria (beta)

The **beta** label describes ALENA's implementation of selected requirements
from the [standard for organizational and administrative documents](https://protect.gost.ru/gost/details/360994e3-9a70-47b9-ab3a-cf21809e26ed).
In **Новая проверка → Стандарт оформления**, choose **ГОСТ Р 7.0.97-2025 (beta)**.
Choose one document type per batch — letter, order, minutes, act, certificate
or **Другой документ** for general checks. For formatting alone, select
**Только ГОСТ**. Leave **Сохранить в базе заимствований** unchecked to keep
the documents out of the comparison archive. ALENA lists them by filename.

- Scored checks cover the date format (`D1`), type heading where applicable
  (`D2`), paper size (`D6`), visible margins (`D7`) and page numbers from
  page two onwards (`D8`). Select storage over ten years for a minimum left
  margin of 30 mm. This option does not change application retention.
- Registration numbers, signatures, type-specific wording and addressees
  (`D3`–`D5`), font size and estimates of paragraph layout (`D9`–`D12`)
  receive separate advisory results. Inconclusive checks also require manual
  review. The grade only uses applicable scored results.
- `D13` compares the first-page letterhead with a preferred layout. ALENA
  looks for the sender's details at the top left on letters and across the
  top on orders, minutes, acts and certificates. It skips **Другой документ**.
  The check is advisory. Figures В.2 and В.3 illustrate both layouts for letters.
- Signature authenticity, local policies and the full set of required details
  need manual verification. See the [API reference](API_REFERENCE.md) for all codes.

A one-page letter can pass all three scored checks for date, paper size
and margins and still have recommendations about the addressee or signature.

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
| `S5A` | Aim and objectives. The course of work is not checked separately |
| `S6` | Numbered chapters |
| `S7` | Subsections |
| `S8` | Conclusion |
| `S9` | List of references |

Choose the criteria required for your course. For example, deselect `S3` if
an internship report does not require an abstract.

</details>

<details>
<summary><b>Formatting (F1–F12)</b></summary>

| Code | Criterion |
|---|---|
| `F1` | Page numbering |
| `F2` | Times New Roman typeface |
| `F3` | Body text at 14 pt |
| `F4` | Captions and table text no larger than 14 pt |
| `F5` | Page-number typeface |
| `F6` | Figure captions: «Рисунок 1 – Название» |
| `F7` | In-text references to figures |
| `F8` | Table captions: «Таблица 1 – Название» |
| `F9` | No full stop at the end of headings |
| `F10` | Source references in brackets `[N]` |
| `F11` | Page margins: 30 / 15 / 20 / 20 mm |
| `F12` | Uppercase structural-element headings |

`F2` covers the entire document. Font size and margin checks normally skip
the title page, assignment sheet and recognised continuation pages.

</details>

The **GOST score** is the percentage of selected criteria passed. The
**recommended grade** uses their weights. A zero-weight criterion still
counts towards the GOST score and appears in feedback if it fails. If all
selected weights are zero, they count equally. Full mode allows an empty
selection. GOST-only mode requires at least one criterion.

---

## API

The base path is `/api/v1`. Metadata and errors use JSON. This Bash example
requires Python 3, a file named `report.pdf` and a key with `use_api` and
`run_checks`. It submits a job and reads its status once.

```bash
BASE=http://localhost:5000/api/v1
read -rsp "API key: " AU_API_KEY && echo
job=$(curl -fsS "$BASE/jobs" -H "X-API-Key: $AU_API_KEY" \
    -F 'files=@report.pdf' -F 'threshold=0.6' -F 'gost=S1,S4,F2,F3,F11' \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["job_id"])') &&
curl -fsS "$BASE/jobs/$job" -H "X-API-Key: $AU_API_KEY"
```

Wait for `status=done` before downloading the report. See the
[API reference](API_REFERENCE.md) for a complete polling and download example.

| Method | Path | Action |
|---|---|---|
| `GET` | `/health` | Liveness check, no auth |
| `GET` | `/section-groups` | List group memberships and section management rights |
| `GET` · `POST` | `/sections` | List personal and group sections · create a section |
| `PATCH` · `DELETE` | `/sections/<id>` | Rename · delete a section |
| `PATCH` | `/jobs/<id>/section` | Move a job with its fingerprints |
| `POST` | `/jobs` | Start a check |
| `GET` | `/jobs` · `/jobs/<id>` | List checks · one check's state |
| `POST` | `/jobs/<id>/cancel` | Stop a running check |
| `GET` | `/jobs/<id>/report` · `/jobs/<id>/export` | HTML report · PDF |
| `DELETE` | `/jobs/<id>` · `/jobs?scope=own\|all` | Delete a check · clear own or all data |
| `GET` | `/memory` | Metadata for visible fingerprints |
| `DELETE` | `/memory/<key>` | Delete a base record |

`DELETE /jobs` requires an explicit `scope`. `scope=all` is restricted to an
administrator with `delete_all` and also requires
`confirm_login=<administrator login>`.

Send `X-API-Key` or use a browser session. For session-authorized writes,
include `X-CSRF-Token` or the `csrf_token` form field. Account permissions
and group membership determine which data the caller can access.

---

## Storage

A nonempty `DATABASE_URL` selects **PostgreSQL**. Otherwise the app uses
**JSON files** in `memory/`. Changing the setting does not copy data. Use
**Администрирование → Миграция базы** to move between backends. Both store
HTML separately in `reports/`. Back up this directory alongside the SQL dump.

In JSON mode each check is stored in `memory/jobs/<id>.json`. The legacy shared
`memory/jobs.json` is migrated to this layout automatically on first start.
Sections are stored in `memory/sections.json`. SQL backups include empty sections.
JSON fingerprint exports include visible sections and their parents.
Group memberships are omitted. Importing shared sections requires groups
with matching IDs that include the owners. Use SQL to migrate groups too.

The importer reads known tables without executing uploaded SQL. A merge can
update accounts, groups and settings. If a merge would remove a member with
work in shared sections, first remove that member on the group management page.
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

`memory/`, `reports/` and `.env` are excluded from the repository. Retention
is applied at startup and leaves fingerprints intact. Fingerprint JSON
includes normalized report text and image thumbnails.

---

## Requirements

| | |
|---|---|
| **Python** | 3.11+ |
| **LibreOffice** | For DOCX / ODT / DOC. Without it those formats are refused per file, and PDFs in the same batch are still checked |
| **Times New Roman** | Needed for faithful conversion of documents using this font. Font substitution can affect `F2` and `F5` |
| **WeasyPrint libraries** | Required for PDF export. Export returns `501` if WeasyPrint cannot load |
| **PostgreSQL** | Optional |

The [Dockerfile](Dockerfile) builds the app on Python 3.15.
[Compose](docker-compose.yml) runs PostgreSQL 16 as a separate service.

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

The [reference report](tests/fixtures.py) passes all 22 GOST 7.32-2017 criteria. The
[GOST tests](tests/test_gost.py) introduce specific defects in copies of it.

[tests.yml](.github/workflows/tests.yml) runs Ruff on Python 3.11 and tests
on 3.11 and 3.13 for pushes to `main`, pull requests and manual runs.
[docker.yml](.github/workflows/docker.yml) verifies pushes to `main` and
`v*` tags and can be run manually. Publishing to Docker Hub after the test
run requires `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`.

For a release, prepend a version `X.Y.Z` and user-facing changes to the
[changelog](checker/changelog.json). The UI and reports use the first entry.
Pushing the matching `vX.Y.Z` tag triggers version validation, tests and a
GitHub Release in the upstream repository.

When adding a criterion, update `GOST_CHECKS`, the calls in `check_gost()`
and `FLAW_TEXT` in [checker/gost.py](checker/gost.py) or
[checker/gost_7097.py](checker/gost_7097.py). Check both storage
backends and [data migration](checker/sqlmigrate.py) when adding persisted fields.

---

## License

[GNU AGPL-3.0](LICENSE) · `#au_team`
