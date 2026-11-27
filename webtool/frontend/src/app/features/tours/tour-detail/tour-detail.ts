import {
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import { RouterModule } from '@angular/router';
import { DatePipe } from '@angular/common';
import { DestroyRef } from '@angular/core';
import {
  FormArray,
  FormBuilder,
  FormControl,
  FormGroup,
  FormsModule,
  ReactiveFormsModule,
} from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { CardModule } from 'primeng/card';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { TableModule } from 'primeng/table';
import { SelectModule } from 'primeng/select';
import { MultiSelectModule } from 'primeng/multiselect';
import { DatePickerModule } from 'primeng/datepicker';
import { CheckboxModule } from 'primeng/checkbox';
import { InputTextModule } from 'primeng/inputtext';
import { InputNumberModule } from 'primeng/inputnumber';
import { TextareaModule } from 'primeng/textarea';
import { TooltipModule } from 'primeng/tooltip';
import { ResponsiveTooltip } from '../../../shared/directives/responsive-tooltip';
import {
  EventFields,
  EventFieldsConfig,
} from '../../../shared/components/event-fields/event-fields';
import { TimeInput } from '../../../shared/components/time-input/time-input';
import { ReadyChecklistDialog } from '../../../shared/dialogs/ready-checklist-dialog/ready-checklist-dialog';
import { guardReadyState, spansSeveralDays } from '../../../shared/util/ready-guard';
import { MessageModule } from 'primeng/message';
import { ConfirmationService } from 'primeng/api';

import { ToursStore } from '../../../core/stores/tours.store';
import { TourService } from '../../../core/services/tour.service';
import { ActivityPreview } from '../../../models/preview';
import { HomepagePreviewDialog } from '../../../shared/dialogs/homepage-preview-dialog/homepage-preview-dialog';
import { ClaimDialog } from '../../../shared/dialogs/claim-dialog/claim-dialog';
import { ValuesStore } from '../../../core/stores/values.store';
import { NamesStore } from '../../../core/stores/names.store';
import { EventsStore } from '../../../core/stores/events.store';
import { AuthService } from '../../../core/services/auth.service';
import { FeatureKey, FeatureService } from '../../../core/services/feature.service';
import { AutoSaveService } from '../../../core/services/auto-save.service';
import { PrintoutService } from '../../../core/services/printout.service';
import { BreadcrumbService } from '../../../core/layout/breadcrumb.service';
import { Tour } from '../../../models/tour';
import { Event } from '../../../models/event';
import {
  formatIsoDateRangeDe,
  fromIsoDate,
  relaxedMinDate,
  toIsoDate,
  tomorrow,
} from '../../../shared/util/date';
import {
  endNotBeforeStartValidator,
  timeFormatValidator,
} from '../../../shared/util/validators';
import { describeSaveErrorPath } from '../../../shared/util/save-error';
import { EQUIPMENT_LIST_URL } from '../../../shared/util/links';
import { lockStartTimeOrApproximate, syncStartTimeLock } from '../../../shared/util/event-time';
import { States, isYouthCategory } from '../../../models/value';

type EventKind = 'tour' | 'deadline' | 'preliminary';

@Component({
  selector: 'avk-tour-detail',
  standalone: true,
  imports: [
    RouterModule,
    FormsModule,
    ReactiveFormsModule,
    DatePipe,
    CardModule,
    ButtonModule,
    DialogModule,
    TableModule,
    SelectModule,
    MultiSelectModule,
    DatePickerModule,
    CheckboxModule,
    InputTextModule,
    InputNumberModule,
    TextareaModule,
    TooltipModule,
    ResponsiveTooltip,
    EventFields,
    TimeInput,
    MessageModule,
    ReadyChecklistDialog,
    HomepagePreviewDialog,
    ClaimDialog,
  ],
  providers: [AutoSaveService],
  templateUrl: './tour-detail.html',
  styleUrl: '../../../shared/styles/detail-page.scss',
})
export class TourDetail {
  /** Route param bound via withComponentInputBinding(). */
  readonly id = input.required<string>();

  private tours = inject(ToursStore);
  private tourService = inject(TourService);
  private values = inject(ValuesStore);
  private names = inject(NamesStore);
  private events = inject(EventsStore);
  private auth = inject(AuthService);
  private features = inject(FeatureService);
  private confirm = inject(ConfirmationService);
  private fb = inject(FormBuilder);
  private destroyRef = inject(DestroyRef);
  private printout = inject(PrintoutService);
  private breadcrumb = inject(BreadcrumbService);
  readonly autoSave = inject(AutoSaveService);

  private readonly tourId = computed(() => Number(this.id()));
  readonly tour = computed<Tour | undefined>(() => this.tours.tourById()[this.tourId()]);
  readonly category = computed(() =>
    this.values.categoryById().get(this.tour()?.categoryId ?? -1),
  );
  /**
   * Eine Jugendkategorie (Haupt- oder Zusatzkategorie) macht die Tour zu
   * "Jugend on Tour" — das Häkchen steht dann fest, wie im Backend.
   */
  readonly youthByCategory = signal(false);

  /** Field labels from the most recent failed save, for an inline hint next to the auto-save status. */
  readonly saveErrorSummary = computed(() =>
    this.tours
      .lastSaveErrors()
      .map((e) => describeSaveErrorPath(e.path))
      .join(', '),
  );

  // --- permissions ---
  private readonly permission = this.auth.permission;
  /** Leitung oder Team: beide bearbeiten die Tour, solange sie "In Arbeit" ist. */
  readonly isOwner = computed(() => {
    const me = this.permission().guideId;
    const tour = this.tour();
    return me != null && !!tour && (tour.guideId === me || tour.teamIds.includes(me));
  });
  readonly canView = computed(
    () => this.auth.isCoordinatorOrAbove() || (this.auth.isGuideOnly() && this.isOwner()),
  );
  /**
   * Nur die Geschäftsstelle (und Administration) sieht TN-Gebühr und
   * KV-Verlinkung. Die Formularfelder bleiben bestehen, damit die
   * gespeicherten Werte beim Speichern unverändert durchlaufen.
   */
  readonly isOffice = this.auth.isOfficeOrAbove;

  /**
   * Abrechnen dürfen Leitung und Team sowie die Geschäftsstelle (das Backend
   * prüft es noch einmal) -- solange die Abrechnung im Beta-Test steckt, nur
   * wenn der Administrator sie freigeschaltet hat.
   */
  readonly canClaim = computed(() => {
    if (!this.features.isEnabled(FeatureKey.claim)) {
      return false;
    }
    return this.isOffice() || this.isOwner();
  });
  /**
   * Abgerechnet wird erst, was durchgeführt oder verschoben ist -- maßgeblich ist der
   * gespeicherte Status. Das Backend prüft dasselbe (claims.claimable).
   */
  readonly claimable = computed(() => {
    const stateId = this.savedStateId() ?? this.tour()?.stateId;
    return stateId === States.FINISHED || stateId === States.POSTPONED;
  });
  readonly showClaim = signal(false);

  /**
   * Trainer bearbeiten nur "In Arbeit"; mit "Fertig" übernimmt die
   * Geschäftsstelle. Das Backend prüft dasselbe (views/frontend/locks.py).
   * Maßgeblich ist der gespeicherte Status, nicht das Formular: sonst sperrte
   * schon die Auswahl von "Fertig", bevor sie gespeichert ist.
   */
  readonly locked = computed(
    () =>
      !this.isOffice() &&
      (this.savedStateId() ?? this.tour()?.stateId ?? States.WORKING) !== States.WORKING,
  );
  /** The state as last loaded from or saved to the backend. */
  private readonly savedStateId = signal<number | undefined>(undefined);
  /** Whether the forms are currently disabled by the lock (not by their own rules). */
  private disabledByLock = false;

  /** Every save goes through here, so the lock follows the stored state. */
  private store(tour: Tour, silent: boolean, onSaved?: () => void): void {
    this.tours.save({
      tour,
      silent,
      onSaved: () => {
        this.savedStateId.set(this.tour()?.stateId);
        onSaved?.();
      },
    });
  }

  // --- option lists ---
  readonly stateOptions = computed(() => {
    const states = this.values.states();
    if (!this.isOwner()) {
      return states;
    }
    // Owners may only pick In Arbeit; "Fertig" is reached through "Speichern +
    // Fertig" and its checklist only. The current state must stay in the list,
    // so the select can still display e.g. "Fertig" (and switch back) or the
    // locked "Veröffentlicht".
    const currentId = this.tour()?.stateId;
    return states.filter((s) => s.id === States.WORKING || s.id === currentId);
  });
  readonly skillOptions = computed(() =>
    this.values.skills().filter((s) => s.categoryId === this.tour()?.categoryId),
  );
  readonly fitnessOptions = computed(() =>
    this.values.fitness().filter((f) => f.categoryId === this.tour()?.categoryId),
  );
  readonly equipmentOptions = this.values.equipments;
  readonly qualificationOptions = this.values.topics;
  readonly categoryOptions = computed(() =>
    this.values.categories().filter((c) => c.tour),
  );
  readonly approximateOptions = this.values.approximates;

  /** Felder des Termin-Dialogs für den Tourtermin, siehe EventFields. */
  readonly tourEventFields: EventFieldsConfig = {
    titles: {
      title: 'Kurztitel (max. 30 Zeichen) für die Darstellung im Tourenprogramm auf der Homepage',
      name: 'Langtitel (max. 125 Zeichen) für die Detailansicht auf Homepage (kann mit dem Kurztitel übereinstimmen)',
    },
    approximate: true,
    endDate: 'Enddatum (nur angeben wenn die Veranstaltung länger als einen Tag dauert)',
    sourceLabel: 'Ausgangspunkt',
    locationLabel: 'Übernachtungsort',
    checkboxes: ['lea', 'distal', 'publicTransport', 'shuttleService'],
    distance: 'Gesamtfahrstrecke der Veranstaltung – Fahrten innerhalb der Tour bitte mitrechnen, auch wenn nur geschätzt',
    link: true,
    map: true,
    description: { rows: 3, hint: 'Sonderzeichen: ● ○ ➘ ➚ „“ ½ ⅓ ⅔ ¼ ¾' },
  };
  readonly nameOptions = computed(() =>
    this.names.nameById
      ? Array.from(this.names.nameById().values()).map((n) => ({
          id: n.id,
          label: `${n.firstName} ${n.lastName}`,
        }))
      : [],
  );

  /**
   * Whether the extra-category picker is shown. Pure UI state — there is no
   * such flag on the backend — so it is derived from the stored selection
   * whenever a tour is loaded.
   */
  readonly needsExtraCategories = signal(false);

  // --- forms ---
  form = signal<FormGroup | undefined>(undefined);
  eventForms = signal<FormArray | undefined>(undefined);
  /** Id of the tour the forms were last built for; rebuilds when navigating to a different tour. */
  private builtId: number | null = null;

  // --- event dialog ---
  /**
   * Lower bound for the dialog's date fields. New dates may not be put in the
   * past, but an existing event that already lies in the past has to keep
   * showing its own date: PrimeNG blanks out any value below `minDate`
   * (`formatDateTime`), which looked as if the dialog dropped the date.
   */
  readonly minDate = signal<Date>(tomorrow());
  readonly showEvent = signal(false);
  readonly selectedKind = signal<EventKind>('tour');
  selectedEventForm = signal<FormGroup | undefined>(undefined);
  /**
   * Treffpunkt-Optionen der Vorbesprechung. Reine UI-Zustände — gespeichert
   * wird nur der Freitext `rendezvous` (plus der daraus folgende
   * Reservierungswunsch). Die beiden Signale spiegeln ihn und schließen sich
   * gegenseitig aus; steht dort etwas anderes, ist keins von beiden gesetzt.
   */
  readonly meetingSeminarRoom = signal(false);
  readonly meetingOnline = signal(false);

  constructor() {
    // Trigger loads.
    effect(() => {
      const id = this.tourId();
      this.values.loadValues();
      this.names.loadNames();
      if (id && !this.tour()) {
        this.tours.loadTour(id);
      }
    });

    // Build the editable forms once the entity (and its events) are available,
    // and rebuild if the route navigates to a different tour.
    effect(() => {
      const tour = this.tour();
      if (!tour || this.builtId === tour.id) {
        return;
      }
      const events = this.events.eventsByIds([
        tour.tourId,
        tour.deadlineId,
        tour.preliminaryId,
      ]);
      if (events.length === 0) {
        return;
      }
      this.builtId = tour.id;
      this.buildForms(tour, events);
      this.autoSave.start({
        form: () => this.form(),
        save: () => this.persist(true),
      });
    });

    // Keep the (optional) preliminary form slot in sync with tour.preliminaryId,
    // since it can be added/removed after the initial forms were built above.
    effect(() => {
      const array = this.eventForms();
      const tour = this.tour();
      if (!array || !tour) {
        return;
      }
      const hasSlot = array.length === 3;
      if (tour.preliminaryId != null && !hasSlot) {
        const [preliminaryEvent] = this.events.eventsByIds([tour.preliminaryId]);
        if (preliminaryEvent) {
          array.push(this.buildEventForm(preliminaryEvent, false));
        }
      } else if (tour.preliminaryId == null && hasSlot) {
        array.removeAt(2);
      }
    });

    // Show the tour's reference code (e.g. "VHF-601") instead of "#id" in the breadcrumb.
    effect(() => {
      this.breadcrumb.setDetailTitle(this.tour()?.reference || null);
    });

    // A locked tour is read-only: every field greys out, the event dialogs
    // included, and a disabled form is never valid, so the auto-save rests too.
    // Re-enabled only when the lock goes away, since enable() also frees the
    // start time/time of day pair, which is then locked again as before.
    effect(() => {
      const locked = this.locked();
      const form = this.form();
      const events = this.eventForms();
      if (!form || !events) {
        return;
      }
      if (locked) {
        form.disable({ emitEvent: false });
        events.disable({ emitEvent: false });
        this.disabledByLock = true;
      } else if (this.disabledByLock) {
        form.enable({ emitEvent: false });
        events.enable({ emitEvent: false });
        // Only the tour itself carries the pair, see buildEventForm().
        syncStartTimeLock(events.at(0));
        this.disabledByLock = false;
      }
    });
  }

  private buildForms(tour: Tour, events: Event[]): void {
    const group = this.fb.group({
      id: [tour.id],
      reference: [tour.reference],
      guideId: [tour.guideId],
      teamIds: [tour.teamIds],
      categoryId: [tour.categoryId],
      categoryIds: [tour.categoryIds],
      info: [tour.info],
      youthOnTour: [tour.youthOnTour],
      relaxed: [tour.relaxed],
      mountainBus: [tour.mountainBus],
      kvLink: [tour.kvLink],
      ladiesOnly: [tour.ladiesOnly],
      qualificationIds: [tour.qualificationIds],
      preconditions: [tour.preconditions],
      equipmentIds: [tour.equipmentIds],
      miscEquipment: [tour.miscEquipment],
      equipmentService: [tour.equipmentService],
      skillId: [tour.skillId],
      fitnessId: [tour.fitnessId],
      admission: [tour.admission],
      advances: [tour.advances],
      advancesInfo: [tour.advancesInfo],
      extraCharges: [tour.extraCharges],
      extraChargesInfo: [tour.extraChargesInfo],
      minQuantity: [tour.minQuantity],
      maxQuantity: [tour.maxQuantity],
      curQuantity: [tour.curQuantity],
      stateId: [tour.stateId],
      comment: [tour.comment],
      message: [tour.message],
    });

    this.needsExtraCategories.set((tour.categoryIds?.length ?? 0) > 0);
    this.savedStateId.set(tour.stateId);

    const isYouth = (id: number | null | undefined) =>
      isYouthCategory(this.values.categoryById().get(id ?? -1));
    const syncYouth = () => {
      const { categoryId, categoryIds, youthOnTour } = group.getRawValue();
      const forced = isYouth(categoryId) || (categoryIds ?? []).some(isYouth);
      this.youthByCategory.set(forced);
      if (forced && !youthOnTour) {
        group.controls.youthOnTour.setValue(true);
      }
    };
    syncYouth();
    group.controls.categoryIds.valueChanges
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => syncYouth());

    guardReadyState(group.get('stateId')!, {
      current: () => this.tour()?.stateId,
      allowed: () => this.readyConfirmed,
      onBlocked: () => this.showReadyChecklist.set(true),
      destroyRef: this.destroyRef,
    });

    group.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((value) => {
      this.tours.updateLocal(tour.id, value as Partial<Tour>);
    });

    const array = new FormArray(
      events.map((event, index) => this.buildEventForm(event, index === 0)),
    );
    this.form.set(group);
    this.eventForms.set(array);
  }

  /** @param isTour the tour itself (index 0) — the only event with a "Tageszeit" field. */
  private buildEventForm(event: Event, isTour: boolean): FormGroup {
    const group = this.fb.group({
      id: [event.id],
      title: [event.title],
      name: [event.name],
      description: [event.description],
      startDate: [fromIsoDate(event.startDate)],
      startTime: [event.startTime, timeFormatValidator()],
      approximateId: [event.approximateId],
      endDate: [fromIsoDate(event.endDate), endNotBeforeStartValidator()],
      endTime: [event.endTime, timeFormatValidator()],
      rendezvous: [event.rendezvous],
      location: [event.location],
      reservationService: [event.reservationService],
      lea: [event.lea],
      overnight: [event.overnight],
      source: [event.source],
      link: [event.link],
      map: [event.map],
      distal: [event.distal],
      distance: [event.distance],
      publicTransport: [event.publicTransport],
      shuttleService: [event.shuttleService],
    });

    // The end-date validator reads the start date, so moving the start has to
    // re-run it — otherwise a newly created overlap would go unflagged.
    group
      .get('startDate')!
      .valueChanges.pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() =>
        group.get('endDate')!.updateValueAndValidity({ emitEvent: false }),
      );

    // Only where the "Tageszeit" field is shown, or a stored time of day would
    // lock the start time with no way to clear it.
    if (isTour) {
      lockStartTimeOrApproximate(group, this.destroyRef);
    }

    // Der Freitext führt: jede Änderung setzt die Optionen neu und zieht den
    // Reservierungswunsch nach. Das Abo hängt am Feld, nicht an der Gruppe,
    // damit das Nachziehen von 'reservationService' es nicht erneut auslöst.
    group
      .get('rendezvous')!
      .valueChanges.pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => {
        const seminar = this.deriveMeetingOptions(group);
        const reservation = group.get('reservationService')!;
        if (reservation.value !== seminar) {
          reservation.setValue(seminar);
        }
      });

    group.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      // getRawValue(), not the emitted value: that one leaves out locked fields,
      // so a start time cleared and locked in one go would never reach the store.
      const value: typeof group.value = group.getRawValue();
      // Route through the store so the list summary updates immediately too.
      this.tours.updateEventLocal(event.id, {
        ...(value as Partial<Event>),
        startDate: toIsoDate(value.startDate) ?? '',
        endDate: toIsoDate(value.endDate),
      });
    });

    return group;
  }

  // --- event table interaction ---
  readonly eventRows = computed(() => {
    const tour = this.tour();
    if (!tour) {
      return [];
    }
    return this.events.eventsByIds([
      tour.tourId,
      tour.deadlineId,
      tour.preliminaryId,
    ]);
  });

  /**
   * Das Alpin-Shuttle wird am Haupttermin angehakt, gebraucht wird der
   * Hinweis aber bei der Nachricht an die Geschäftsstelle.
   */
  readonly wantsShuttle = computed(() => this.eventRows()[0]?.shuttleService ?? false);

  /**
   * "Übernachtungstour" gehört zum Haupttermin, steht aber bei den
   * Tourenspezifika. Das Feld hängt deshalb am Formular des Haupttermins.
   */
  readonly overnightControl = computed(
    () => (this.eventForms()?.at(0)?.get('overnight') as FormControl | null) ?? null,
  );

  /** Der Auto-Save beobachtet nur das Tourformular, nicht die Terminformulare. */
  markTourDirty(): void {
    this.form()?.markAsDirty();
  }

  /** Download offered once "Ausrüstungsbedarf Tour" is ticked. */
  readonly equipmentListUrl = EQUIPMENT_LIST_URL;


  /**
   * Der Seminarraum ist genauso reservierungspflichtig wie das Shuttle. Es
   * zählt der Freitext der Vorbesprechung, nicht nur die Checkbox — wer
   * "Seminarraum 2. OG" einträgt, meint denselben Wunsch.
   */
  readonly wantsSeminarRoom = computed(() =>
    /seminarraum/i.test(
      this.events.eventsByIds([this.tour()?.preliminaryId])[0]?.rendezvous ?? '',
    ),
  );

  readonly hasPreliminary = computed(() => this.tour()?.preliminaryId != null);

  addPreliminary(): void {
    const tour = this.tour();
    if (tour && !this.locked()) {
      this.tours.addPreliminary(tour);
    }
  }

  removePreliminary(): void {
    const tour = this.tour();
    if (!tour || this.locked()) {
      return;
    }
    this.confirm.confirm({
      header: 'Vorbesprechung entfernen',
      message: 'Die Vorbesprechung entfernen?',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'Entfernen',
      rejectLabel: 'Abbrechen',
      accept: () => this.tours.removePreliminary(tour),
    });
  }

  approximateName(id: number | null): string {
    if (id == null) {
      return '';
    }
    return this.values.approximateById().get(id)?.name ?? '';
  }

  /** Date column: multi-day events are shown as a range. */
  eventDate(event: Event): string {
    return formatIsoDateRangeDe(event.startDate, event.endDate);
  }

  selectEvent(index: number): void {
    const array = this.eventForms();
    if (!array) {
      return;
    }
    this.selectedKind.set(
      index === 0 ? 'tour' : index === 1 ? 'deadline' : 'preliminary',
    );
    const group = array.at(index) as FormGroup;
    this.minDate.set(relaxedMinDate(group.get('startDate')?.value));
    this.deriveMeetingOptions(group);
    this.selectedEventForm.set(group);
    this.showEvent.set(true);
  }

  /**
   * Schreibt die Treffpunkt-Optionen der Vorbesprechung zurück. "Seminarraum"
   * ist zugleich der Reservierungswunsch — genau deshalb entfällt die frühere
   * Checkbox "Schulungsraum-Reservierung".
   */
  toggleMeetingOption(option: 'seminar' | 'online', checked: boolean): void {
    const group = this.selectedEventForm();
    if (!group || this.locked()) {
      return;
    }
    // Entweder-oder: die gewählte Option ersetzt die andere, Abwählen leert
    // das Feld. Alles Weitere erledigt das Abo auf `rendezvous`.
    group.get('rendezvous')!.setValue(checked ? (option === 'seminar' ? 'Seminarraum' : 'online') : '');
    group.markAsDirty();
  }

  /**
   * Leitet die beiden Optionen aus dem Treffpunkt-Freitext ab und meldet
   * zurück, ob der Seminarraum gewählt ist. Verglichen wird exakt: sobald
   * etwas anderes im Feld steht, ist keine Option angehakt.
   */
  private deriveMeetingOptions(group: FormGroup): boolean {
    const text = String(group.get('rendezvous')?.value ?? '').trim().toLowerCase();
    const seminar = text === 'seminarraum';
    this.meetingSeminarRoom.set(seminar);
    this.meetingOnline.set(text === 'online');
    return seminar;
  }

  /**
   * Unticking clears the selection so the stored data matches what the form
   * shows. Otherwise categories would stay saved but invisible, and the box
   * would tick itself again on the next load.
   */
  toggleExtraCategories(checked: boolean): void {
    if (this.locked()) {
      return;
    }
    this.needsExtraCategories.set(checked);
    if (!checked) {
      this.form()?.get('categoryIds')?.setValue([]);
    }
  }

  // --- actions ---
  persist(silent = false): void {
    const tour = this.tour();
    if (tour && !this.locked()) {
      this.store(tour, silent);
    }
  }

  readonly showPreview = signal(false);
  readonly homepagePreview = signal<ActivityPreview | null>(null);
  readonly previewLoading = signal(false);

  /**
   * Saves first, so the preview shows the current state, then opens what the
   * homepage would show. A failed save reports its errors and opens nothing.
   * A locked tour cannot be saved by its guide, so it is previewed as stored.
   */
  openPreview(): void {
    const tour = this.tour();
    if (!tour) {
      return;
    }
    const load = () => {
      this.homepagePreview.set(null);
      this.previewLoading.set(true);
      this.showPreview.set(true);
      this.tourService.getPreview(tour.id).subscribe((preview) => {
        this.homepagePreview.set(preview);
        this.previewLoading.set(false);
      });
    };
    if (this.locked()) {
      load();
      return;
    }
    this.store(tour, true, load);
    this.form()?.markAsPristine();
  }

  readonly printing = signal(false);

  /**
   * The trainer printout for filing. Saved first like the preview, so the PDF
   * shows what is in the form; a locked tour is printed as stored.
   */
  /**
   * Öffnet die Abrechnung. Wie beim Ausdruck wird vorher gespeichert, damit
   * die Vorbelegung (Zeiten, km …) dem Formular entspricht.
   */
  openClaim(): void {
    const item = this.tour();
    if (!item) {
      return;
    }
    if (this.locked()) {
      this.showClaim.set(true);
      return;
    }
    this.store(item, true, () => this.showClaim.set(true));
    this.form()?.markAsPristine();
  }

  print(): void {
    const tour = this.tour();
    if (!tour || this.printing()) {
      return;
    }
    const load = () => {
      this.printing.set(true);
      this.printout.download('tours', tour.id, () => this.printing.set(false));
    };
    if (this.locked()) {
      load();
      return;
    }
    this.store(tour, true, load);
    this.form()?.markAsPristine();
  }

  save(): void {
    this.persist(false);
    this.form()?.markAsPristine();
  }

  /** "Speichern + Fertig" is only offered while the tour is still In Arbeit. */
  readonly isWorking = computed(() => this.tour()?.stateId === States.WORKING);

  /**
   * Solange die Geschäftsstelle eine abgegebene Tour noch nicht freigegeben
   * hat, holt der Trainer sie zurück auf "In Arbeit" (reopen im Backend).
   */
  readonly canReopen = computed(() => !this.isOffice() && this.savedStateId() === States.READY);

  reopen(): void {
    const tour = this.tour();
    if (!tour || !this.canReopen()) {
      return;
    }
    this.tours.reopen({
      id: tour.id,
      onDone: () => {
        // The store holds the reloaded tour; bring the form's state along
        // without firing the ready guard or the store mirror.
        this.form()?.get('stateId')?.setValue(States.WORKING, { emitEvent: false });
        this.savedStateId.set(States.WORKING);
      },
    });
  }

  readonly showReadyChecklist = signal(false);
  /** Set only while the confirmed checklist hands the tour in, see guardReadyState(). */
  private readyConfirmed = false;

  /** Accommodation and advance items of the checklist only apply then. */
  readonly isMultiDay = computed(() => spansSeveralDays(this.eventRows()[0]));

  /** "Speichern + Fertig" goes through the checklist first. */
  saveAsReady(): void {
    this.showReadyChecklist.set(true);
  }

  /**
   * Hands the tour in for review once the checklist is ticked off: sets the
   * state to Fertig and saves. The form mirrors the change into the store
   * synchronously, so the save carries it, and the backend sends its
   * In Arbeit → Fertig notification as usual.
   */
  completeReady(): void {
    this.readyConfirmed = true;
    this.form()?.get('stateId')?.setValue(States.READY);
    this.readyConfirmed = false;
    this.save();
  }

  confirmDelete(): void {
    const tour = this.tour();
    if (!tour) {
      return;
    }
    this.confirm.confirm({
      header: `Tour #${tour.id}`,
      message: 'Tour endgültig löschen?',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'Tour löschen',
      rejectLabel: 'Abbrechen',
      accept: () => this.tours.remove(tour.id),
    });
  }
}
