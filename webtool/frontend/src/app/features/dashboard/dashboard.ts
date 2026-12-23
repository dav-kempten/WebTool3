import { Component, computed, effect, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterModule } from '@angular/router';
import { CardModule } from 'primeng/card';
import { AuthService } from '../../core/services/auth.service';
import { ToursStore } from '../../core/stores/tours.store';
import { InstructionsStore } from '../../core/stores/instructions.store';
import { ValuesStore } from '../../core/stores/values.store';
import { RequirementsStore } from '../../core/stores/requirements.store';
import { States, StatesGroup, getStatesOfGroup } from '../../models/value';
import { TourCreateDialog } from '../../shared/dialogs/tour-create-dialog/tour-create-dialog';
import { InstructionCreateDialog } from '../../shared/dialogs/instruction-create-dialog/instruction-create-dialog';
import {
  SessionCreateDialog,
  creatableCollectives,
} from '../../shared/dialogs/session-create-dialog/session-create-dialog';
import { RequirementPanel } from './requirement-panel/requirement-panel';
import { SupportBox } from './support-box/support-box';
import { BetaPanel } from './beta-panel/beta-panel';
import { ClaimsPanel } from './claims-panel/claims-panel';
import { MyClaimsPanel } from './my-claims-panel/my-claims-panel';
import { ClaimDialog } from '../../shared/dialogs/claim-dialog/claim-dialog';
import { FeatureKey, FeatureService } from '../../core/services/feature.service';

interface DashboardTile {
  label: string;
  icon: string;
  link: string;
  description: string;
  /** Nur für Geschäftsstelle und Administration. */
  officeOnly?: boolean;
}

interface MyEventRow {
  id: number;
  reference: string;
  title: string;
  startDate: string;
  stateName: string;
  /** Im Team, nicht in der Leitung. */
  team: boolean;
}

/**
 * Alles, was ein Trainer noch bearbeiten oder abrechnen kann: die aktiven
 * Status und "Durchgeführt". Nur "Ausgefallen" fehlt -- da gibt es weder etwas
 * zu bearbeiten noch abzurechnen.
 */
const MY_EVENT_STATES: number[] = getStatesOfGroup(StatesGroup.All).filter((s) => s !== States.CANCELED);

@Component({
  selector: 'avk-dashboard',
  standalone: true,
  imports: [
    RouterModule,
    DatePipe,
    CardModule,
    TourCreateDialog,
    InstructionCreateDialog,
    SessionCreateDialog,
    RequirementPanel,
    SupportBox,
    BetaPanel,
    ClaimsPanel,
    MyClaimsPanel,
    ClaimDialog,
  ],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.scss',
})
export class Dashboard {
  private auth = inject(AuthService);
  private tours = inject(ToursStore);
  private instructions = inject(InstructionsStore);
  private values = inject(ValuesStore);
  private requirements = inject(RequirementsStore);
  private features = inject(FeatureService);

  readonly user = this.auth.user;
  readonly today = new Date().toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  readonly isLoggedIn = this.auth.isLoggedIn;

  /** Guides may create too — the new event is then assigned to them. */
  readonly canCreate = this.auth.isGuideOrAbove;

  /**
   * Die Supportbox ist für Trainer (und Fachbereichssprecher): Ihre Nachricht
   * geht an die Geschäftsstelle, die sie also nicht selbst braucht, ebenso
   * wenig die Administration. Wer ohne Rolle angemeldet ist, hat von hier
   * nichts zu melden.
   */
  readonly canAskForSupport = computed(
    () => this.auth.isGuideOrAbove() && !this.auth.isOfficeOrAbove(),
  );

  /** Die Schalter der Funktionen im Beta-Test sieht nur der Administrator. */
  readonly isAdministrator = this.auth.isAdministrator;

  /** Eingereichte Abrechnungen prüft und zahlt die Geschäftsstelle aus. */
  readonly showClaims = computed(
    () => this.auth.isOfficeOrAbove() && this.features.isEnabled(FeatureKey.claim),
  );

  /**
   * "Meine Abrechnungen": für Trainer, die selbst Touren oder Kurse leiten oder
   * begleiten. Geschäftsstelle und Administratoren haben dafür "Abrechnungen".
   */
  readonly showMyClaims = computed(
    () =>
      this.auth.permission().guideId != null &&
      !this.auth.isOfficeOrAbove() &&
      this.features.isEnabled(FeatureKey.claim),
  );

  /** Das Blanko-Formular, für Abrechnungen ohne Veranstaltung im WebTool. */
  readonly canBlankClaim = computed(() => this.canCreate() && this.features.isEnabled(FeatureKey.claim));

  /** Die Kacheln im Schnellzugriff, die diese Person sieht: "Events" nur Geschäftsstelle und Administration. */
  readonly visibleTiles = computed(() =>
    this.tiles.filter((tile) => !tile.officeOnly || this.auth.isOfficeOrAbove()),
  );

  readonly showCreateTour = signal(false);
  readonly showCreateInstruction = signal(false);
  readonly showCreateSession = signal(false);
  readonly showCreateEvent = signal(false);

  /** "Neues Event" nur für Geschäftsstelle und Administration. */
  readonly canCreateEvent = this.auth.isOfficeOrAbove;
  readonly showBlankClaim = signal(false);
  /** Die Abrechnung der Kletterschule: derselbe Ablauf, Honorar nach Preisliste. */
  readonly showClimbingClaim = signal(false);

  /**
   * "Neuer Gruppentermin" für Gruppenleiter (nur ihre eigenen Gruppen) sowie
   * Fachbereichssprecher und Geschäftsstelle (alle Gruppen) — dieselbe Regel
   * wie "Termin hinzufügen" in der Terminliste.
   */
  readonly canCreateSession = computed(
    () => creatableCollectives(this.values.collectives(), this.auth.permission()).length > 0,
  );

  private readonly guideId = computed(() => this.auth.permission().guideId);
  /**
   * Own-events lists are for users who lead tours/courses themselves (guides,
   * coordinators). Staff/admins only manage and approve — no lists for them.
   */
  readonly showMyEvents = computed(() => {
    return this.auth.permission().guideId != null && !this.auth.isOfficeOrAbove();
  });

  readonly myTours = computed<MyEventRow[]>(() =>
    this.toRows(this.tours.summaries()),
  );
  readonly myInstructions = computed<MyEventRow[]>(() =>
    this.toRows(this.instructions.summaries()),
  );

  private toRows(
    summaries: Array<{
      id: number;
      reference: string;
      title: string;
      startDate: string;
      guideId: number;
      teamIds?: number[];
      stateId: number;
    }>,
  ): MyEventRow[] {
    const guideId = this.guideId();
    if (guideId == null) {
      return [];
    }
    const stateMap = this.values.stateById();
    return summaries
      .filter(
        (s) =>
          (s.guideId === guideId || (s.teamIds ?? []).includes(guideId)) &&
          MY_EVENT_STATES.includes(s.stateId),
      )
      .sort((a, b) => a.startDate.localeCompare(b.startDate))
      .map((s) => ({
        id: s.id,
        reference: s.reference,
        title: s.title,
        startDate: s.startDate,
        stateName: stateMap.get(s.stateId)?.state ?? '',
        team: s.guideId !== guideId,
      }));
  }

  constructor() {
    // The dashboard is mounted once at app start, before login — a one-shot
    // ngOnInit check ran too early (permission()/guideId still anonymous) and
    // never re-ran once the login dialog resolved. React to the signal instead
    // so the lists appear as soon as showMyEvents() flips to true post-login.
    effect(() => {
      if (this.showMyEvents()) {
        this.values.loadValues();
        this.tours.ensureSummaries();
        this.instructions.ensureSummaries();
      }
    });

    // Der Bedarf steht jedem Angemeldeten offen -- gerade Trainer sollen sehen,
    // wo noch etwas fehlt. Wie oben an das Signal gehängt, nicht an ngOnInit:
    // das Dashboard ist vor dem Login schon montiert. Bei jedem Besuch neu
    // gezählt: wer von hier etwas angelegt hat, sieht es beim Zurückkommen.
    effect(() => {
      if (this.isLoggedIn()) {
        this.requirements.load();
      }
    });

    // Der Schalter "Jugend" entscheidet im Backend, ob der Bedarf "Jugend on
    // Tour" mitkommt: wird er umgelegt, gleich neu zählen statt bis zum
    // nächsten Aktualisieren zu warten.
    let youth: boolean | null = null;
    effect(() => {
      const now = this.features.isEnabled(FeatureKey.youth);
      if (youth !== null && youth !== now && this.isLoggedIn()) {
        this.requirements.load();
      }
      youth = now;
    });
  }

  readonly tiles: DashboardTile[] = [
    {
      label: 'Touren',
      icon: 'pi pi-globe',
      link: '/tours',
      description: 'Gemeinschaftstouren verwalten.',
    },
    {
      label: 'Kurse',
      icon: 'pi pi-graduation-cap',
      link: '/instructions',
      description: 'Outdoorkurse verwalten.',
    },
    {
      label: 'Gruppen',
      icon: 'pi pi-users',
      link: '/sessions',
      description: 'Gruppentermine koordinieren.',
    },
    {
      label: 'Events',
      icon: 'pi pi-bookmark',
      link: '/events',
      description: 'Events verwalten.',
      officeOnly: true,
    },
  ];
}
