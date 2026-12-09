import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';

import { TableModule } from 'primeng/table';
import { ButtonModule } from 'primeng/button';
import { SelectModule } from 'primeng/select';
import { SelectButtonModule } from 'primeng/selectbutton';
import { InputTextModule } from 'primeng/inputtext';
import { IconFieldModule } from 'primeng/iconfield';
import { InputIconModule } from 'primeng/inputicon';
import { DrawerModule } from 'primeng/drawer';
import { TagModule } from 'primeng/tag';
import { TextareaModule } from 'primeng/textarea';
import { TooltipModule } from 'primeng/tooltip';
import { MessageModule } from 'primeng/message';
import { MenuModule } from 'primeng/menu';
import { ConfirmationService, MenuItem, MessageService } from 'primeng/api';

import { AuthService } from '../../../core/services/auth.service';
import { ClaimService, claimError } from '../../../core/services/claim.service';
import { ClaimCountService } from '../../../core/services/claim-count.service';
import { FeatureKey, FeatureService } from '../../../core/services/feature.service';
import {
  CLAIM_KIND_LABELS,
  CLAIM_STAGES,
  ClaimAction,
  ClaimHistory,
  ClaimProcess,
  ClaimStage,
  claimEventRoute,
} from '../../../models/claim';
import {
  ACTION_BUTTONS,
  DEFAULT_FILTER,
  DeskFilter,
  KindFilter,
  StageFilter,
  allowedActions,
  matchesFilter,
  seasonsOf,
} from './claim-desk.logic';

/**
 * Reiter "Abrechnungen" für Geschäftsstelle und Administratoren: ein Vorgang je
 * Zeile, Filter, Sammelaktion "ausgezahlt" und CSV-Export; ein Klick öffnet
 * rechts Fassungen, Schritte und die Historie (server/claim_office.py).
 */
@Component({
  selector: 'avk-claim-desk',
  standalone: true,
  imports: [
    DatePipe,
    FormsModule,
    RouterModule,
    TableModule,
    ButtonModule,
    SelectModule,
    SelectButtonModule,
    InputTextModule,
    IconFieldModule,
    InputIconModule,
    DrawerModule,
    TagModule,
    TextareaModule,
    TooltipModule,
    MessageModule,
    MenuModule,
  ],
  templateUrl: './claim-desk.html',
  styleUrls: ['../../../shared/styles/list-page.scss', './claim-desk.scss'],
})
export class ClaimDesk {
  private claims = inject(ClaimService);
  private count = inject(ClaimCountService);
  private features = inject(FeatureService);
  private auth = inject(AuthService);
  private messages = inject(MessageService);
  private confirm = inject(ConfirmationService);

  readonly enabled = computed(() => this.features.isEnabled(FeatureKey.claim));
  readonly buttons = ACTION_BUTTONS;

  readonly rows = signal<ClaimProcess[]>([]);
  readonly loaded = signal(false);
  readonly loadError = signal('');
  readonly filter = signal<DeskFilter>(DEFAULT_FILTER);
  readonly selection = signal<ClaimProcess[]>([]);
  /** Emissionsbilanz als Excel: eine Saison je Eintrag (server/emissions.py). */
  readonly emissionSeasons = signal<number[]>([]);
  readonly emissionItems = computed<MenuItem[]>(() =>
    // Die Saisons mit Bilanzen und die der Abrechnungen in der Liste, neueste zuerst.
    [...new Set([...this.emissionSeasons(), ...seasonsOf(this.rows())])].sort((a, b) => b - a).map((season) => ({
      label: `Saison ${season}`,
      icon: 'pi pi-file-excel',
      command: () => this.claims.downloadEmissions(season),
    })),
  );

  readonly kindOptions: { label: string; value: KindFilter }[] = [
    { label: 'Alle', value: 'all' },
    { label: 'Touren', value: 'tour' },
    { label: 'Kurse', value: 'course' },
    { label: 'Gruppentermine', value: 'session' },
    { label: 'Kletterschule', value: 'climbing' },
    { label: 'Blanko', value: 'blank' },
  ];
  readonly stageOptions: { label: string; value: StageFilter }[] = [
    { label: 'Offene (nicht ausgezahlt)', value: 'open' },
    ...(Object.keys(CLAIM_STAGES) as ClaimStage[]).map((stage) => ({
      label: CLAIM_STAGES[stage].label,
      value: stage as StageFilter,
    })),
    { label: 'Alle', value: 'all' },
  ];
  readonly seasonOptions = computed(() => [
    { label: 'Alle Saisons', value: null as number | null },
    ...seasonsOf(this.rows()).map((season) => ({ label: `Saison ${season}`, value: season as number | null })),
  ]);

  readonly visible = computed(() => this.rows().filter((row) => matchesFilter(row, this.filter())));
  readonly total = computed(() => this.visible().reduce((sum, row) => sum + Number(row.total), 0));
  /** Was die Sammelaktion auszahlen würde: nur Geprüfte. */
  readonly payable = computed(() => this.selection().filter((row) => row.stage === 'approved'));

  // --- Seitenpanel ---
  readonly openId = signal<number | null>(null);
  readonly open = computed(() => this.rows().find((row) => row.id === this.openId()) ?? null);
  readonly history = signal<ClaimHistory | null>(null);
  readonly busy = signal(false);
  readonly text = signal('');
  readonly actions = computed(() => {
    const row = this.open();
    return row ? allowedActions(row, this.auth.user().id) : [];
  });
  readonly stepActions = computed(
    () => this.actions().filter((a) => a !== 'query') as (keyof typeof ACTION_BUTTONS)[],
  );
  readonly canQuery = computed(() => this.actions().includes('query'));

  constructor() {
    this.load();
  }

  load(): void {
    this.loadEmissionSeasons();
    this.claims.processes().subscribe({
      next: (rows) => {
        this.rows.set(rows);
        this.loaded.set(true);
        this.loadError.set('');
      },
      error: (error: HttpErrorResponse) => {
        this.loaded.set(true);
        this.loadError.set(claimError(error, 'Die Abrechnungen konnten nicht geladen werden.'));
      },
    });
  }

  private loadEmissionSeasons(): void {
    this.claims.emissionSeasons().subscribe({
      next: (result) => this.emissionSeasons.set(result.seasons),
      error: () => this.emissionSeasons.set([]),
    });
  }

  /** Das Menü der Saisons; beim Öffnen frisch, falls inzwischen etwas eingereicht wurde. */
  openEmissionMenu(menu: { toggle: (event: Event) => void }, event: Event): void {
    menu.toggle(event);
    this.loadEmissionSeasons();
  }

  setFilter(change: Partial<DeskFilter>): void {
    this.filter.update((filter) => ({ ...filter, ...change }));
    this.selection.set([]);
  }

  stageLabel(stage: ClaimStage): string {
    return CLAIM_STAGES[stage].label;
  }

  severity(stage: ClaimStage) {
    return CLAIM_STAGES[stage].severity;
  }

  kindName(row: ClaimProcess): string {
    return CLAIM_KIND_LABELS[row.kind];
  }

  kindLabel(row: ClaimProcess): string {
    return (row.blank && row.kind !== 'climbing' ? 'Blanko · ' : '') + CLAIM_KIND_LABELS[row.kind];
  }

  euro(value: string | number): string {
    return `${Number(value).toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
  }

  link(row: ClaimProcess): unknown[] | null {
    return row.blank ? null : claimEventRoute(row.kind, row.eventId);
  }

  // --- Seitenpanel ---

  show(row: ClaimProcess): void {
    this.openId.set(row.id);
    this.text.set('');
    this.loadHistory(row.id);
  }

  close(visible: boolean): void {
    if (!visible) {
      this.openId.set(null);
      this.history.set(null);
    }
  }

  private loadHistory(id: number): void {
    this.history.set(null);
    this.claims.history(id).subscribe({
      next: (history) => this.history.set(history),
      error: () => this.history.set({ versions: [], events: [] }),
    });
  }

  run(action: ClaimAction, text = ''): void {
    const row = this.open();
    if (!row) {
      return;
    }
    this.busy.set(true);
    this.claims.act(row.id, action, text).subscribe({
      next: (changed) => {
        this.busy.set(false);
        this.rows.update((rows) => rows.map((r) => (r.id === changed.id ? changed : r)));
        if (action === 'query' || action === 'note') {
          this.text.set('');
        }
        this.loadHistory(changed.id);
        this.count.refresh();
        if (action === 'query') {
          this.messages.add({ severity: 'info', summary: 'Rückfrage gesendet', detail: `an ${changed.trainerName}`, life: 4000 });
        }
      },
      error: (error: HttpErrorResponse) => {
        this.busy.set(false);
        this.messages.add({
          severity: 'error',
          summary: 'Nicht gespeichert',
          detail: claimError(error, 'Der Schritt konnte nicht gespeichert werden.'),
          life: 8000,
        });
        // Vielleicht war jemand anderes schneller: den Stand neu holen.
        this.load();
      },
    });
  }

  downloadVersion(version: { id: number; version: number }): void {
    const row = this.open();
    this.claims.downloadSubmission({ id: version.id, version: version.version, reference: row?.reference ?? '' });
  }

  // --- Sammelaktion und Export ---

  confirmBulkPaid(): void {
    const rows = this.payable();
    if (!rows.length) {
      return;
    }
    const sum = rows.reduce((total, row) => total + Number(row.total), 0);
    this.confirm.confirm({
      header: 'Als ausgezahlt vermerken',
      message: `${rows.length} geprüfte Abrechnung${rows.length === 1 ? '' : 'en'} über zusammen ${this.euro(sum)} als ausgezahlt vermerken? Die Trainer bekommen je eine Mail.`,
      icon: 'pi pi-euro',
      acceptLabel: 'Ausgezahlt',
      rejectLabel: 'Abbrechen',
      accept: () => this.bulkPaid(rows.map((row) => row.id)),
    });
  }

  private bulkPaid(ids: number[]): void {
    this.claims.bulkPaid(ids).subscribe({
      next: (result) => {
        this.selection.set([]);
        this.load();
        this.count.refresh();
        this.messages.add({
          severity: result.skipped.length ? 'warn' : 'success',
          summary: `${result.paid.length} als ausgezahlt vermerkt`,
          detail: result.skipped.length
            ? `Übersprungen: ${result.skipped.map((s) => `${s.reference} (${s.reason})`).join(', ')}`
            : undefined,
          life: 8000,
        });
      },
      error: (error: HttpErrorResponse) =>
        this.messages.add({
          severity: 'error',
          summary: 'Nicht gespeichert',
          detail: claimError(error, 'Die Sammelaktion ist fehlgeschlagen.'),
          life: 8000,
        }),
    });
  }

  /** Exportiert die Auswahl, ohne Auswahl die gefilterte Liste. */
  exportCsv(): void {
    const rows = this.selection().length ? this.selection() : this.visible();
    if (rows.length) {
      this.claims.exportCsv(rows.map((row) => row.id));
    }
  }
}
