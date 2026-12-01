import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { authErrorMessage } from '../core/auth-errors';
import { AuthService } from '../core/auth.service';
import { routeForStep } from '../core/guards';
import { PasswordRules, checkPassword } from '../shared/password-rules';

@Component({
  selector: 'app-new-password',
  imports: [ReactiveFormsModule, RouterLink, PasswordRules],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="auth-page">
      <section class="card auth-card" aria-labelledby="np-title">
        <h1 id="np-title">Choose a new password</h1>
        <p class="muted">Your temporary password worked. Now pick one only you know.</p>
        <form [formGroup]="form" (ngSubmit)="submit()" novalidate>
          <label for="new-password">New password</label>
          <input
            id="new-password"
            type="password"
            formControlName="password"
            autocomplete="new-password"
            aria-describedby="pw-rules"
          />
          <label for="confirm-password">Confirm new password</label>
          <input
            id="confirm-password"
            type="password"
            formControlName="confirm"
            autocomplete="new-password"
          />
          <app-password-rules id="pw-rules" [password]="value().password" [confirm]="value().confirm" />
          @if (error()) {
            <p class="alert alert-error" role="alert">{{ error() }}</p>
          }
          <button class="btn btn-primary btn-block" type="submit" [disabled]="busy() || !valid()">
            {{ busy() ? 'Saving…' : 'Save and continue' }}
          </button>
        </form>
        <p class="small"><a routerLink="/login">Start again</a></p>
      </section>
    </main>
  `,
})
export class NewPassword {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly form = inject(FormBuilder).nonNullable.group({ password: '', confirm: '' });
  protected readonly value = toSignal(this.form.valueChanges, {
    initialValue: this.form.getRawValue(),
  }) as () => { password: string; confirm: string };
  protected readonly valid = computed(() =>
    checkPassword(this.value().password ?? '', this.value().confirm ?? '').every((r) => r.ok),
  );

  protected async submit(): Promise<void> {
    if (!this.valid()) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const step = await this.auth.confirm(this.form.getRawValue().password);
      await this.router.navigateByUrl(routeForStep(step));
    } catch (err) {
      this.error.set(authErrorMessage(err));
    } finally {
      this.busy.set(false);
    }
  }
}
