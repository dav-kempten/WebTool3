import {
  Component,
  DestroyRef,
  computed,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterModule } from '@angular/router';
import { FormBuilder, FormGroup, ReactiveFormsModule } from '@angular/forms';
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
import { MessageModule } from 'primeng/message';
import { ConfirmationService } from 'primeng/api';

import { SessionsStore } from '../../../core/stores/sessions.store';
import { ValuesStore } from '../../../core/stores/values.store';
import { NamesStore } from '../../../core/stores/names.store';
import { EventsStore } from '../../../core/stores/events.store';
import { AuthService } from '../../../core/services/auth.service';
import { AutoSaveService } from '../../../core/services/auto-save.service';
import { FeatureKey, FeatureService } from '../../../core/services/feature.service';
import { BreadcrumbService } from '../../../core/layout/breadcrumb.service';
import { Session } from '../../../models/session';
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
import { lockStartTimeOrApproximate } from '../../../shared/util/event-time';
import { describeSaveErrorPath } from '../../../shared/util/save-error';
import { States, sessionSection } from '../../../models/value';
import { SessionService } from '../../../core/services/session.service';
import { ActivityPreview } from '../../../models/preview';
import { HomepagePreviewDialog } from '../../../shared/dialogs/homepage-preview-dialog/homepage-preview-dialog';

@Component({
  selector: 'avk-session-detail',
  standalone: true,
  imports: [
    RouterModule,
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
    MessageModule,
    HomepagePreviewDialog,
  ],
  providers: [AutoSaveService],
  templateUrl: './session-detail.html',
  styleUrl: '../../../shared/styles/detail-page.scss',
})
export class SessionDetail {
  readonly id = input.required<string>();

  private sessions = inject(SessionsStore);
  private sessionService = inject(SessionService);
  private values = inject(ValuesStore);
  private names = inject(NamesStore);
  private events = inject(EventsStore);
  private auth = inject(AuthService);
  private confirm = inject(ConfirmationService);
  private fb = inject(FormBuilder);
  private destroyRef = inject(DestroyRef);
  private breadcrumb = inject(BreadcrumbService);
  readonly autoSave = inject(AutoSaveService);

  private readonly sessionId = computed(() => Number(this.id()));
  readonly session = computed<Session | undefined>(
    () => this.sessions.sessionById()[this.sessionId()],
  );
  /** Zurück in den Abschnitt des Termins: Events (Gruppe EVT) oder Gruppentermine. */
  readonly listLink = computed(() => sessionSection(this.session()?.collectiveId, this.values.collectives()));
  readonly isEvent = computed(() => this.listLink() === '/events');
  readonly collective = computed(() =>
    this.values.collectiveById().get(this.session()?.collectiveId ?? -1),
  );
  /** Termine einer Jugendgruppe sind immer Jugendtermine — das Häkchen steht fest. */
  readonly youthGroup = computed(() => this.collective()?.youth ?? false);
  /** "Gruppe on Tour" ticked — only then is the opening date asked for. */
  readonly groupOnTour = signal(false);

  private features = inject(FeatureService);
  /** Beta switches (server/features.py): without them the fields stay hidden. */
  readonly youthEnabled = computed(() => this.features.isEnabled(FeatureKey.youth));
  readonly groupOnTourEnabled = computed(() => this.features.isEnabled(FeatureKey.groupOnTour));

  /** Field labels from the most recent failed save, for an inline hint next to the auto-save status. */
  readonly saveErrorSummary = computed(() =>
    this.sessions
      .lastSaveErrors()
      .map((e) => describeSaveErrorPath(e.path))
      .join(', '),
  );

  private readonly permission = this.auth.permission;
  private readonly managedCollectiveIds = computed(() => {
    const guideId = this.permission().guideId;
    return new Set(
      this.values
        .collectives()
        .filter((c) => c.managers.includes(guideId ?? -1))
        .map((c) => c.id),
    );
  });
  /** Fachbereichssprecher und darüber: alle Gruppen, nicht nur die eigenen. */
  readonly isCoordinator = this.auth.isCoordinatorOrAbove;
  readonly canView = computed(() => {
    const session = this.session();
    if (!session) {
      return this.isCoordinator();
    }
    return this.isCoordinator() || this.managedCollectiveIds().has(session.collectiveId);
  });

  /** Geschäftsstelle und Administration (is_staff im Backend). */
  readonly isOffice = this.auth.isOfficeOrAbove;

  /**
   * Gruppenleiter bearbeiten nur "In Arbeit"; mit "Fertig" übernimmt die
   * Geschäftsstelle. Das Backend prüft dasselbe (views/frontend/locks.py).
   * Maßgeblich ist der gespeicherte Status: wer "Fertig" wählt, muss das noch
   * speichern können.
   */
  readonly locked = computed(
    () =>
      !this.isOffice() &&
      (this.savedStateId() ?? this.session()?.stateId ?? States.WORKING) !== States.WORKING,
  );
  /** The state as last loaded from or saved to the backend. */
  private readonly savedStateId = signal<number | undefined>(undefined);

  /**
   * Solange die Geschäftsstelle einen abgegebenen Gruppentermin noch nicht
   * freigegeben hat, holt die Gruppenleitung ihn zurück auf "In Arbeit".
   */
  readonly canReopen = computed(() => !this.isOffice() && this.savedStateId() === States.READY);

  reopen(): void {
    const session = this.session();
    if (!session || !this.canReopen()) {
      return;
    }
    this.sessions.reopen({
      id: session.id,
      onDone: () => {
        // The store holds the reloaded session; bring the form's state along
        // without firing the store mirror.
        this.form()?.get('stateId')?.setValue(States.WORKING, { emitEvent: false });
        this.savedStateId.set(States.WORKING);
      },
    });
  }

  /** Leiter wählen nur In Arbeit oder Fertig; der aktuelle Status bleibt zur Anzeige drin. */
  readonly stateOptions = computed(() => {
    const states = this.values.states();
    if (this.isOffice()) {
      return states;
    }
    const currentId = this.session()?.stateId;
    return states.filter(
      (s) => s.id === States.WORKING || s.id === States.READY || s.id === currentId,
    );
  });
  /** Only tour categories — instruction/collective categories don't apply here. */
  readonly categoryOptions = computed(() =>
    this.values.categories().filter((c) => c.tour),
  );
  readonly equipmentOptions = this.values.equipments;
  readonly approximateOptions = this.values.approximates;

  /** Felder des Termin-Dialogs, siehe EventFields. */
  readonly eventFields: EventFieldsConfig = {
    titles: {
      title: 'Kurztitel (max. 30 Zeichen) für die Terminliste und die Darstellung auf der Homepage',
      name: 'Langtitel (max. 125 Zeichen) für die Detailansicht auf der Homepage (kann mit dem Kurztitel übereinstimmen)',
    },
    approximate: true,
    endDate: 'Enddatum',
    locationLabel: 'Ort',
    checkboxes: ['reservationService', 'distal', 'shuttleService'],
    distance: 'Gesamtfahrstrecke der Veranstaltung – Fahrten innerhalb des Termins bitte mitrechnen, auch wenn nur geschätzt',
    map: true,
    description: { rows: 3 },
  };
  readonly nameOptions = computed(() =>
    Array.from(this.names.nameById().values()).map((n) => ({
      id: n.id,
      label: `${n.firstName} ${n.lastName}`,
    })),
  );

  form = signal<FormGroup | undefined>(undefined);
  private built = false;

  /** See tour-detail: relaxed for events that already lie in the past. */
  readonly minDate = signal<Date>(tomorrow());
  readonly showEvent = signal(false);
  eventForm = signal<FormGroup | undefined>(undefined);

  constructor() {
    effect(() => {
      const id = this.sessionId();
      this.values.loadValues();
      this.names.loadNames();
      if (id && !this.session()) {
        this.sessions.loadSession(id);
      }
    });

    // Show the session's reference code instead of "#id" in the breadcrumb.
    effect(() => {
      this.breadcrumb.setDetailTitle(this.session()?.reference || null);
    });

    effect(() => {
      const session = this.session();
      if (!session || this.built) {
        return;
      }
      const event = this.events.entityMap()[session.sessionId];
      if (!event) {
        return;
      }
      this.built = true;
      this.buildForm(session);
      this.autoSave.start({
        form: () => this.form(),
        save: () => this.persist(true),
      });
    });

    // A locked session is read-only: a disabled form is never valid, so the
    // auto-save leaves it alone as well.
    effect(() => {
      const form = this.form();
      if (!form) {
        return;
      }
      if (this.locked()) {
        form.disable({ emitEvent: false });
      } else {
        form.enable({ emitEvent: false });
      }
    });
  }

  private buildForm(session: Session): void {
    const group = this.fb.group({
      id: [session.id],
      reference: [session.reference],
      guideId: [session.guideId],
      teamIds: [session.teamIds],
      speaker: [session.speaker],
      collectiveId: [session.collectiveId],
      ladiesOnly: [session.ladiesOnly],
      youth: [session.youth || this.youthGroup()],
      groupOnTour: [session.groupOnTour ?? false],
      openFrom: [fromIsoDate(session.openFrom)],
      categoryIds: [session.categoryIds],
      miscCategory: [session.miscCategory],
      equipmentIds: [session.equipmentIds],
      miscEquipment: [session.miscEquipment],
      message: [session.message],
      comment: [session.comment],
      stateId: [session.stateId],
    });
    this.savedStateId.set(session.stateId);
    this.groupOnTour.set(session.groupOnTour ?? false);

    group.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((value) => {
      this.groupOnTour.set(!!value.groupOnTour);
      // The date picker works with Date, the entity (and the API) with ISO strings.
      const { openFrom, ...rest } = value;
      this.sessions.updateLocal(session.id, {
        ...(rest as Partial<Session>),
        ...(openFrom !== undefined ? { openFrom: toIsoDate(openFrom) } : {}),
      });
    });

    this.form.set(group);
  }

  readonly sessionEvent = computed(() => {
    const session = this.session();
    return session ? this.events.entityMap()[session.sessionId] : undefined;
  });

  approximateName(id: number | null): string {
    return id == null ? '' : (this.values.approximateById().get(id)?.name ?? '');
  }

  /** Date column: multi-day events are shown as a range. */
  eventDate(event: Event): string {
    return formatIsoDateRangeDe(event.startDate, event.endDate);
  }

  openEvent(): void {
    const event = this.sessionEvent();
    if (!event || this.locked()) {
      return;
    }
    this.minDate.set(relaxedMinDate(fromIsoDate(event.startDate)));
    const group = this.fb.group({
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
      distal: [event.distal],
      distance: [event.distance],
      shuttleService: [event.shuttleService],
      map: [event.map],
    });

    // The end-date validator reads the start date, so moving the start has to
    // re-run it — otherwise a newly created overlap would go unflagged. The
    // group is discarded with the dialog, so no explicit teardown is needed.
    group
      .get('startDate')!
      .valueChanges.pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() =>
        group.get('endDate')!.updateValueAndValidity({ emitEvent: false }),
      );

    // Exact start time and time of day exclude each other, as on tours and
    // courses. applyEvent() reads the form with getRawValue(), so the locked
    // field still reaches the store.
    lockStartTimeOrApproximate(group, this.destroyRef);

    this.eventForm.set(group);
    this.showEvent.set(true);
  }

  applyEvent(): void {
    const form = this.eventForm();
    const event = this.sessionEvent();
    if (!form || !event) {
      return;
    }
    const value = form.getRawValue();
    // Route through the store so the list summary picks up the title too.
    this.sessions.updateEventLocal(event.id, {
      ...value,
      startDate: toIsoDate(value.startDate) ?? '',
      endDate: toIsoDate(value.endDate),
    });
    this.form()?.markAsDirty();
    this.showEvent.set(false);
  }

  persist(silent = false): void {
    const session = this.session();
    if (session && !this.locked()) {
      this.sessions.save({
        session,
        silent,
        onSaved: () => this.savedStateId.set(this.session()?.stateId),
      });
    }
  }

  save(): void {
    this.persist(false);
    this.form()?.markAsPristine();
  }

  readonly showPreview = signal(false);
  readonly homepagePreview = signal<ActivityPreview | null>(null);
  readonly previewLoading = signal(false);

  /**
   * Saves first, so the preview shows the current state, then opens what the
   * homepage would show. A failed save reports its errors and opens nothing.
   * A locked group date cannot be saved by its manager, so it is previewed as stored.
   */
  openPreview(): void {
    const session = this.session();
    if (!session) {
      return;
    }
    const load = () => {
      this.homepagePreview.set(null);
      this.previewLoading.set(true);
      this.showPreview.set(true);
      this.sessionService.getPreview(session.id).subscribe((preview) => {
        this.homepagePreview.set(preview);
        this.previewLoading.set(false);
      });
    };
    if (this.locked()) {
      load();
      return;
    }
    this.sessions.save({
      session,
      silent: true,
      onSaved: () => {
        this.savedStateId.set(this.session()?.stateId);
        load();
      },
    });
    this.form()?.markAsPristine();
  }

  confirmDelete(): void {
    const session = this.session();
    if (!session) {
      return;
    }
    this.confirm.confirm({
      header: `Gruppentermin #${session.id}`,
      message: 'Gruppentermin endgültig löschen?',
      icon: 'pi pi-exclamation-triangle',
      acceptLabel: 'Löschen',
      rejectLabel: 'Abbrechen',
      accept: () => this.sessions.remove(session.id),
    });
  }
}