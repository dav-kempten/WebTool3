import { Injectable, computed, effect, inject, signal } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { AuthService } from './auth.service';

const JSON_HEADERS = new HttpHeaders({
  Accept: 'application/json',
  'Accept-Language': 'de',
});

const URL = '/api/frontend/features/';

/** A function in beta test, switched on or off for everyone by the administrator. */
export interface Feature {
  key: string;
  name: string;
  description: string;
  enabled: boolean;
}

/** The keys the frontend asks about; the list itself comes from server/features.py. */
export const enum FeatureKey {
  claim = 'claim',
  youth = 'youth',
  groupOnTour = 'group-on-tour',
}

/**
 * Die Schalter der Funktionen im Beta-Test. Sie gelten für alle Nutzer; das
 * Backend lehnt eine abgeschaltete Funktion ebenfalls ab. Geladen wird nach
 * jedem Login, bis dahin gilt jede Funktion als aus.
 */
@Injectable({ providedIn: 'root' })
export class FeatureService {
  private http = inject(HttpClient);
  private auth = inject(AuthService);

  private readonly state = signal<Feature[]>([]);
  readonly features = this.state.asReadonly();
  /** Key of the switch currently being saved, so its toggle can wait. */
  readonly saving = signal<string | null>(null);
  readonly failed = signal('');

  private readonly enabledKeys = computed(
    () => new Set(this.state().filter((f) => f.enabled).map((f) => f.key)),
  );

  constructor() {
    effect(() => {
      if (this.auth.isLoggedIn()) {
        this.load();
      } else {
        this.state.set([]);
      }
    });
  }

  isEnabled(key: FeatureKey | string): boolean {
    return this.enabledKeys().has(key);
  }

  load(): void {
    this.http.get<Feature[]>(URL, { headers: JSON_HEADERS }).subscribe({
      next: (features) => this.state.set(features ?? []),
      error: () => this.state.set([]),
    });
  }

  /** Only the administrator may; the backend answers everyone else with 403. */
  switch(key: string, enabled: boolean): void {
    this.saving.set(key);
    this.failed.set('');
    this.http.patch<Feature>(`${URL}${key}/`, { enabled }, { headers: JSON_HEADERS }).subscribe({
      next: (feature) => {
        this.state.update((list) => list.map((f) => (f.key === feature.key ? feature : f)));
        this.saving.set(null);
      },
      error: () => {
        this.failed.set('Der Schalter konnte nicht gespeichert werden.');
        this.saving.set(null);
        // The toggle already moved; reload so it shows what the server holds.
        this.load();
      },
    });
  }
}
