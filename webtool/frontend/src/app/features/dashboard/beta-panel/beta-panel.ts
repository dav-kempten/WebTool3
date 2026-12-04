import { Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { CardModule } from 'primeng/card';
import { ToggleSwitchModule } from 'primeng/toggleswitch';
import { FeatureService } from '../../../core/services/feature.service';

/**
 * Die Schalter der Funktionen im Beta-Test, nur für den Administrator auf dem
 * Dashboard. Ein Schalter gilt sofort für alle Nutzer.
 */
@Component({
  selector: 'avk-beta-panel',
  standalone: true,
  imports: [FormsModule, CardModule, ToggleSwitchModule],
  templateUrl: './beta-panel.html',
  styleUrl: './beta-panel.scss',
})
export class BetaPanel {
  private service = inject(FeatureService);

  readonly features = this.service.features;
  readonly saving = this.service.saving;
  readonly failed = this.service.failed;

  switch(key: string, enabled: boolean): void {
    this.service.switch(key, enabled);
  }
}
