import { Injectable, computed, effect, inject, signal, untracked } from '@angular/core';
import { AuthService } from './auth.service';
import { ClaimService } from './claim.service';
import { FeatureKey, FeatureService } from './feature.service';

/** Alle fünf Minuten nachsehen, ob neue Abrechnungen eingegangen sind. */
const REFRESH_MS = 5 * 60 * 1000;

/**
 * Der Zähler am Reiter "Abrechnungen": wie viele eingereichte Abrechnungen
 * noch niemand übernommen hat. Nur für Geschäftsstelle und Administratoren,
 * und nur, solange die Abrechnung freigeschaltet ist.
 */
@Injectable({ providedIn: 'root' })
export class ClaimCountService {
  private auth = inject(AuthService);
  private features = inject(FeatureService);
  private claims = inject(ClaimService);

  /** Ob es den Reiter überhaupt gibt. */
  readonly active = computed(
    () => this.auth.isOfficeOrAbove() && this.features.isEnabled(FeatureKey.claim),
  );
  readonly pending = signal(0);

  constructor() {
    effect((onCleanup) => {
      if (!this.active()) {
        this.pending.set(0);
        return;
      }
      untracked(() => this.refresh());
      const timer = setInterval(() => this.refresh(), REFRESH_MS);
      onCleanup(() => clearInterval(timer));
    });
  }

  refresh(): void {
    if (!this.active()) {
      return;
    }
    this.claims.pendingCount().subscribe({
      next: (count) => this.pending.set(count.submitted),
      // Der Zähler ist nur ein Hinweis; die Seite selbst meldet Fehler.
      error: () => undefined,
    });
  }
}
