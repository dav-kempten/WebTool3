/**
 * Abrechnung einer Tour oder eines Kurses (Backend: server/claims.py), im
 * Aufbau des Formulars "Abrechnung" der Sektion. Beträge kommen als
 * Dezimal-Strings ("40.00"), Daten als ISO-Datum.
 */

/**
 * URL-Segment der API, wie beim Ausdruck; 'blank' ist das Blanko-Formular ohne
 * Veranstaltung, 'climbing' die Abrechnung der Kletterschule (server/climbing.py).
 */
export type ClaimKind = 'tours' | 'instructions' | 'sessions' | 'blank' | 'climbing';

/** Was abgerechnet wird; Gruppentermine rechnen mit den Sätzen der Touren. */
export type ClaimEventKind = 'tour' | 'course' | 'session' | 'climbing';

export const CLAIM_KIND_LABELS: Record<ClaimEventKind, string> = {
  tour: 'Tour',
  course: 'Kurs',
  session: 'Gruppentermin',
  climbing: 'Kletterschule',
};

/** Das URL-Segment der API zur Art der Abrechnung. */
export function claimApiKind(kind: ClaimEventKind): ClaimKind {
  return { tour: 'tours', course: 'instructions', session: 'sessions', climbing: 'climbing' }[kind] as ClaimKind;
}

/** Ein Posten der Preisliste der Kletterschule (Django-Admin "Preislisten Kletterschule"). */
export interface ClimbingPriceItem {
  label: string;
  amount: string;
  /** je Kurs (ankreuzen), je Stunde oder je Tag. */
  unit: 'flat' | 'hour' | 'day';
  requirement: string;
}

export interface ClimbingPrices {
  name: string;
  items: ClimbingPriceItem[];
}

/** Ein angekreuzter bzw. ausgefüllter Posten; die Kurse zum Ankreuzen haben Anzahl 1. */
export interface ClaimClimbingItem {
  label: string;
  quantity: number;
  note: string;
}

/**
 * Wohin ein Link auf die Veranstaltung führt. Durchgeführte Gruppentermine
 * zeigen Liste und Detail nicht mehr an, daher für sie kein Link.
 */
export function claimEventRoute(kind: ClaimEventKind, id: number | null): unknown[] | null {
  if (id == null || kind === 'session' || kind === 'climbing') {
    return null;
  }
  return [kind === 'tour' ? '/tours' : '/instructions', id];
}

/** Was das Blanko-Formular statt der Veranstaltung abfragt. */
export interface ClaimBlankEvent {
  eventKind: ClaimEventKind;
  eventTitle: string;
  eventReference: string;
  eventPlace: string;
  eventBegin: string | null;
  eventEnd: string | null;
  leaders: number;
  /** Eine frühere eigene Blanko-Abrechnung, die diese korrigiert. */
  replaces: number | null;
}

/** Die eigene eingereichte Fassung: eine Korrektur startet mit ihren Angaben. */
export interface ClaimPreviousVersion {
  id: number;
  version: number;
  stage: ClaimStage;
  confirmed: string;
  /** Schon ausgezahlt: die Geschäftsstelle bekommt die Korrektur mit einem Hinweis darauf. */
  paid: boolean;
  /** Die eingereichten Angaben, wie das Backend sie gespeichert hat (Beträge als Strings). */
  data: Record<string, unknown>;
}

/** Eine eingereichte Blanko-Abrechnung, die eine Korrektur ersetzen kann. */
export interface ClaimReplaceable extends ClaimPreviousVersion {
  title: string;
  reference: string;
  total: string;
  receipts: ClaimReceipt[];
}

export type Bahncard = 'none' | 'bc25' | 'bc50';

export interface ClaimTrainer {
  id: number;
  name: string;
  /** Kategorie I–IV (1–4) aus der höchsten Qualifikation. */
  level: number;
  phone: string;
  memberId: string;
  qualification: string;
}

export interface ClaimDay {
  date: string;
  hours: number;
  kind: 'day' | 'preliminary';
  /** Keine verwertbaren Zeiten im WebTool: 8 Stunden angenommen. */
  estimated?: boolean;
}

export interface ClaimNight {
  /** Betrag laut Beleg; leer heißt Pauschale. */
  receipt: number | null;
}

export interface ClaimExpense {
  label: string;
  amount: number | null;
}

/** Was der Dialog an das Backend schickt — die korrigierten Angaben. */
export interface ClaimInput extends Partial<ClaimBlankEvent> {
  trainerId: number | null;
  name: string;
  address: string;
  phone: string;
  memberId: string;
  qualification: string;
  country: string;
  iban: string;
  bank: string;
  level: number;
  days: ClaimDay[];
  nights: ClaimNight[];
  carKm: number;
  bikeKm: number;
  passengerKm: number;
  publicTransport: number | null;
  bahncard: Bahncard;
  travelFrom: string;
  travelTo: string;
  expenses: ClaimExpense[];
  participants: number | null;
  invoiceDate: string | null;
  note: string;
  /** Ids der hochgeladenen Belege (server/receipts.py), in der Reihenfolge im PDF. */
  receipts?: number[];
  /** Kletterschule: die gewählten Posten der Preisliste. */
  items?: ClaimClimbingItem[];
}

/** Ein hochgeladener Beleg: Foto oder PDF, als Graustufenseiten gespeichert. */
export interface ClaimReceipt {
  id: number;
  label: string;
  filename: string;
  pages: number;
  /** Geschätzte Größe im PDF bei bester Qualität, in Byte. */
  size: number;
  /** Vorschaubild als data:-URL. */
  thumb: string;
}

/** Höchstgröße des fertigen PDFs (Abrechnung und Belege) und was die Abrechnung selbst braucht. */
export const RECEIPT_LIMIT = 300_000;
export const CLAIM_PDF_ESTIMATE = 40_000;
/** Wie weit das Backend die Belege höchstens verkleinert (bis etwa 100 dpi, geringere Qualität). */
export const RECEIPT_SHRINK = 0.4;

export interface ClaimRates {
  tour: { short: string; long: string };
  /** Je Kategorie: Stundensatz bis 3 Std., Pauschale bis 6 Std., Pauschale ab 6 Std. */
  course: Record<string, [string, string, string]>;
  levels: Record<string, string>;
  preliminary: string;
  nightFlat: string;
  nightMax: string;
  kmCar: string;
  kmBike: string;
  kmPassenger: string;
  /** Faktor auf den Fahrpreis, z. B. "1.050". */
  bahncard25?: string;
  bahncard50?: string;
  leitfaden: string;
}

/** Vorbelegung aus den Daten der Veranstaltung (GET …/claim/). */
export interface ClaimDefaults {
  kind: ClaimEventKind;
  reference: string;
  title: string;
  date: string;
  place: string;
  begin: string;
  end: string;
  leaders: number;
  trainers: ClaimTrainer[];
  trainerId: number | null;
  name: string;
  phone: string;
  memberId: string;
  qualification: string;
  level: number;
  days: (Omit<ClaimDay, 'hours'> & { hours: string })[];
  nights: ClaimNight[];
  carKm: number;
  shuttle: boolean;
  participants: number | null;
  invoiceDate: string;
  rates: ClaimRates;
  /** Blanko-Formular: die Veranstaltung steht nicht im WebTool. */
  blank?: boolean;
  /** Kletterschule: Honorar nach der Preisliste statt Tagen, Nächten und Fahrten. */
  climbing?: boolean;
  prices?: ClimbingPrices;
  replaceable?: ClaimReplaceable[];
  /** Belege der eigenen eingereichten Fassung: eine Korrektur übernimmt sie. */
  receipts?: ClaimReceipt[];
  /** Die eigene eingereichte Fassung dieser Veranstaltung, sonst null. */
  previous?: ClaimPreviousVersion | null;
}

/** Eine Zeile wie im Formular: Kategorie, Satz, Anzahl, Betrag. */
export interface ClaimRow {
  label: string;
  rate: string;
  quantity: string;
  amount: string;
}

/** Die berechnete Abrechnung (POST …/claim/ als JSON). */
export interface ClaimResult {
  /** Betrag je Tag bzw. Nacht, in der Reihenfolge der Eingabe. */
  dayAmounts: string[];
  nightAmounts: string[];
  compensation: ClaimRow[];
  travel: ClaimRow[];
  expenses: ClaimRow[];
  subtotals: { compensation: string; travel: string; expenses: string };
  total: string;
  /** Der Stand der Sätze vom Tag der Veranstaltung (Django-Admin "Abrechnungssätze"). */
  rates?: ClaimRates;
  /** Kletterschule: die Preisliste vom Tag des Kurses. */
  prices?: ClimbingPrices;
}

/** Die Eingaben aus der Vorbelegung. */
export function inputFromDefaults(defaults: ClaimDefaults): ClaimInput {
  const input: ClaimInput = {
    trainerId: defaults.trainerId,
    name: defaults.name,
    address: '',
    phone: defaults.phone,
    memberId: defaults.memberId,
    qualification: defaults.qualification,
    country: '',
    iban: '',
    bank: '',
    level: defaults.level,
    days: defaults.days.map((day) => ({ ...day, hours: Number(day.hours) })),
    nights: defaults.nights.map((night) => ({ ...night })),
    carKm: defaults.carKm,
    bikeKm: 0,
    passengerKm: 0,
    publicTransport: null,
    bahncard: 'none',
    travelFrom: '',
    travelTo: defaults.place,
    expenses: [],
    participants: defaults.participants,
    invoiceDate: defaults.invoiceDate,
    note: '',
    ...(defaults.blank
      ? {
          eventKind: (defaults.climbing ? 'climbing' : 'tour') as ClaimEventKind,
          eventTitle: '',
          eventReference: '',
          eventPlace: '',
          eventBegin: defaults.invoiceDate,
          eventEnd: null,
          leaders: 1,
          replaces: null,
          ...(defaults.climbing ? { items: [] } : {}),
        }
      : {}),
  };
  // Schon eingereicht: der Dialog startet mit den eingereichten Angaben.
  return defaults.previous ? inputFromSubmitted(input, defaults.previous.data) : input;
}

/**
 * Die eingereichten Angaben über die Eingaben legen: eine Korrektur ändert nur,
 * was nicht stimmte. Das Rechnungsdatum bleibt das von heute.
 */
export function inputFromSubmitted(base: ClaimInput, data: Record<string, unknown>): ClaimInput {
  const d = data as Record<string, any>;
  const text = (key: keyof ClaimInput): string => (typeof d[key] === 'string' ? d[key] : ((base[key] as string) ?? ''));
  const amount = (value: unknown): number | null => (value == null || value === '' ? null : Number(value));
  const km = (key: 'carKm' | 'bikeKm' | 'passengerKm'): number => Number(d[key] ?? base[key] ?? 0);
  const input: ClaimInput = {
    ...base,
    trainerId: d['trainerId'] ?? base.trainerId,
    name: text('name'),
    address: text('address'),
    phone: text('phone'),
    memberId: text('memberId'),
    qualification: text('qualification'),
    country: text('country'),
    iban: text('iban'),
    bank: text('bank'),
    level: Number(d['level'] ?? base.level),
    days: Array.isArray(d['days'])
      ? d['days'].map((day: any) => ({ date: day.date, hours: Number(day.hours), kind: day.kind ?? 'day' }))
      : base.days,
    nights: Array.isArray(d['nights']) ? d['nights'].map((night: any) => ({ receipt: amount(night.receipt) })) : base.nights,
    carKm: km('carKm'),
    bikeKm: km('bikeKm'),
    passengerKm: km('passengerKm'),
    publicTransport: amount(d['publicTransport']),
    bahncard: d['bahncard'] ?? 'none',
    travelFrom: text('travelFrom'),
    travelTo: text('travelTo'),
    expenses: Array.isArray(d['expenses'])
      ? d['expenses'].map((e: any) => ({ label: e.label ?? '', amount: amount(e.amount) }))
      : base.expenses,
    participants: d['participants'] ?? base.participants,
    note: text('note'),
  };
  if (base.eventKind !== undefined) {
    Object.assign(input, {
      eventKind: d['eventKind'] ?? base.eventKind,
      eventTitle: text('eventTitle'),
      eventReference: text('eventReference'),
      eventPlace: text('eventPlace'),
      eventBegin: d['eventBegin'] ?? base.eventBegin,
      eventEnd: d['eventEnd'] ?? null,
      leaders: Number(d['leaders'] ?? base.leaders ?? 1),
    });
  }
  if (base.items !== undefined) {
    input.items = Array.isArray(d['items'])
      ? d['items'].map((i: any) => ({ label: i.label ?? '', quantity: Number(i.quantity ?? 0), note: i.note ?? '' }))
      : base.items;
  }
  return input;
}

/** Noch abzurechnen: eine eigene durchgeführte oder verschobene Tour bzw. ein Kurs. */
export interface ClaimPendingEvent {
  id: number;
  kind: ClaimEventKind;
  reference: string;
  title: string;
  startDate: string;
  stateName: string;
}

/** Die Karte "Meine Abrechnungen" auf dem Dashboard (GET /api/frontend/claims/mine/). */
export interface MyClaims {
  pending: ClaimPendingEvent[];
  /** Eingereicht und noch nicht ausgezahlt, die neueste Fassung je Vorgang. */
  submitted: ClaimSubmission[];
  /** Ausgezahlt, die zuletzt ausgezahlten zuerst (höchstens 50). */
  paid?: ClaimSubmission[];
}

/** Antwort auf das Einreichen: der Code ist unterwegs (POST …/claim/submit/). */
export interface ClaimCodeSent {
  /** Die wartende Einreichung, mit dem Code zu bestätigen. */
  id: number;
  /** Die hinterlegte Adresse, maskiert (j***@dav-kempten.de). */
  email: string;
  minutes: number;
}

/** Eine eingereichte Abrechnung (`/api/frontend/claims/`). */
export interface ClaimSubmission {
  id: number;
  kind: ClaimEventKind;
  blank: boolean;
  eventId: number | null;
  reference: string;
  title: string;
  trainerId: number | null;
  trainerName: string;
  version: number;
  status: 'submitted' | 'superseded';
  total: string;
  confirmed: string;
  sha256: string;
  approved: string | null;
  approvedBy: string;
  paid: string | null;
  paidBy: string;
  /** Bearbeitungsstand der Geschäftsstelle (server/claim_office.py). */
  stage: ClaimStage;
  /** Die offene Rückfrage an den Trainer, sonst leer. */
  query: string;
  handlerName: string;
  /** Nur in der Antwort aufs Bestätigen: ob die Mails hinausgingen. */
  mailed?: boolean;
}

export interface ClaimSubmissionFilter {
  tour?: number;
  instruction?: number;
  session?: number;
  /** Nur Blanko-Formulare (ohne Kletterschule). */
  blank?: boolean;
  /** Nur die Kletterschule. */
  climbing?: boolean;
  /** Eingereicht und noch nicht ausgezahlt. */
  open?: boolean;
  /** Nur die eigenen, auch für die Geschäftsstelle. */
  mine?: boolean;
}

/** Wie weit eine eingereichte Fassung ist, in einem Wort. */
export function submissionStatus(submission: ClaimSubmission): string {
  const state = CLAIM_STAGES[submission.stage]?.label.toLowerCase() ?? 'eingereicht';
  return submission.status === 'superseded' ? `ersetzt (${state})` : state;
}

/** Bearbeitungsstand eines Vorgangs, in der Reihenfolge des Ablaufs. */
export type ClaimStage = 'submitted' | 'working' | 'query' | 'approved' | 'paid';

export const CLAIM_STAGES: Record<ClaimStage, { label: string; severity: 'info' | 'warn' | 'success' | 'secondary' | 'contrast' }> = {
  submitted: { label: 'Eingereicht', severity: 'info' },
  working: { label: 'In Bearbeitung', severity: 'secondary' },
  query: { label: 'Rückfrage', severity: 'warn' },
  approved: { label: 'Geprüft', severity: 'success' },
  paid: { label: 'Ausgezahlt', severity: 'contrast' },
};

/** Noch nicht ausgezahlt: was die Geschäftsstelle standardmäßig sieht. */
export const OPEN_STAGES: ClaimStage[] = ['submitted', 'working', 'query', 'approved'];

/** Eine Zeile im Reiter "Abrechnungen": die neueste Fassung eines Vorgangs. */
export interface ClaimProcess {
  id: number;
  kind: ClaimEventKind;
  blank: boolean;
  eventId: number | null;
  reference: string;
  title: string;
  eventDate: string | null;
  /** Saison (Programmjahr Dez.–Nov.) der Veranstaltung. */
  season: number | null;
  trainerId: number | null;
  trainerName: string;
  memberId: string;
  version: number;
  total: string;
  confirmed: string;
  stage: ClaimStage;
  handlerId: number | null;
  handlerName: string;
  query: string;
  approved: string | null;
  approvedBy: string;
  paid: string | null;
  paidBy: string;
}

export type ClaimAction =
  | 'take'
  | 'release'
  | 'query'
  | 'unquery'
  | 'approve'
  | 'unapprove'
  | 'pay'
  | 'unpay'
  | 'note';

export interface ClaimHistoryEvent {
  id: number;
  action: ClaimAction | 'submitted';
  label: string;
  user: string;
  created: string;
  text: string;
  /** Interne Notiz: der Trainer sieht sie nie. */
  internal: boolean;
  version: number;
}

export interface ClaimHistory {
  versions: { id: number; version: number; status: 'submitted' | 'superseded'; total: string; confirmed: string; stage: ClaimStage }[];
  events: ClaimHistoryEvent[];
}

export interface ClaimBulkResult {
  paid: number[];
  skipped: { id: number; reference: string; reason: string }[];
}
