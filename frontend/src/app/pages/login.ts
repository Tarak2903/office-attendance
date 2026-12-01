import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router } from '@angular/router';
import { authErrorMessage } from '../core/auth-errors';
import { AuthService } from '../core/auth.service';
import { ConfigService } from '../core/config.service';
import { routeForStep } from '../core/guards';

@Component({
  selector: 'app-login',
  imports: [ReactiveFormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="auth-page">
      <section class="card auth-card" aria-labelledby="login-title">
        <p class="brand-mark" aria-hidden="true">◷</p>
        <h1 id="login-title">Sign in</h1>
        <p class="muted">{{ appName }}</p>
        <form [formGroup]="form" (ngSubmit)="submit()" novalidate>
          <label for="username">User ID</label>
          <input
            id="username"
            formControlName="username"
            autocomplete="username"
            autocapitalize="none"
            spellcheck="false"
            required
          />
          <label for="password">Password</label>
          <input
            id="password"
            type="password"
            formControlName="password"
            autocomplete="current-password"
            required
          />
          @if (error()) {
            <p class="alert alert-error" role="alert">{{ error() }}</p>
          }
          <button class="btn btn-primary btn-block" type="submit" [disabled]="busy()">
            {{ busy() ? 'Signing in…' : 'Continue' }}
          </button>
        </form>
        <p class="muted small">Forgot your password or lost your phone? Ask your admin.</p>
      </section>
    </main>
  `,
})
export class Login {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  protected readonly appName = inject(ConfigService).config.appName;
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly form = inject(FormBuilder).nonNullable.group({
    username: ['', Validators.required],
    password: ['', Validators.required],
  });

  protected async submit(): Promise<void> {
    if (this.form.invalid) {
      this.error.set('Enter your user ID and password.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      const { username, password } = this.form.getRawValue();
      const step = await this.auth.signIn(username, password);
      await this.router.navigateByUrl(routeForStep(step));
    } catch (err) {
      this.error.set(authErrorMessage(err));
      this.form.controls.password.reset();
    } finally {
      this.busy.set(false);
    }
  }
}
