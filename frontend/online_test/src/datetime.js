// Единое отображение дат проекта. ХМАО — Югра живёт в UTC+5 (Asia/Yekaterinburg)
// круглый год. В API время хранится в UTC, поэтому показываем его в поясе проекта,
// а не в случайном поясе устройства.
export const PROJECT_TIME_ZONE = 'Asia/Yekaterinburg';

const dateTimeFormatter = new Intl.DateTimeFormat('ru-RU', {
  timeZone: PROJECT_TIME_ZONE,
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

// Старые ответы API могли приходить без смещения. Считаем их UTC: иначе
// `new Date(iso)` примет строку за локальное время и даст сдвиг на часовой пояс.
export function parseApiDate(value) {
  if (value instanceof Date) return value;
  if (typeof value !== 'string') return new Date(value);
  const hasTimeZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value);
  return new Date(hasTimeZone ? value : `${value}Z`);
}

// Дата и время в формате ДД.ММ.ГГГГ, ЧЧ:ММ.
export function formatDateTime(value) {
  if (!value) return '—';
  const parsed = parseApiDate(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  const parts = dateTimeFormatter.formatToParts(parsed);
  const pick = (type) => parts.find((part) => part.type === type)?.value || '';
  return `${pick('day')}.${pick('month')}.${pick('year')}, ${pick('hour')}:${pick('minute')}`;
}

// Значение поля-даты хранится в ISO (`YYYY-MM-DD`), участнику показываем
// привычный порядок `ДД.ММ.ГГГГ`.
export function formatIsoDate(value) {
  if (typeof value !== 'string') return value;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return match ? `${match[3]}.${match[2]}.${match[1]}` : value;
}

export function formatFieldValue(type, value) {
  return type === 'date' ? formatIsoDate(value) : value;
}

// Ввод даты в форме: в поле — ДД.ММ.ГГГГ, в ответе — ISO (YYYY-MM-DD).
export function dateDigits(value) {
  return String(value ?? '').replace(/\D/g, '').slice(0, 8);
}

export function formatDateDigits(digits) {
  if (digits.length <= 2) return digits;
  if (digits.length <= 4) return `${digits.slice(0, 2)}.${digits.slice(2)}`;
  return `${digits.slice(0, 2)}.${digits.slice(2, 4)}.${digits.slice(4)}`;
}

// Пустая строка — неполная или несуществующая дата: её нельзя отправлять.
// Отсекаем 31.02 и подобные даты до отправки: сервер всё равно проверит,
// но лучше не показывать человеку непонятную ошибку после отправки.
export function isoFromDateDigits(digits) {
  if (digits.length !== 8) return '';
  const day = Number(digits.slice(0, 2));
  const month = Number(digits.slice(2, 4));
  const year = Number(digits.slice(4));
  if (year < 1900 || year > 2100) return '';
  const date = new Date(Date.UTC(year, month - 1, day));
  if (
    date.getUTCFullYear() !== year
    || date.getUTCMonth() !== month - 1
    || date.getUTCDate() !== day
  ) {
    return '';
  }
  return `${digits.slice(4)}-${digits.slice(2, 4)}-${digits.slice(0, 2)}`;
}
