import { TestBed } from '@angular/core/testing';
import { Router, UrlTree, provideRouter } from '@angular/router';
import { AMPLIFY_AUTH } from './amplify-auth';
import { AuthService } from './auth.service';
import { ConfigService } from './config.service';
import { adminGuard, authGuard, guestGuard, routeForStep, stepGuard } from './guards';
import { TEST_CONFIG, fakeAmplify, session, step } from '../testing';

describe('guards', () => {
  let amplify: ReturnType<typeof fakeAmplify>;
  let auth: AuthService;

  const run = (guard: typeof authGuard) =>
    TestBed.runInInjectionContext(() => guard({} as never, {} as never));
  const url = (result: unknown) =>
    result instanceof UrlTree ? TestBed.inject(Router).serializeUrl(result) : result;

  beforeEach(() => {
    amplify = fakeAmplify();
    TestBed.configureTestingModule({
      providers: [provideRouter([]), { provide: AMPLIFY_AUTH, useValue: amplify }],
    });
    TestBed.inject(ConfigService).setForTesting(TEST_CONFIG);
    auth = TestBed.inject(AuthService);
  });

  async function signInAs(groups: string[]) {
    amplify.signIn.mockResolvedValue(step('DONE'));
    amplify.fetchAuthSession.mockResolvedValue(session('u', groups));
    await auth.signIn('u', 'pw');
  }

  it('signed-out users are sent to /login', () => {
    expect(url(run(authGuard))).toBe('/login');
    expect(url(run(adminGuard))).toBe('/login');
    expect(run(guestGuard)).toBe(true);
  });

  it('regular users can use the app but not the admin page', async () => {
    await signInAs([]);
    expect(run(authGuard)).toBe(true);
    expect(url(run(adminGuard))).toBe('/dashboard');
    expect(url(run(guestGuard))).toBe('/dashboard');
  });

  it('admins can open the admin page', async () => {
    await signInAs(['admins']);
    expect(run(adminGuard)).toBe(true);
  });

  it('step pages need a matching pending step', async () => {
    expect(url(run(stepGuard('TOTP_CODE')))).toBe('/login');
    amplify.signIn.mockResolvedValue(step('CONFIRM_SIGN_IN_WITH_TOTP_CODE'));
    await auth.signIn('u', 'pw');
    expect(run(stepGuard('TOTP_SETUP', 'TOTP_CODE'))).toBe(true);
    expect(url(run(stepGuard('NEW_PASSWORD')))).toBe('/login');
  });

  it('routeForStep maps every step', () => {
    expect(routeForStep('NEW_PASSWORD')).toBe('/new-password');
    expect(routeForStep('TOTP_SETUP')).toBe('/mfa');
    expect(routeForStep('TOTP_CODE')).toBe('/mfa');
    expect(routeForStep('SIGNED_IN')).toBe('/dashboard');
  });
});
