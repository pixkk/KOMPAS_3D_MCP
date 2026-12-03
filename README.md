# KOMPAS-3D MCP

MCP-сервер, который даёт ИИ-ассистенту (Claude Code / Claude Desktop) управлять КОМПАС-3D через COM API:
чертежи (листы, рамки, штамп, виды, размеры, обозначения, таблицы, спецификации), 3D-детали и сборки,
экспорт. 109 инструментов + универсальный доступ ко всему API (около 22 000 методов).

## Требования
* Windows и установленный КОМПАС-3D (проверялся v21).
* Python 3.10 или новее (64-бит), в PATH.

## Установка
1. Распакуйте архив в любую постоянную папку (например `C:\Tools\kompas-mcp`) — сервер запускается оттуда.
2. Запустите **`install.bat`** (двойным щелчком) или `python install.py`. Установщик:
   * ищет КОМПАС в реестре и стандартных папках; **если не нашёл — попросит указать папку установки**
     (корень, например `C:\Program Files\ASCON\KOMPAS-3D v22`, или её подпапку `Bin`; путь проверяется и запоминается);
   * ставит зависимости (`mcp`, `pywin32`);
   * делает самопроверку (загрузка библиотек КОМПАС и списка инструментов);
   * спрашивает, куда подключить сервер: Claude Code, Claude Desktop или только показать настройку.
3. Перезапустите Claude и попросите: «подключись к КОМПАС и покажи состояние».

Без вопросов: `python install.py --kompas "D:\Program Files\KOMPAS" --register claude-code --yes`.
Другие параметры: `--no-pip`, `--no-detect`, `--register claude-desktop|none`.
Путь к КОМПАС хранится в `%USERPROFILE%\.kompas-mcp\config.json` (можно переопределить переменной `KOMPAS_BIN` —
папка `Bin`, где лежит `kAPI7.tlb`).

Ручное подключение (если не нужен установщик): добавьте в конфиг MCP-клиента
```json
{"mcpServers": {"kompas3d": {"command": "python", "args": ["C:\\Tools\\kompas-mcp\\run_server.py"]}}}
```
Удаление: `claude mcp remove kompas3d` (или запись `kompas3d` в `claude_desktop_config.json`), затем удалить папку и
`%USERPROFILE%\.kompas-mcp`.

## Как передать другому человеку
Отправьте zip-архив целиком. Получателю нужны: Windows, КОМПАС-3D, Python 3.10+ (см. «Установка»). Ничего
из вашей машины (пути, настройки) в архиве нет: путь к КОМПАС установщик определит или спросит.

## Работа
КОМПАС запускается сам при первом вызове (`kompas_connect`) или подключается к уже открытому.
Единицы: мм и градусы. Объекты COM — хэндлы `@h12`. Константы в аргументах: `"#Enum.member"`.

| Группа | Инструменты |
|---|---|
| Приложение/API | kompas_connect, kompas_status, diagnose, kompas_get/set/call/cast/interfaces, api_search, api_describe, enum_lookup, kompas_command |
| Документы | doc_new/open/list/activate/save/save_as(.pdf .dxf .dwg .svg)/close/rebuild, doc_property_set (штамп) |
| Листы, штамп | sheet_* (несколько листов, USER, рамки: layout_styles_list), stamp_get/set, techreq_set |
| Виды | view_* (проекции, стандартные, разрез, по стрелке, выносной, местный, разрыв, скрытые линии, элементы модели), layer_* |
| 2D | draw_2d, annotate_2d (все размеры, выноски, шероховатость, допуски формы, центры, таблицы…), object_*, object_transform, array_2d, fillet_2d, chamfer_2d, trim_2d, offset_2d, constraint_add |
| Разное 2D | insert_fragment, insert_image, variable_*, group_create, line_style_create, assoc_table_add |
| 3D | sketch_begin/end (эскиз рисуется теми же draw_2d), extrude, revolve, fillet, chamfer, feature_add, annotate_3d, component_add, mate_add, model_faces |
| Спецификация | spec_add_rows, spec_list |
| Проверка результата | screenshot (только окно КОМПАС), zoom_region, dialogs, dialog_click |

Типовой поток: `doc_new(part)` → `sketch_begin` → `draw_2d` → `sketch_end` → `extrude` → `doc_save_as(x.m3d)` →
`doc_new(drawing)` → `sheet_configure(A3)` → `view_add_projection(x.m3d)` → `annotate_2d` → `doc_property_set` → `doc_save_as(.pdf)`.

## Особенности и ограничения
* Результат проверяйте `screenshot` (PNG в папке `shots/`, снимается только окно документа) и `diagnose`
  (ошибки КОМПАС, состояние элементов 3D, невалидные объекты чертежа).
* Экспорт в растр через `SaveAs` (PNG/JPG/BMP/TIF/EMF) не возвращается, векторные форматы работают; для картинок — `screenshot`.
* Координаты в `draw_2d`/`annotate_2d`/`assoc_table_add` — в системе целевого вида (`view=0` — координаты листа);
  листы многолистового чертежа идут подряд по X (параметр `sheet`).
* `~` в тексте КОМПАС — служебный символ (литерал `~~`); `IArc.Direction=True` — по часовой; знаки допусков формы —
  по `SDK/NumbSymb.frw`; слой объекта назначается после первого Update; текущий слой скрыть нельзя.
* Не меняется через API: тип листа (`SheetType`); разнесённый вид требует разнесённой сборки; гиперссылки —
  только на файл и на вид; размер с обрывом — значение задаётся вручную.
* Не реализовано: печать, макрообъекты, OLE, запуск команд библиотек, библиотечные стили линий/штриховок/текстов.
* Каталог API (`kompas_mcp/api_catalog.json`) собран по КОМПАС v21; пересборка: `python dev/tools_gen_catalog.py`.
