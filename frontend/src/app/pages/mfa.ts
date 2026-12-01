import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { authErrorMessage } from '../core/auth-errors';
import { AuthService } from '../core/auth.service';
import { routeForStep } from '../core/guards';
import { CodeInput } from '../shared/code-input';
import { TotpQr } from '../shared/totp-qr';

@Component({
  selector: 'app-mfa',
  imports: [FormsModule, RouterLink, CodeInput, TotpQr],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="auth-page">
      <section class="card auth-card" aria-labelledby="mfa-title">
        @if (setup(); as s) {
          <h1 id="mfa-title">Set up your authenticator</h1>
          <ol class="steps">
            <li>Install <b>Google Authenticator</b> or <b>Microsoft Authenticator</b> on your phone.</li>
            <li>In the app tap <b>+</b>, then <b>Scan a QR code</b>.</li>
            <li>Scan this code, then type the 6-digit code the app shows.</li>
          </ol>
          <app-totp-qr [uri]="s.uri" [secret]="s.secret" />
        } @else {
          <h1 id="mfa-title">Enter your code</h1>
          <p class="muted">Open your authenticator app to get your 6-digit code.</p>
        }
        <form (ngSubmit)="submit()" novalidate>
          <app-code-input id="totp-code" [(value)]="code" />
          @if (error()) {
            <p class="alert alert-error" role="alert">{{ error() }}</p>
          }
          <button class="btn btn-primary btn-block" type="submit" [disabled]="busy() || code().length !== 6">
            {{ busy() ? 'Checking…' : 'Verify' }}
          </button>
        </form>
        <p class="small"><a routerLink="/login">Start again</a></p>
      </section>
    </main>
  `,
})
export class Mfa {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  protected readonly setup = computed(() =>
    this.auth.step() === 'TOTP_SETUP' ? this.auth.totpSetup() : null,
  );
  protected readonly code = signal('');
  protected readonly busy = signal(false);
  protected readonly error = signal('');

  protected async submit(): Promise<void> {
    if (this.code().length !== 6) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const step = await this.auth.confirm(this.code());
      await this.router.navigateByUrl(routeForStep(step));
    } catch (err) {
      this.error.set(authErrorMessage(err));
      this.code.set('');
    } finally {
      this.busy.set(false);
    }
  }
}
