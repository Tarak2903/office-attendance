import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { AttendanceApi, AttendanceRecord, apiErrorMessage } from '../core/attendance-api';
import { AuthService } from '../core/auth.service';
import { ConfigService } from '../core/config.service';
import { formatClock, formatLongDate, formatMinutes, formatTime, hourOfDay } from '../core/time';

export type DashboardAction = 'sign-in' | 'sign-out' | 'done';

export function actionFor(record: AttendanceRecord | null): DashboardAction {
  if (!record || record.status === 'NOT_SIGNED_IN') return 'sign-in';
  return record.status === 'SIGNED_IN' ? 'sign-out' : 'done';
}

@Component({
  selector: 'app-dashboard',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="page" aria-labelledby="dash-title">
      <header class="page-head">
        <h1 id="dash-title">{{ greeting() }}, {{ username() }}</h1>
        <p class="muted">{{ longDate() }}</p>
      </header>

      <div class="card today">
        <p class="clock" aria-live="off">
          <time>{{ clock() }}</time>
          <span class="muted small">{{ tz }}</span>
        </p>

        @if (loading()) {
          <p class="muted" role="status">Loading today's status…</p>
        } @else {
          <dl class="stats">
            <div>
              <dt>Status</dt>
              <dd><span class="badge" [attr.data-status]="record()?.status">{{ statusText() }}</span></dd>
            </div>
            <div>
              <dt>Signed in</dt>
              <dd>{{ fmtTime(record()?.signInAt) }}</dd>
            </div>
            <div>
              <dt>Signed out</dt>
              <dd>{{ fmtTime(record()?.signOutAt) }}</dd>
            </div>
            <div>
              <dt>Hours worked</dt>
              <dd>{{ worked() }}</dd>
            </div>
          </dl>

          <button
            type="button"
            class="btn btn-primary btn-xl"
            data-testid="primary-action"
            [disabled]="busy() || action() === 'done'"
            (click)="act()"
          >
            {{ buttonLabel() }}
          </button>
        }

        <div aria-live="polite">
          @if (error()) {
            <p class="alert alert-error" role="alert">{{ error() }}</p>
          }
          @if (notice()) {
            <p class="alert alert-ok">{{ notice() }}</p>
          }
        </div>
      </div>
    </section>
  `,
})
export class Dashboard implements OnInit {
  private readonly api = inject(AttendanceApi);
  private readonly auth = inject(AuthService);
  protected readonly tz = inject(ConfigService).config.officeTz;

  protected readonly now = signal(new Date());
  protected readonly record = signal<AttendanceRecord | null>(null);
  protected readonly loading = signal(true);
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly notice = signal('');

  protected readonly username = computed(() => this.auth.user()?.username ?? '');
  protected readonly clock = computed(() => formatClock(this.now(), this.tz));
  protected readonly longDate = computed(() => formatLongDate(this.now(), this.tz));
  protected readonly greeting = computed(() => {
    const h = hourOfDay(this.now(), this.tz);
    return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
  });
  readonly action = computed(() => actionFor(this.record()));
  protected readonly buttonLabel = computed(() => {
    if (this.busy()) return 'Please wait…';
    return { 'sign-in': 'Sign in', 'sign-out': 'Sign out', done: 'Done for today' }[this.action()];
  });
  protected readonly statusText = computed(() => {
    const s = this.record()?.status ?? 'NOT_SIGNED_IN';
    return { NOT_SIGNED_IN: 'Not signed in', SIGNED_IN: 'At work', SIGNED_OUT: 'Signed out' }[s];
  });
  protected readonly worked = computed(() => {
    const r = this.record();
    if (r?.workedMinutes != null) return formatMinutes(r.workedMinutes);
    if (r?.status === 'SIGNED_IN' && r.signInAt) {
      const mins = Math.max(0, Math.floor((this.now().getTime() - Date.parse(r.signInAt)) / 60000));
      return `${formatMinutes(mins)} so far`;
    }
    return '—';
  });

  constructor() {
    const timer = setInterval(() => this.now.set(new Date()), 1000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  ngOnInit(): void {
    void this.load();
  }

  protected fmtTime(iso: string | null | undefined): string {
    return formatTime(iso, this.tz);
  }

  async load(): Promise<void> {
    this.loading.set(true);
    try {
      this.record.set(await this.api.today());
    } catch (err) {
      this.error.set(apiErrorMessage(err));
    } finally {
      this.loading.set(false);
    }
  }

  async act(): Promise<void> {
    const action = this.action();
    if (action === 'done' || this.busy()) return;
    this.busy.set(true);
    this.error.set('');
    this.notice.set('');
    try {
      const rec = action === 'sign-in' ? await this.api.signIn() : await this.api.signOut();
      this.record.set(rec);
      this.notice.set(
        action === 'sign-in'
          ? `Signed in at ${this.fmtTime(rec.signInAt)}. Have a good day!`
          : `Signed out at ${this.fmtTime(rec.signOutAt)}. See you tomorrow!`,
      );
    } catch (err) {
      this.error.set(apiErrorMessage(err));
      if (err instanceof HttpErrorResponse && err.status === 409) {
        this.record.set(await this.api.today().catch(() => this.record()));
      }
    } finally {
      this.busy.set(false);
    }
  }
}
