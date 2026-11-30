export enum QuestionType{
    One = 'one',
    Some = 'some',
    Match = 'match',
    Text = 'text',
    Textarea = 'textarea',
    Fio = 'fio',
    Certificate = 'certificate',
    Date = 'date',
    Email = 'email',
    Select = 'select',
    Municipality = 'municipality',
    Checkbox = 'checkbox',
    Phone = 'phone',
    Consent = 'consent'
}

// Поля персональных данных: всегда без оценки, показываются отдельной
// карточкой «Данные участника» и включают автоматическое согласие на ПДн.
export const DATA_QUESTION_TYPES: QuestionType[] = [
    QuestionType.Fio,
    QuestionType.Date,
    QuestionType.Email,
    QuestionType.Phone,
    QuestionType.Certificate,
    QuestionType.Municipality,
];

// Все поля без оценки (points=0). `text` сюда не входит — он может быть и
// зачётным, и полем сбора данных. `consent` оставлен для чтения старых тестов.
export const FIELD_QUESTION_TYPES: QuestionType[] = [
    ...DATA_QUESTION_TYPES,
    QuestionType.Select,
    QuestionType.Checkbox,
    QuestionType.Textarea,
    QuestionType.Consent,
];

export function isDataFieldType(type: QuestionType): boolean {
    return DATA_QUESTION_TYPES.includes(type);
}

export function isFieldType(type: QuestionType): boolean {
    return FIELD_QUESTION_TYPES.includes(type);
}
export interface Answer {
    id: number;                   // локальный номер для v-for :key
    questionId: number | string;  // как у вопроса: число — новый, строка — UUID с бэкенда
    uuid?: string;                // настоящий UUID с бэкенда (нет у новых элементов)
}
export interface Question {
    questionId: number | string;  // число — новый вопрос, строка — UUID с бэкенда
    text: string;
    type: QuestionType;
    required?: boolean;
    points?: number;              // вес вопроса: 0 — без оценки (сбор данных), 1..5 — зачётный
    // Вопрос без оценки собирает персональные данные (для типов ПДн — всегда).
    isPersonalData?: boolean;
    imageIds?: string[];          // id изображений из /api/media
}
export interface OneCorrect extends Answer {
    text: string;
    isCorrect: boolean;
}
export interface SomeCorrect extends Answer {
    text: string;
    isCorrect: boolean;
}
export interface MatchAnswers extends Answer {
    text1: string;
    text2: string;
}
export interface TextAnswers extends Answer {
    text: string;
}

export type AnyAnswer = OneCorrect | SomeCorrect | MatchAnswers | TextAnswers;
export interface QuestionItem{
    id: number;
    question: Question;
    answers: AnyAnswer[];
}