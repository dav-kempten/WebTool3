import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { Router, ActivatedRoute, RouterModule } from '@angular/router';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';

import { TableModule } from 'primeng/table';
import { SelectModule } from 'primeng/select';
import { SelectButtonModule } from 'primeng/selectbutton';
import { InputTextModule } from 'primeng/inputtext';
import { IconFieldModule } from 'primeng/iconfield';
import { InputIconModule } from 'primeng/inputicon';

import { ToursStore } from '../../../core/stores/tours.store';
import { SessionsStore } from '../../../core/stores/sessions.store';
import { ValuesStore } from '../../../core/stores/values.store';
import { NamesStore } from '../../../core/stores/names.store';
import { YouthRequirementsStore } from '../../../core/stores/requirements.store';
import { AuthService } from '../../../core/services/auth.service';
import { FeatureKey, FeatureService } from '../../../core/services/feature.service';
import { StatesGroup, getStatesOfGroup, isEventsCollective } from '../../../models/value';
import { RequirementPanel } from '../../dashboard/requirement-panel/requirement-panel';

/** Where a row comes from — also the value of the filter in the address (#tours …). */
export type YouthKind = 'tours' | 'sessions' | 'events';

export interface YouthRow {
  kind: YouthKind;
  kindLabel: string;
  id: number;
  reference: string;
  title: string;
  startDate: string;
  endDate: string | null;
  leader: string;
  stateId: number;
  stateName: string;
  /** The detail page, or null if the user may not open it. */
  link: string[] | null;
}

const KIND_LABELS: Record<YouthKind, string> = {
  tours: 'Jugend on Tour',
  sessions: 'Gruppentermin',
  events: 'Event',
};

/**
 * Alles mit Jugendbezug an einem Ort: Touren "Jugend on Tour", die Termine der
 * Jugendgruppen und alle anderen Gruppentermine und Events mit Häkchen
 * "Jugend". Bearbeitet wird in den gewohnten Detailseiten; darüber steht der
 * Bedarf "Jugend on Tour".
 */
@Component({
  selector: 'avk-youth-list',
  standalone: true,
  imports: [
    RouterModule,
    FormsModule,
    DatePipe,
    TableModule,
    SelectModule,
    SelectButtonModule,
    InputTextModule,
    IconFieldModule,
    InputIconModule,
    RequirementPanel,
  ],
  templateUrl: './youth-list.html',
  styleUrls: ['../../../shared/styles/list-page.scss', './youth-list.scss'],
})
export class YouthList implements OnInit {
  private tours = inject(ToursStore);
  private sessions = inject(SessionsStore);
  private values = inject(ValuesStore);
  private names = inject(NamesStore);
  private requirements = inject(YouthRequirementsStore);
  private auth = inject(AuthService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private features = inject(FeatureService);

  /** The section belongs to the "Jugend" switch (server/features.py); the menu hides it too. */
  readonly enabled = computed(() => this.features.isEnabled(FeatureKey.youth));

  readonly part = toSignal(this.route.fragment, { initialValue: null });
  readonly stateGroup = signal<StatesGroup>(StatesGroup.Active);

  readonly partOptions = [
    { label: 'Alle', value: null },
    { label: 'Jugend on Tour', value: 'tours' },
    { label: 'Gruppentermine', value: 'sessions' },
    { label: 'Events', value: 'events' },
  ];

  readonly stateGroupOptions = [
    { label: 'Aktive Termine', value: StatesGroup.Active },
    { label: 'Alle Termine', value: StatesGroup.All },
    { label: 'Fertige Termine', value: StatesGroup.Ready },
  ];

  private readonly collectiveById = computed(
    () => new Map(this.values.collectives().map((c) => [c.id, c])),
  );

  private leaderName(guideId: number | null | undefined, fallback = ''): string {
    const name = guideId != null ? this.names.nameById().get(guideId) : undefined;
    return name ? `${name.firstName} ${name.lastName}` : fallback;
  }

  /** Wie in den Listen der Abschnitte: Leitung, Team oder Koordination. */
  private canOpenTour(guideId: number, teamIds: number[]): boolean {
    const own = this.auth.permission().guideId;
    return (
      this.auth.isCoordinatorOrAbove() ||
      (own != null && (guideId === own || teamIds.includes(own)))
    );
  }

  private canOpenSession(collectiveId: number): boolean {
    const own = this.auth.permission().guideId ?? -1;
    return (
      this.auth.isCoordinatorOrAbove() ||
      (this.collectiveById().get(collectiveId)?.managers.includes(own) ?? false)
    );
  }

  readonly rows = computed<YouthRow[]>(() => {
    const part = this.part() as YouthKind | null;
    const group = getStatesOfGroup(this.stateGroup());
    const stateMap = this.values.stateById();
    const collectives = this.collectiveById();

    const tours: YouthRow[] = this.tours
      .summaries()
      .filter((t) => t.youthOnTour)
      .map((t) => ({
        kind: 'tours' as const,
        kindLabel: KIND_LABELS.tours,
        id: t.id,
        reference: t.reference,
        title: t.title,
        startDate: t.startDate,
        endDate: t.endDate,
        leader: this.leaderName(t.guideId),
        stateName: stateMap.get(t.stateId)?.state ?? '',
        stateId: t.stateId,
        link: this.canOpenTour(t.guideId, t.teamIds ?? []) ? ['/tours', String(t.id)] : null,
      }));

    const sessions: YouthRow[] = this.sessions
      .summaries()
      .filter((s) => s.youth || collectives.get(s.collectiveId)?.youth)
      .map((s) => {
        const kind: YouthKind = isEventsCollective(collectives.get(s.collectiveId))
          ? 'events'
          : 'sessions';
        return {
          kind,
          kindLabel: KIND_LABELS[kind],
          id: s.id,
          reference: s.reference,
          title: s.title,
          startDate: s.startDate,
          endDate: null,
          leader: this.leaderName(s.guideId, s.speaker ?? ''),
          stateName: stateMap.get(s.stateId)?.state ?? '',
          stateId: s.stateId,
          link: this.canOpenSession(s.collectiveId) ? [`/${kind}`, String(s.id)] : null,
        };
      });

    return [...tours, ...sessions]
      .filter((row) => !part || row.kind === part)
      .filter((row) => group.includes(row.stateId))
      .sort((a, b) => (a.startDate ?? '').localeCompare(b.startDate ?? ''));
  });

  ngOnInit(): void {
    // ensureSummaries: see tour-list — a reload would drop unsaved local edits.
    this.tours.ensureSummaries();
    this.sessions.ensureSummaries();
    this.values.loadValues();
    this.names.loadNames();
    // Always fresh: the switch may have been turned on since the last visit.
    this.requirements.load();
  }

  setPart(value: string | null): void {
    void this.router.navigate(['/youth'], { fragment: value ?? undefined });
  }

  select(row: YouthRow): void {
    if (row.link) {
      void this.router.navigate(row.link);
    }
  }
}
