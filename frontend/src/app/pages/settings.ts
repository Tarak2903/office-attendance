import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, FormsModule, ReactiveFormsModule } from '@angular/forms';
import { authErrorMessage } from '../core/auth-errors';
import { AuthService, TotpSetup } from '../core/auth.service';
import { CodeInput } from '../shared/code-input';
import { PasswordRules, checkPassword } from '../shared/password-rules';
import { TotpQr } from '../shared/totp-qr';

@Component({
  selector: 'app-settings',
  imports: [FormsModule, ReactiveFormsModule, CodeInput, TotpQr, PasswordRules],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="page" aria-labelledby="settings-title">
      <header class="page-head">
        <h1 id="settings-title">Settings</h1>
      </header>

      <div class="card section" aria-labelledby="phone-title">
        <h2 id="phone-title">Move to a new phone</h2>
        <p class="muted">
          Have your new phone ready. After this, codes from the old phone will stop working.
          Lost your phone and can't sign in? Ask your admin to reset your authenticator.
        </p>
        @if (setup(); as s) {
          <app-totp-qr [uri]="s.uri" [secret]="s.secret" />
          <form (ngSubmit)="finishPhone()" novalidate>
            <app-code-input id="new-phone-code" [(value)]="code" />
            <div class="row">
              <button class="btn btn-primary" type="submit" [disabled]="phoneBusy() || code().length !== 6">
                Verify new phone
              </button>
              <button class="btn btn-ghost" type="button" (click)="cancelPhone()">Cancel</button>
            </div>
          </form>
        } @else {
          <button class="btn btn-primary" type="button" (click)="startPhone()" [disabled]="phoneBusy()">
            Set up new phone
          </button>
        }
        <div aria-live="polite">
          @if (phoneError()) { <p class="alert alert-error" role="alert">{{ phoneError() }}</p> }
          @if (phoneDone()) { <p class="alert alert-ok">Your new phone is set up.</p> }
        </div>
      </div>

      <div class="card section" aria-labelledby="pw-title">
        <h2 id="pw-title">Change password</h2>
        <form [formGroup]="pwForm" (ngSubmit)="changePassword()" novalidate>
          <label for="old-password">Current password</label>
          <input id="old-password" type="password" formControlName="old" autocomplete="current-password" />
          <label for="new-pw">New password</label>
          <input id="new-pw" type="password" formControlName="password" autocomplete="new-password" />
          <label for="confirm-pw">Confirm new password</label>
          <input id="confirm-pw" type="password" formControlName="confirm" autocomplete="new-password" />
          <app-password-rules [password]="pw().password" [confirm]="pw().confirm" />
          <button class="btn btn-primary" type="submit" [disabled]="pwBusy() || !pwValid()">Change password</button>
        </form>
        <div aria-live="polite">
          @if (pwError()) { <p class="alert alert-error" role="alert">{{ pwError() }}</p> }
          @if (pwDone()) { <p class="alert alert-ok">Password changed.</p> }
        </div>
      </div>
    </section>
  `,
})
export class Settings {
  private readonly auth = inject(AuthService);

  protected readonly setup = signal<TotpSetup | null>(null);
  protected readonly code = signal('');
  protected readonly phoneBusy = signal(false);
  protected readonly phoneError = signal('');
  protected readonly phoneDone = signal(false);

  protected readonly pwForm = inject(FormBuilder).nonNullable.group({ old: '', password: '', confirm: '' });
  protected readonly pw = toSignal(this.pwForm.valueChanges, {
    initialValue: this.pwForm.getRawValue(),
  }) as () => { old: string; password: string; confirm: string };
  protected readonly pwValid = computed(
    () => !!this.pw().old && checkPassword(this.pw().password ?? '', this.pw().confirm ?? '').every((r) => r.ok),
  );
  protected readonly pwBusy = signal(false);
  protected readonly pwError = signal('');
  protected readonly pwDone = signal(false);

  protected async startPhone(): Promise<void> {
    this.phoneBusy.set(true);
    this.phoneError.set('');
    this.phoneDone.set(false);
    try {
      this.setup.set(await this.auth.startTotpEnrolment());
    } catch (err) {
      this.phoneError.set(authErrorMessage(err));
    } finally {
      this.phoneBusy.set(false);
    }
  }

  protected async finishPhone(): Promise<void> {
    this.phoneBusy.set(true);
    this.phoneError.set('');
    try {
      await this.auth.finishTotpEnrolment(this.code());
      this.setup.set(null);
      this.code.set('');
      this.phoneDone.set(true);
    } catch (err) {
      this.phoneError.set(authErrorMessage(err));
    } finally {
      this.phoneBusy.set(false);
    }
  }

  protected cancelPhone(): void {
    this.setup.set(null);
    this.code.set('');
  }

  protected async changePassword(): Promise<void> {
    if (!this.pwValid()) return;
    this.pwBusy.set(true);
    this.pwError.set('');
    this.pwDone.set(false);
    try {
      const { old, password } = this.pwForm.getRawValue();
      await this.auth.changePassword(old, password);
      this.pwForm.reset();
      this.pwDone.set(true);
    } catch (err) {
      this.pwError.set(authErrorMessage(err));
    } finally {
      this.pwBusy.set(false);
    }
  }
}
