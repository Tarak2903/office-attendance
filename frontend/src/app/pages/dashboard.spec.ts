import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { AMPLIFY_AUTH } from '../core/amplify-auth';
import { AttendanceApi, AttendanceRecord } from '../core/attendance-api';
import { ConfigService } from '../core/config.service';
import { TEST_CONFIG, fakeAmplify } from '../testing';
import { Dashboard, actionFor } from './dashboard';

const NOT_IN: AttendanceRecord = { status: 'NOT_SIGNED_IN', workDate: '2026-12-01' };
const IN: AttendanceRecord = { status: 'SIGNED_IN', workDate: '2026-12-01', signInAt: '2026-12-01T03:42:00Z' };
const OUT: AttendanceRecord = {
  ...IN,
  status: 'SIGNED_OUT',
  signOutAt: '2026-12-01T12:15:00Z',
  workedMinutes: 513,
};

describe('actionFor', () => {
  it('maps status to the primary action', () => {
    expect(actionFor(null)).toBe('sign-in');
    expect(actionFor(NOT_IN)).toBe('sign-in');
    expect(actionFor(IN)).toBe('sign-out');
    expect(actionFor(OUT)).toBe('done');
  });
});

describe('Dashboard', () => {
  let api: { today: ReturnType<typeof vi.fn>; signIn: ReturnType<typeof vi.fn>; signOut: ReturnType<typeof vi.fn> };

  async function render(initial: AttendanceRecord) {
    api.today.mockResolvedValue(initial);
    const fixture = TestBed.createComponent(Dashboard);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    const button = () => fixture.nativeElement.querySelector('[data-testid="primary-action"]') as HTMLButtonElement;
    const text = () => (fixture.nativeElement as HTMLElement).textContent ?? '';
    return { fixture, button, text };
  }

  beforeEach(() => {
    api = { today: vi.fn(), signIn: vi.fn(), signOut: vi.fn() };
    TestBed.configureTestingModule({
      providers: [
        { provide: AttendanceApi, useValue: api },
        { provide: AMPLIFY_AUTH, useValue: fakeAmplify() },
      ],
    });
    TestBed.inject(ConfigService).setForTesting(TEST_CONFIG);
  });

  it('shows "Sign in" before signing in, then "Sign out"', async () => {
    const { fixture, button, text } = await render(NOT_IN);
    expect(button().textContent?.trim()).toBe('Sign in');
    expect(button().disabled).toBe(false);
    expect(text()).toContain('Not signed in');

    api.signIn.mockResolvedValue(IN);
    button().click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(api.signIn).toHaveBeenCalledTimes(1);
    expect(button().textContent?.trim()).toBe('Sign out');
    expect(text()).toContain('Signed in at 09:12');
  });

  it('signing out leads to a disabled "Done for today"', async () => {
    const { fixture, button, text } = await render(IN);
    api.signOut.mockResolvedValue(OUT);
    button().click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(button().textContent?.trim()).toBe('Done for today');
    expect(button().disabled).toBe(true);
    expect(text()).toContain('8h 33m');
  });

  it('shows the server message on 409 and refreshes status', async () => {
    const { fixture, button, text } = await render(NOT_IN);
    api.signIn.mockRejectedValue(
      new HttpErrorResponse({
        status: 409,
        error: { error: { code: 'ALREADY_SIGNED_IN', message: 'You already signed in at 09:12.' } },
      }),
    );
    api.today.mockResolvedValue(IN);
    button().click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(text()).toContain('You already signed in at 09:12.');
    expect(button().textContent?.trim()).toBe('Sign out');
  });
});
