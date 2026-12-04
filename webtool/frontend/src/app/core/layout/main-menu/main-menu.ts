import { Component, computed, inject } from '@angular/core';
import { Router, RouterModule } from '@angular/router';
import { MenuItem } from 'primeng/api';
import { MenubarModule } from 'primeng/menubar';
import { SplitButtonModule } from 'primeng/splitbutton';
import { ButtonModule } from 'primeng/button';
import { TooltipModule } from 'primeng/tooltip';
import { AuthService } from '../../services/auth.service';
import { BreadcrumbBar } from '../breadcrumb-bar/breadcrumb-bar';
import { FeatureKey, FeatureService } from '../../services/feature.service';
import { ClaimCountService } from '../../services/claim-count.service';

const NAV_ITEMS: MenuItem[] = [
  { label: 'Dashboard', icon: 'pi pi-home', routerLink: '/dashboard' },
  {
    label: 'Kurse',
    icon: 'pi pi-comments',
    routerLink: '/instructions',
    items: [
      { label: 'Winter', routerLink: '/instructions', fragment: 'winter' },
      { label: 'Sommer', routerLink: '/instructions', fragment: 'summer' },
      { label: 'Indoor', routerLink: '/instructions', fragment: 'indoor' },
    ],
  },
  {
    label: 'Touren',
    icon: 'pi pi-globe',
    routerLink: '/tours',
    items: [
      { label: 'Winter', routerLink: '/tours', fragment: 'winter' },
      { label: 'Sommer', routerLink: '/tours', fragment: 'summer' },
      { label: 'Jugend', routerLink: '/tours', fragment: 'youth' },
    ],
  },
  {
    label: 'Jugend',
    icon: 'pi pi-face-smile',
    routerLink: '/youth',
    items: [
      { label: 'Jugend on Tour', routerLink: '/youth', fragment: 'tours' },
      { label: 'Gruppentermine', routerLink: '/youth', fragment: 'sessions' },
      { label: 'Events', routerLink: '/youth', fragment: 'events' },
    ],
  },
  { label: 'Gruppen', icon: 'pi pi-users', routerLink: '/sessions' },
  { label: 'Events', icon: 'pi pi-bookmark', routerLink: '/events' },
  { label: 'Trainer', icon: 'pi pi-id-card', routerLink: '/trainers' },
];

/**
 * Navigation and, on the right, who is logged in and as what. Logging in
 * happens on the login page (features/login), which shows no menu.
 */
@Component({
  selector: 'avk-main-menu',
  standalone: true,
  imports: [RouterModule, MenubarModule, SplitButtonModule, ButtonModule, TooltipModule, BreadcrumbBar],
  templateUrl: './main-menu.html',
  styleUrl: './main-menu.scss',
})
export class MainMenu {
  private auth = inject(AuthService);
  private router = inject(Router);
  private features = inject(FeatureService);
  private claimCount = inject(ClaimCountService);

  readonly user = this.auth.user;
  readonly isLoggedIn = this.auth.isLoggedIn;
  /** "Trainer", "Geschäftsstelle" or "Administrator" — the role's German label. */
  readonly roleLabel = computed(() => this.user().role ?? '');

  /**
   * The youth section shows only while the "Jugend" switch is on. Right of the
   * dashboard, the office gets "Abrechnungen" with the number nobody has taken yet.
   */
  readonly navItems = computed<MenuItem[]>(() => {
    const youth = this.features.isEnabled(FeatureKey.youth);
    const items = NAV_ITEMS.filter((item) => youth || item.routerLink !== '/youth');
    if (!this.claimCount.active()) {
      return items;
    }
    const pending = this.claimCount.pending();
    const claims: MenuItem = {
      label: 'Abrechnungen',
      icon: 'pi pi-wallet',
      routerLink: '/claims',
      badge: pending > 0 ? String(pending) : undefined,
      title: pending > 0 ? `${pending} eingereicht, noch nicht übernommen` : undefined,
    };
    return [items[0], claims, ...items.slice(1)];
  });

  /** Oben, wer angemeldet ist: auf dem Handy steht der Name sonst nirgends. */
  readonly userMenu = computed<MenuItem[]>(() => [
    {
      label: `${this.user().firstName} ${this.user().lastName}` + (this.roleLabel() ? ` · ${this.roleLabel()}` : ''),
      icon: 'pi pi-id-card',
      disabled: true,
    },
    { separator: true },
    {
      label: 'Mein Profil',
      icon: 'pi pi-user',
      command: () => {
        const id = this.user().id;
        if (id) {
          void this.router.navigate(['/trainers', id]);
        }
      },
    },
  ]);

  logout(): void {
    this.auth.logout(() => void this.router.navigate(['/login']));
  }
}
