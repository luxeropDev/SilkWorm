// Streamlit has no translations of its own. This replaces the few English words it draws
// itself (upload field, table tools, calendar). Text from the analysed data is never touched.
(() => {
  if (window.silkwormRu) return;
  window.silkwormRu = true;
  document.documentElement.lang = "ru";
  // Number and date formats of tables and calendars follow the browser language.
  try {
    Object.defineProperty(navigator, "language", { get: () => "ru-RU", configurable: true });
    Object.defineProperty(navigator, "languages", { get: () => ["ru-RU", "ru"], configurable: true });
  } catch (error) { /* formats stay in the browser language */ }

  const words = {
    "Upload": "Выбрать файл", "Browse files": "Выбрать файл", "Drag and drop a file here": "Перетащите файл сюда",
    "Drag and drop file here": "Перетащите файл сюда", "Remove file": "Убрать файл", "Delete file": "Убрать файл",
    "Cancel upload": "Отменить загрузку", "Upload file": "Загрузить файл", "Error": "Ошибка",
    "Search": "Поиск", "Fullscreen": "На весь экран", "Close fullscreen": "Выйти из полноэкранного режима",
    "Download as CSV": "Скачать как CSV", "Show/hide columns": "Показать или скрыть колонки", "Clear selection": "Снять выбор",
    "Sort ascending": "По возрастанию", "Sort descending": "По убыванию", "Format": "Формат", "Autosize": "Подобрать ширину",
    "Pin column": "Закрепить колонку", "Unpin column": "Открепить колонку", "Hide column": "Скрыть колонку", "Statistics": "Статистика",
    "Copy column name": "Копировать название", "Automatic": "Автоматически", "Localized": "Как в системе", "Plain": "Без разделителей",
    "Compact": "Кратко", "Dollar": "Доллар", "Euro": "Евро", "Yen": "Иена", "Percent": "Проценты", "Scientific": "Научный",
    "Accounting": "Бухгалтерский", "Distance": "Давность", "Calendar": "Календарь", "Duration": "Длительность",
    "No results": "Ничего не найдено", "No options": "Нет вариантов", "Select all": "Выбрать все", "Clear all": "Очистить",
    "Clear value": "Очистить", "Clear": "Очистить", "Open": "Открыть", "Close": "Закрыть", "Values": "Значения", "Empty": "Пустые",
    "Distinct": "Уникальные", "Minimum": "Минимум", "Median": "Медиана", "Maximum": "Максимум", "Average": "Среднее", "Sum": "Сумма",
    "Range": "Размах", "Count": "Количество", "Standard deviation": "Стандартное отклонение", "Average length": "Средняя длина",
    "Minimum length": "Минимальная длина", "Maximum length": "Максимальная длина", "No data": "Нет данных", "Based on sample": "По выборке",
    "Choose date": "Выберите дату", "Choose date range": "Выберите период", "Previous": "Назад", "Next": "Вперёд",
    "Previous month": "Предыдущий месяц", "Next month": "Следующий месяц", "Skip to main content": "Перейти к содержанию",
    "Connecting": "Подключение", "Connection error": "Нет связи с приложением", "Press Enter to apply": "Нажмите Enter",
    "Show password text": "Показать", "Help": "Справка", "Loading...": "Загрузка…", "Dismiss": "Закрыть",
    "Choose an option": "Выберите вариант", "Choose options": "Выберите варианты", "Dataframe column menu": "Меню колонки",
    "Use arrow keys to navigate dates. Enter to select. Escape to close.": "Стрелки — переход по датам, Enter — выбор, Escape — закрыть.",
  };
  // Column types appear only as icon titles in the column menu.
  const types = { "text": "текст", "number": "число", "datetime": "дата и время", "date": "дата", "progress": "шкала", "object": "объект", "boolean": "да/нет" };
  const parts = { day: "день", month: "месяц", year: "год" };
  const patterns = [
    [/^Help for (.+)$/, (m) => `Справка: ${m[1]}`],
    [/^(?:(day|month|year), )?(.*?) ?(start|end) date$/, (m) => `${m[2]}: ${m[3] === "start" ? "начало" : "конец"}${m[1] ? `, ${parts[m[1]]}` : ""}`],
    [/^(.+) — (start|end)$/, (m) => `${m[1]}: ${m[2] === "start" ? "начало" : "конец"}`],
    [/^Choose date( range)?, (.+)$/, (m) => `${m[1] ? "Выберите период" : "Выберите дату"}, ${m[2]}`],
    [/^(\d+) options? available\.?$/, (m) => `Доступно вариантов: ${m[1]}`],
    [/^([\d.]+)\s?([KMG])B per file(.*)$/, (m) => `до ${m[1].replace(".", ",")} ${{ K: "КБ", M: "МБ", G: "ГБ" }[m[2]]}${m[3]}`],
    [/^File must be ([\d.]+)\s?MB or smaller\.?$/, (m) => `Файл должен быть не больше ${parseInt(m[1], 10)} МБ.`],
    [/^(.*) files are not allowed\.?$/, () => "Такой тип файла не поддерживается. Нужен CSV."],
    [/^([\d.]+)\s?([KMG]?)B$/, (m) => `${m[1].replace(".", ",")} ${{ "": "Б", K: "КБ", M: "МБ", G: "ГБ" }[m[2]]}`],
    [/^Remove (.+)$/, (m) => `Убрать ${m[1]}`],
  ];
  const chrome = '[data-testid^="stFileUploader"],[data-testid^="stElementToolbar"],[data-testid^="stDataFrameColumn"],'
    + '[data-testid^="stDateInput"],[data-testid="stTooltipContent"],[role="tooltip"],[data-baseweb],[role="listbox"],'
    + '[data-testid="InputInstructions"],[data-testid="stMultiSelect"],[data-testid="stSelectbox"],[data-testid="stConnectionStatus"],'
    + '[data-testid="stSkipToContent"],[data-testid="stTooltipIcon"],[data-testid="stSlider"],[data-react-aria-top-layer],[data-live-announcer],button[aria-label="Dismiss"]';
  const translate = (text) => {
    const key = text.trim();
    if (Object.hasOwn(words, key)) return text.replace(key, words[key]);
    for (const [pattern, build] of patterns) { const m = key.match(pattern); if (m) return build(m); }
    return null;
  };
  const visit = (root) => {
    const base = root.nodeType === 3 ? root.parentElement : root;
    if (!base || !base.querySelectorAll) return;
    const inside = !!base.closest(chrome);
    const areas = inside ? [base] : base.querySelectorAll(chrome);
    for (const area of areas) {
      const walker = document.createTreeWalker(area, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const russian = translate(node.data);
        if (russian !== null && russian !== node.data) node.data = russian;
      }
      for (const element of [area, ...area.querySelectorAll("[aria-label],[title],[placeholder]")]) {
        for (const name of ["aria-label", "title", "placeholder"]) {
          const value = element.getAttribute(name);
          const russian = value && ((name === "title" && types[value]) || translate(value));
          if (russian && russian !== value) element.setAttribute(name, russian);
        }
      }
    }
  };
  // The active section is marked by the server; tell assistive technology as well.
  const markCurrent = () => document.querySelectorAll('[class*="st-key-sw_link_"] a, [class*="st-key-sw_panel_"] a').forEach((link) => {
    const active = !!link.closest('[class*="_active"]');
    if (active !== link.hasAttribute("aria-current")) active ? link.setAttribute("aria-current", "page") : link.removeAttribute("aria-current");
  });
  visit(document.body);
  markCurrent();
  new MutationObserver((changes) => {
    for (const change of changes) {
      if (change.type === "childList") change.addedNodes.forEach(visit);
      else visit(change.target);
    }
    markCurrent();
  }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["aria-label", "title", "placeholder"] });
})();
