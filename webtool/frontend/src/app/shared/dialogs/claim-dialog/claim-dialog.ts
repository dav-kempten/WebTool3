import { Component, DestroyRef, computed, effect, inject, input, model, signal, untracked } from '@angular/core';
import { takeUntilDestroyed, toObservable } from '@angular/core/rxjs-interop';
import { DatePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { catchError, debounceTime, filter, of, switchMap } from 'rxjs';

import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { DialogModule } from 'primeng/dialog';
import { InputNumberModule } from 'primeng/inputnumber';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TextareaModule } from 'primeng/textarea';
import { TooltipModule } from 'primeng/tooltip';
import { ResponsiveTooltip } from '../../directives/responsive-tooltip';

import { AuthService } from '../../../core/services/auth.service';
import { ClaimService, claimError } from '../../../core/services/claim.service';
import {
  ClaimClimbingItem,
  ClaimCodeSent,
  ClaimDay,
  ClaimDefaults,
  ClaimEmission,
  ClaimExpense,
  EmissionNumber,
  ClaimInput,
  ClaimKind,
  ClaimPreviousVersion,
  ClaimReceipt,
  ClaimResult,
  ClaimSubmission,
  ClimbingPriceItem,
  CLAIM_PDF_ESTIMATE,
  RECEIPT_LIMIT,
  RECEIPT_MAX_COUNT,
  RECEIPT_MAX_MB,
  RECEIPT_MAX_PDF_PAGES,
  RECEIPT_SHRINK,
  CLAIM_STAGES,
  emissionForServer,
  emissionFrom,
  emissionKm,
  emissionProblems,
  inputFromDefaults,
  mealShares,
  inputFromSubmitted,
  submissionStatus,
} from '../../../models/claim';
import { formatIban, isValidIban } from '../../util/iban';

/**
 * Abrechnung einer Tour oder eines Kurses, im Aufbau des Formulars der
 * Sektion. Der Dialog übernimmt die Daten der Veranstaltung, lässt sie
 * korrigieren (Stunden, km, Übernachtungen, Belege …), zeigt laufend die
 * Berechnung nach dem Abrechnungsleitfaden und reicht die Abrechnung ein:
 * bestätigt mit einem Code an die hinterlegte E-Mail-Adresse
 * (server/submissions.py). Gespeichert wird
 * erst beim Einreichen; das PDF kommt dann per Mail. Direkt als PDF erstellt
 * es nur die Geschäftsstelle, für andere.
 */
@Component({
  selector: 'avk-claim-dialog',
  standalone: true,
  imports: [
    DatePipe,
    FormsModule,
    ButtonModule,
    CheckboxModule,
    DialogModule,
    InputNumberModule,
    InputTextModule,
    MessageModule,
    SelectModule,
    TextareaModule,
    TooltipModule,
    ResponsiveTooltip,
  ],
  templateUrl: './claim-dialog.html',
  styleUrl: './claim-dialog.scss',
})
export class ClaimDialog {
  private claims = inject(ClaimService);
  private auth = inject(AuthService);
  private destroyRef = inject(DestroyRef);

  readonly kind = input.required<ClaimKind>();
  readonly eventId = input.required<number>();
  readonly visible = model(false);
  /** Blanko-Formular: gleich die Korrektur dieser eingereichten Abrechnung öffnen. */
  readonly correct = input<number | null>(null);

  readonly defaults = signal<ClaimDefaults | null>(null);
  readonly claim = signal<ClaimInput | null>(null);
  readonly result = signal<ClaimResult | null>(null);
  readonly loadError = signal(false);
  readonly downloading = signal(false);

  /** Bereits eingereichte Fassungen dieser Veranstaltung (eigene; die Geschäftsstelle sieht alle). */
  readonly submissions = signal<ClaimSubmission[]>([]);
  /** Die Geschäftsstelle sieht die Rückfragen aller Trainer, dann mit Namen. */
  readonly isOfficeUser = this.auth.isOfficeOrAbove;
  /** Offene Rückfragen der Geschäftsstelle an den neuesten Fassungen: oben im Dialog. */
  readonly openQueries = computed(() =>
    this.submissions().filter((s) => s.status === 'submitted' && s.stage === 'query' && s.query),
  );
  readonly submitStep = signal<SubmitStep>('idle');
  readonly assured = signal(false);
  readonly code = signal('');
  readonly codeSent = signal<ClaimCodeSent | null>(null);
  readonly submitted = signal<ClaimSubmission | null>(null);
  readonly submitError = signal('');

  /**
   * Einreichen kann jeder nur seine eigene Abrechnung -- der Code geht an die
   * eigene Adresse. Die Geschäftsstelle erstellt für andere nur das PDF.
   */
  readonly codeReady = computed(() => this.code().replace(/\s/g, '').length === 6);

  readonly canSubmit = computed(() => {
    const trainerId = this.claim()?.trainerId;
    return trainerId != null && trainerId === this.auth.permission().guideId;
  });

  /**
   * Blanko-Formular: keine Veranstaltung im WebTool, Art und Zeitraum trägt man
   * selbst ein. Die Kletterschule ist ein Blanko-Formular mit Preisliste.
   */
  readonly isBlank = computed(() => this.kind() === 'blank' || this.kind() === 'climbing');
  /** Kletterschule: Honorar je Kurs nach der Preisliste statt Tagen, Nächten und Fahrten. */
  readonly isClimbing = computed(() => this.kind() === 'climbing');
  readonly title = computed(() => (this.isClimbing() ? 'Abrechnung Kletterschule' : 'Abrechnung'));
  /** Die Posten der Preisliste vom Tag des Kurses, mit dem, was eingetragen ist. */
  readonly climbingRows = computed(() => {
    const items = this.claim()?.items ?? [];
    return (this.defaults()?.prices?.items ?? []).map((price) => ({
      price,
      entry: items.find((i) => i.label === price.label) ?? null,
    }));
  });
  /** Eingetragene Posten, die es in der Preisliste vom Tag des Kurses nicht (mehr) gibt. */
  readonly unknownItems = computed(() => {
    const labels = new Set((this.defaults()?.prices?.items ?? []).map((p) => p.label));
    return (this.claim()?.items ?? []).filter((i) => i.quantity > 0 && !labels.has(i.label)).map((i) => i.label);
  });
  /** Die Voraussetzungen als Fußnoten, wie im Formular: *, ** … */
  readonly requirementMarks = computed(() => {
    const marks = new Map<string, string>();
    for (const item of this.defaults()?.prices?.items ?? []) {
      if (item.requirement && !marks.has(item.requirement)) {
        marks.set(item.requirement, '*'.repeat(marks.size + 1));
      }
    }
    return marks;
  });
  readonly isCourse = computed(() =>
    this.isBlank() ? this.claim()?.eventKind === 'course' : this.defaults()?.kind === 'course',
  );
  /** Ohne Veranstaltung und Beginn lässt sich ein Blanko-Formular nicht einreichen (als PDF schon). */
  readonly blankIncomplete = computed(() => {
    const claim = this.claim();
    if (this.isClimbing()) {
      return !claim?.eventBegin || !(claim?.items ?? []).some((i) => i.quantity > 0);
    }
    return this.isBlank() && (!claim?.eventTitle?.trim() || !claim?.eventBegin);
  });
  readonly eventKinds = [
    { value: 'tour', label: 'Tour' },
    { value: 'course', label: 'Kurs' },
    { value: 'session', label: 'Gruppentermin' },
  ];
  /** Gruppentermine rechnen mit den Sätzen der Touren. */
  readonly isSession = computed(() =>
    this.isBlank() ? this.claim()?.eventKind === 'session' : this.defaults()?.kind === 'session',
  );
  readonly kindText = computed(() =>
    this.isCourse() ? 'Kurs' : this.isSession() ? 'Gruppentermin (Sätze wie Tourenbetrieb)' : 'Tourenbetrieb',
  );
  /** Frühere eigene Blanko-Abrechnungen, die eine Korrektur ersetzen kann. */
  readonly replaceOptions = computed(() => [
    { value: null, label: 'Neue Abrechnung' },
    ...(this.defaults()?.replaceable ?? []).map((r) => ({
      value: r.id,
      label: `Korrektur von: ${r.reference ? r.reference + ' ' : ''}${r.title} (Fassung ${r.version})`,
    })),
  ]);
  /**
   * Die eigene eingereichte Fassung, die eine Korrektur ersetzt: bei Tour und
   * Kurs aus der Vorbelegung, beim Blanko-Formular die gewählte.
   */
  readonly previousVersion = computed<ClaimPreviousVersion | null>(() => {
    if (this.isBlank()) {
      const replaces = this.claim()?.replaces;
      return this.defaults()?.replaceable?.find((r) => r.id === replaces) ?? null;
    }
    return this.defaults()?.previous ?? null;
  });
  /** Eine Korrektur: nur, wenn die gewählte Person man selbst ist. */
  readonly isCorrection = computed(() => this.canSubmit() && this.previousVersion() !== null);

  stageLabel(version: ClaimPreviousVersion): string {
    return CLAIM_STAGES[version.stage]?.label ?? 'Eingereicht';
  }

  /** Blanko: Die gewählte frühere Abrechnung bringt ihre Angaben und Belege mit. */
  chooseReplaces(id: number | null): void {
    const replaced = this.defaults()?.replaceable?.find((r) => r.id === id);
    this.update((c) => {
      if (replaced) {
        Object.assign(c, inputFromSubmitted(c, replaced.data));
        if (replaced.emission && c.emission) {
          c.emission = emissionFrom(replaced.emission);
        }
      }
      c.replaces = id;
    });
    if (replaced) {
      this.receipts.set(replaced.receipts ?? []);
      this.acceptIfValid(!!replaced.emission);
    }
  }

  /** Die Geschäftsstelle rechnet für jede Person der Leitung ab, Trainer nur für sich. */
  readonly canChooseTrainer = computed(
    () => this.auth.isOfficeOrAbove() && (this.defaults()?.trainers.length ?? 0) > 1,
  );
  readonly levelOptions = computed(() =>
    Object.entries(this.defaults()?.rates.levels ?? {}).map(([level, name]) => ({
      value: Number(level),
      label: name,
    })),
  );
  readonly dayKinds = [
    { value: 'day', label: 'Kurstag' },
    { value: 'preliminary', label: 'Vorbespr.' },
  ];
  /** Der Zuschlag kommt aus dem Stand der Sätze (Django-Admin "Abrechnungssätze"). */
  readonly bahncards = computed(() => {
    const rates = this.defaults()?.rates;
    const percent = (factor: string | undefined, fallback: number) =>
      Math.round(Number(factor ?? fallback) * 100);
    return [
      { value: 'none', label: 'ohne BahnCard' },
      { value: 'bc25', label: `BahnCard 25 (× ${percent(rates?.bahncard25, 1.05)} %)` },
      { value: 'bc50', label: `BahnCard 50 (× ${percent(rates?.bahncard50, 1.1)} %)` },
    ];
  });
  /** Die Kategorie, die aus der Qualifikation der gewählten Person folgt. */
  readonly suggestedLevel = computed(() => {
    const claim = this.claim();
    return this.defaults()?.trainers.find((t) => t.id === claim?.trainerId)?.level ?? null;
  });
  readonly hasEstimatedDays = computed(() => this.claim()?.days.some((d) => d.estimated) ?? false);
  /** Eine Nacht über der Pauschale: dafür muss der Beleg unbedingt mit eingereicht werden. */
  readonly nightNeedsReceipt = computed(() => {
    const flat = Number(this.defaults()?.rates.nightFlat ?? 25);
    return this.claim()?.nights.some((n) => n.receipt != null && n.receipt > flat) ?? false;
  });
  /** Eingetragen, aber falsch (Länge oder Prüfziffer). */
  readonly ibanInvalid = computed(() => {
    const iban = this.claim()?.iban ?? '';
    return iban.trim() !== '' && !isValidIban(iban);
  });
  /** Die IBAN ist Pflicht: ohne sie kein PDF und kein Einreichen (die Vorschau rechnet auch ohne). */
  readonly ibanMissing = computed(() => !(this.claim()?.iban ?? '').trim());
  readonly ibanOk = computed(() => !this.ibanInvalid() && !this.ibanMissing());

  // --- Emissionsbilanz (server/emissions.py) ---

  /** Die Bilanz ist Pflicht, außer bei der Kletterschule (dann fehlt sie in der Vorbelegung). */
  readonly emission = computed(() => (this.isClimbing() ? null : (this.claim()?.emission ?? null)));
  readonly emissionProblems = computed(() => {
    const emission = this.emission();
    return emission ? emissionProblems(emission) : [];
  });
  readonly emissionIncomplete = computed(() => this.emissionProblems().length > 0);
  /**
   * Erst die Emissionsbilanz, dann die Abrechnung: Wer selbst einreicht, muss
   * die Bilanz übernehmen, bevor sich der Rest des Formulars öffnet. Die
   * Geschäftsstelle, die für andere nur das PDF erstellt, bleibt davon frei.
   */
  readonly emissionAccepted = signal(false);
  readonly claimLocked = computed(() => !!this.emission() && this.canSubmit() && !this.emissionAccepted());
  readonly emissionSummary = computed(() => {
    const e = this.emission();
    if (!e) {
      return '';
    }
    const travel = TRAVEL_ROWS.filter((row) => (e[row.km] ?? 0) > 0).map(
      (row) => `${row.count && e[row.count] ? e[row.count] + ' ' : ''}${row.label} ${e[row.km]} km`,
    );
    const shares = this.mealShares();
    return [
      `${e.persons} Personen`,
      e.place,
      `Anreise ${emissionKm(e)} km (${travel.join(', ')})`,
      e.nights ? `${e.nights} Übernachtungen${e.alpineHut ? ' auf einer Alpenvereinshütte' : ''}` : 'keine Übernachtung',
      shares ? `${shares.total} Mahlzeiten` : 'keine gekauften Mahlzeiten',
    ].join(' · ');
  });

  /** Übernehmen: leere Felder werden zu 0, dann öffnet sich die Abrechnung. */
  acceptEmission(): void {
    if (this.emissionIncomplete()) {
      return;
    }
    this.update((c) => {
      if (c.emission) {
        c.emission = emissionForServer(c.emission);
      }
    });
    this.emissionAccepted.set(true);
  }

  /** Wieder ändern: bis zur erneuten Übernahme ist die Abrechnung gesperrt. */
  editEmission(): void {
    this.emissionAccepted.set(false);
    this.invalidateCode();
  }

  /** Schon eingereicht und von einem selbst: Die Bilanz gilt als übernommen, wenn sie passt. */
  private acceptIfValid(own: boolean): void {
    const emission = this.claim()?.emission;
    this.emissionAccepted.set(own && !!emission && emissionProblems(emission).length === 0);
  }
  readonly mealShares = computed(() => {
    const emission = this.emission();
    return emission ? mealShares(emission) : null;
  });

  /** Die Anreise als Tabelle: je Verkehrsmittel Anzahl und Kilometer nebeneinander. */
  readonly travelRows = TRAVEL_ROWS;

  /** Anzahl ohne Kilometer oder umgekehrt: die Zeile wird markiert. */
  pairBroken(emission: ClaimEmission, row: TravelRow): boolean {
    return !!row.count && !!emission[row.count] !== !!emission[row.km];
  }

  setEmissionValue(key: EmissionNumber, value: number | null): void {
    this.setEmission({ [key]: value });
  }

  setEmission(change: Partial<ClaimEmission>): void {
    this.update((c) => {
      if (c.emission) {
        Object.assign(c.emission, change);
        if (!c.emission.nights) {
          c.emission.alpineHut = false;
        }
      }
    });
  }

  percent(value: number): string {
    return value.toLocaleString('de-DE', { maximumFractionDigits: 2 });
  }

  // --- Belege (server/receipts.py) ---

  readonly receipts = signal<ClaimReceipt[]>([]);
  /** Wie viele Dateien gerade hochgehen. */
  readonly uploading = signal(0);
  readonly receiptError = signal('');
  /** Positionen, die nur mit Beleg gelten: Nacht über der Pauschale, Bahn/ÖPNV, Sonstiges. */
  readonly needsReceipt = computed(() => {
    const claim = this.claim();
    return (
      this.nightNeedsReceipt() ||
      !!claim?.publicTransport ||
      (claim?.expenses.some((e) => !!e.amount) ?? false)
    );
  });
  /** Ohne Beleg geht dann das Einreichen nicht. */
  readonly receiptsMissing = computed(() => this.needsReceipt() && this.receipts().length === 0);
  /**
   * Platz im PDF (höchstens 300 kB): die Abrechnung plus die Belege in bester
   * Qualität. Darüber verkleinert das Backend die Belege, bis etwa 100 dpi.
   */
  /** Was das Hochladen annimmt, für den Hinweis unter dem Knopf. */
  readonly receiptRules = { maxMb: RECEIPT_MAX_MB, pdfPages: RECEIPT_MAX_PDF_PAGES, count: RECEIPT_MAX_COUNT };

  readonly receiptSpace = computed(() => {
    const used = CLAIM_PDF_ESTIMATE + this.receipts().reduce((sum, r) => sum + r.size, 0);
    const shrunk = CLAIM_PDF_ESTIMATE + (used - CLAIM_PDF_ESTIMATE) * RECEIPT_SHRINK;
    const state: 'ok' | 'shrink' | 'full' = used <= RECEIPT_LIMIT ? 'ok' : shrunk <= RECEIPT_LIMIT ? 'shrink' : 'full';
    return {
      kb: Math.round(used / 1000),
      limitKb: RECEIPT_LIMIT / 1000,
      percent: Math.min(100, Math.round((used / RECEIPT_LIMIT) * 100)),
      state,
    };
  });

  constructor() {
    // Bei jedem Öffnen frisch aus den Daten der Veranstaltung vorbelegen.
    effect(() => {
      if (this.visible()) {
        // Ohne Abhängigkeiten: load() liest und schreibt Vorbelegung und Eingaben.
        untracked(() => this.load());
      }
    });

    // Vorschau: kurz nach jeder Änderung neu rechnen lassen. Mit ungültiger
    // IBAN würde das Backend die Rechnung ablehnen, sie geht daher ohne IBAN.
    toObservable(this.claim)
      .pipe(
        filter((claim): claim is ClaimInput => claim !== null),
        debounceTime(300),
        switchMap((claim) =>
          this.claims
            .preview(this.kind(), this.eventId(), { ...clean(claim), iban: '' })
            .pipe(catchError(() => of(null))),
        ),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((result) => {
        this.result.set(result);
        // Die Sätze richten sich nach dem Tag der Veranstaltung; ändert der sich
        // (Blanko, andere Tage), zeigt der Dialog den passenden Stand an.
        const rates = result?.rates;
        if (rates && JSON.stringify(rates) !== JSON.stringify(this.defaults()?.rates)) {
          this.defaults.update((d) => (d ? { ...d, rates } : d));
        }
        // Kletterschule: ebenso die Preisliste vom Tag des Kurses.
        const prices = result?.prices;
        if (prices && JSON.stringify(prices) !== JSON.stringify(this.defaults()?.prices)) {
          this.defaults.update((d) => (d ? { ...d, prices } : d));
        }
      });
  }

  private load(): void {
    this.defaults.set(null);
    this.resetSubmit();
    this.submitted.set(null);
    this.loadSubmissions();
    this.claim.set(null);
    this.result.set(null);
    this.loadError.set(false);
    this.claims.defaults(this.kind(), this.eventId()).subscribe({
      next: (defaults) => {
        this.defaults.set(defaults);
        this.claim.set(inputFromDefaults(defaults));
        this.receipts.set(defaults.receipts ?? []);
        this.acceptIfValid(!!defaults.previous && !defaults.emissionFrom);
        const correct = this.correct();
        if (this.isBlank() && correct != null && defaults.replaceable?.some((r) => r.id === correct)) {
          this.chooseReplaces(correct);
        }
      },
      error: () => this.loadError.set(true),
    });
  }

  /** Ändert die Eingaben unveränderlich, damit Vorschau und Anzeige folgen. */
  update(change: (claim: ClaimInput) => void): void {
    const current = this.claim();
    if (!current) {
      return;
    }
    const next = structuredClone(current);
    change(next);
    this.claim.set(next);
    this.invalidateCode();
  }

  /** Der Code gehört zu den Angaben, mit denen er angefordert wurde. */
  private invalidateCode(): void {
    if (this.submitStep() === 'code') {
      this.resetSubmit();
      this.submitError.set('Die Angaben haben sich geändert. Bitte einen neuen Code anfordern.');
    }
  }

  patch(change: Partial<ClaimInput>): void {
    this.update((c) => Object.assign(c, change));
  }

  chooseTrainer(id: number): void {
    const trainer = this.defaults()?.trainers.find((t) => t.id === id);
    this.update((c) => {
      c.trainerId = id;
      c.name = trainer?.name ?? '';
      c.phone = trainer?.phone ?? '';
      c.memberId = trainer?.memberId ?? '';
      c.qualification = trainer?.qualification ?? '';
      c.level = trainer?.level ?? c.level;
    });
  }

  /** Schon beim Tippen in Vierergruppen: "DE02 1203 0000 …". */
  setIban(value: string): void {
    this.patch({ iban: formatIban(value ?? '') });
  }

  /** Beim Verlassen des Felds in Vierergruppen bringen, wenn sie stimmt. */
  tidyIban(): void {
    const iban = this.claim()?.iban ?? '';
    if (isValidIban(iban)) {
      this.patch({ iban: formatIban(iban) });
    }
  }

  setDay(index: number, patch: Partial<ClaimDay>): void {
    // Wer die Stunden anfasst, hat sie geprüft: der Hinweis "geschätzt" entfällt.
    this.update((c) => Object.assign(c.days[index], patch, 'hours' in patch ? { estimated: false } : {}));
  }

  addDay(): void {
    this.update((c) => {
      const last = c.days.at(-1)?.date ?? c.invoiceDate ?? new Date().toISOString().slice(0, 10);
      c.days.push({ date: last, hours: 8, kind: 'day' });
    });
  }

  removeDay(index: number): void {
    this.update((c) => c.days.splice(index, 1));
  }

  setNight(index: number, receipt: number | null): void {
    this.update((c) => (c.nights[index].receipt = receipt));
  }

  addNight(): void {
    this.update((c) => c.nights.push({ receipt: null }));
  }

  removeNight(index: number): void {
    this.update((c) => c.nights.splice(index, 1));
  }

  setExpense(index: number, patch: Partial<ClaimExpense>): void {
    this.update((c) => Object.assign(c.expenses[index], patch));
  }

  addExpense(): void {
    this.update((c) => c.expenses.push({ label: '', amount: null }));
  }

  removeExpense(index: number): void {
    this.update((c) => c.expenses.splice(index, 1));
  }

  /** Kletterschule: Anzahl (angekreuzt = 1, sonst Stunden bzw. Tage) eines Postens setzen. */
  setItem(label: string, quantity: number | null, note?: string): void {
    this.update((c) => {
      const items = (c.items ??= []);
      let entry = items.find((i) => i.label === label);
      if (!entry) {
        entry = { label, quantity: 0, note: '' };
        items.push(entry);
      }
      entry.quantity = quantity ?? 0;
      if (note !== undefined) {
        entry.note = note;
      }
      c.items = items.filter((i) => i.quantity > 0 || i.note.trim() !== '');
    });
  }

  setItemNote(entry: { price: ClimbingPriceItem; entry: ClaimClimbingItem | null }, note: string): void {
    this.setItem(entry.price.label, entry.entry?.quantity ?? 0, note ?? '');
  }

  itemAmount(price: ClimbingPriceItem, entry: ClaimClimbingItem | null): string {
    return entry && entry.quantity > 0 ? euro(String(Number(price.amount) * entry.quantity)) : '';
  }

  unitText(price: ClimbingPriceItem): string {
    return price.unit === 'hour' ? '/Std.' : price.unit === 'day' ? '/Tag' : '';
  }

  dayAmount(index: number): string {
    return euro(this.result()?.dayAmounts[index]);
  }

  nightAmount(index: number): string {
    return euro(this.result()?.nightAmounts[index]);
  }

  euro(value: string | undefined): string {
    return euro(value);
  }

  download(): void {
    const claim = this.claim();
    if (!claim || this.downloading() || !this.ibanOk() || !this.isOfficeUser()) {
      return;
    }
    this.downloading.set(true);
    this.claims.download(this.kind(), this.eventId(), this.payload(claim), () => this.downloading.set(false));
  }

  /** Die Angaben samt den Belegen, wie sie PDF und Einreichen brauchen. */
  private payload(claim: ClaimInput): ClaimInput {
    return { ...clean(claim), receipts: this.receipts().map((r) => r.id) };
  }

  // --- Belege ---

  /** Fotos werden schon im Browser verkleinert: schneller hochgeladen, besonders vom Handy. */
  async addReceipts(files: FileList | null, input?: HTMLInputElement): Promise<void> {
    const list = Array.from(files ?? []);
    if (input) {
      input.value = '';
    }
    this.receiptError.set('');
    for (const file of list) {
      if (!/^(image\/(jpeg|png)|application\/pdf)$/.test(file.type) && !/\.(jpe?g|png|pdf)$/i.test(file.name)) {
        this.receiptError.set(`${file.name}: Bitte ein Foto (JPG, PNG) oder ein PDF hochladen.`);
        continue;
      }
      this.uploading.update((n) => n + 1);
      const blob = await shrinkPhoto(file);
      const label = file.name.replace(/\.[^.]+$/, '').slice(0, 80);
      this.claims.uploadReceipt(blob, file.name, label).subscribe({
        next: (receipt) => {
          this.receipts.update((list) => [...list, receipt]);
          this.uploading.update((n) => n - 1);
          this.invalidateCode();
        },
        error: (error: HttpErrorResponse) => {
          this.receiptError.set(`${file.name}: ${claimError(error, 'Der Beleg konnte nicht hochgeladen werden.')}`);
          this.uploading.update((n) => n - 1);
        },
      });
    }
  }

  renameReceipt(receipt: ClaimReceipt, label: string): void {
    label = (label ?? '').trim();
    if (label === receipt.label) {
      return;
    }
    this.receipts.update((list) => list.map((r) => (r.id === receipt.id ? { ...r, label } : r)));
    this.invalidateCode();
    // Eingereichte Belege behalten ihre Beschreibung im Backend; im neuen PDF zählt die hier.
    this.claims.renameReceipt(receipt.id, label).subscribe({ error: () => undefined });
  }

  removeReceipt(receipt: ClaimReceipt): void {
    this.receipts.update((list) => list.filter((r) => r.id !== receipt.id));
    this.invalidateCode();
    this.claims.deleteReceipt(receipt.id).subscribe({ error: () => undefined });
  }

  kb(size: number): string {
    return `${Math.max(1, Math.round(size / 1000))} kB`;
  }

  // --- Einreichen ---

  private loadSubmissions(): void {
    const id = this.eventId();
    const kind = this.kind();
    const filter =
      kind === 'climbing'
        ? { climbing: true }
        : kind === 'blank'
        ? { blank: true }
        : kind === 'tours'
          ? { tour: id }
          : kind === 'sessions'
            ? { session: id }
            : { instruction: id };
    this.claims.submissions(filter).subscribe({
      next: (list) => this.submissions.set(list),
      error: () => this.submissions.set([]),
    });
  }

  private resetSubmit(): void {
    this.submitStep.set('idle');
    this.assured.set(false);
    this.code.set('');
    this.codeSent.set(null);
    this.submitError.set('');
  }

  /** Schritt 1: Code an die hinterlegte Adresse; auch für "Neuen Code". */
  requestCode(): void {
    const claim = this.claim();
    if (
      !claim ||
      !this.canSubmit() ||
      !this.ibanOk() ||
      this.blankIncomplete() ||
      this.emissionIncomplete() ||
      this.claimLocked() ||
      this.receiptsMissing() ||
      this.uploading() > 0 ||
      this.submitStep() === 'requesting'
    ) {
      return;
    }
    if (this.submitStep() === 'idle' && !this.assured()) {
      return;
    }
    this.submitStep.set('requesting');
    this.submitError.set('');
    this.claims.requestCode(this.kind(), this.eventId(), this.payload(claim)).subscribe({
      next: (sent) => {
        this.codeSent.set(sent);
        this.code.set('');
        this.submitStep.set('code');
      },
      error: (error: HttpErrorResponse) => {
        this.submitError.set(claimError(error, 'Der Code konnte nicht angefordert werden.'));
        this.submitStep.set(this.codeSent() ? 'code' : 'idle');
      },
    });
  }

  /** Schritt 2: mit dem Code verbindlich einreichen. */
  confirmCode(): void {
    const sent = this.codeSent();
    const code = this.code().replace(/\s/g, '');
    if (!sent || code.length !== 6 || this.submitStep() !== 'code') {
      return;
    }
    this.submitStep.set('confirming');
    this.submitError.set('');
    this.claims.confirm(sent.id, code).subscribe({
      next: (submission) => {
        this.submitted.set(submission);
        this.submitStep.set('done');
        this.loadSubmissions();
      },
      error: (error: HttpErrorResponse) => {
        this.submitError.set(claimError(error, 'Die Abrechnung konnte nicht eingereicht werden.'));
        this.submitStep.set('code');
      },
    });
  }

  downloadSubmission(submission: ClaimSubmission): void {
    this.claims.downloadSubmission(submission);
  }

  statusText(submission: ClaimSubmission): string {
    return submissionStatus(submission);
  }
}

interface TravelRow {
  label: string;
  hint?: string;
  /** Feld der Anzahl; der Sektionsbus hat keine. */
  count: EmissionNumber | null;
  unit: string;
  km: EmissionNumber;
}

const TRAVEL_ROWS: TravelRow[] = [
  { label: 'Sektionsbus', count: null, unit: '', km: 'busKm' },
  { label: 'PKW Benzin/Diesel', count: 'carsFossil', unit: 'PKW', km: 'kmFossil' },
  { label: 'PKW elektrisch', count: 'carsElectric', unit: 'PKW', km: 'kmElectric' },
  { label: 'Bahn, Bus (ÖPNV)', hint: 'km aller Personen', count: 'publicPersons', unit: 'Pers.', km: 'publicKm' },
  { label: 'Sonstiges', hint: 'z. B. Fahrrad', count: 'otherCount', unit: 'Stück', km: 'otherKm' },
];

type SubmitStep = 'idle' | 'requesting' | 'code' | 'confirming' | 'done';

/** Was das Backend erwartet: ohne Anzeige-Felder, leere Zahlen als null bzw. 0. */
function clean(claim: ClaimInput): ClaimInput {
  return {
    ...claim,
    days: claim.days.map(({ estimated: _, ...day }) => ({ ...day, hours: day.hours ?? 0 })),
    nights: claim.nights.map((night) => ({ receipt: night.receipt ?? null })),
    expenses: claim.expenses.map((expense) => ({ ...expense, amount: expense.amount ?? 0 })),
    carKm: claim.carKm ?? 0,
    bikeKm: claim.bikeKm ?? 0,
    passengerKm: claim.passengerKm ?? 0,
    ...(claim.emission ? { emission: emissionForServer(claim.emission) } : {}),
  };
}

/** Ein Foto auf höchstens 2000 px und als JPEG; PDFs und was sich nicht lesen lässt, bleiben, wie sie sind. */
async function shrinkPhoto(file: File): Promise<Blob> {
  const MAX = 2000;
  if (!/^image\/(jpeg|png)$/.test(file.type) || typeof createImageBitmap !== 'function') {
    return file;
  }
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, MAX / Math.max(bitmap.width, bitmap.height));
    if (scale === 1 && file.size < 1_500_000) {
      bitmap.close();
      return file;
    }
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    const context = canvas.getContext('2d');
    if (!context) {
      return file;
    }
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.85));
    return blob ?? file;
  } catch {
    return file;
  }
}

function euro(value: string | undefined): string {
  if (value == null) {
    return '';
  }
  return `${Number(value).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
}
