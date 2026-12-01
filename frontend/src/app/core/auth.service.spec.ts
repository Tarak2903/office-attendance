import { TestBed } from '@angular/core/testing';
import { AMPLIFY_AUTH } from './amplify-auth';
import { AuthService } from './auth.service';
import { authErrorMessage } from './auth-errors';
import { ConfigService } from './config.service';
import { TEST_CONFIG, fakeAmplify, session, step } from '../testing';

describe('AuthService', () => {
  let amplify: ReturnType<typeof fakeAmplify>;
  let auth: AuthService;

  beforeEach(() => {
    amplify = fakeAmplify();
    TestBed.configureTestingModule({ providers: [{ provide: AMPLIFY_AUTH, useValue: amplify }] });
    TestBed.inject(ConfigService).setForTesting(TEST_CONFIG);
    auth = TestBed.inject(AuthService);
  });

  it('DONE signs the user in and reads groups from the access token', async () => {
    amplify.signIn.mockResolvedValue(step('DONE'));
    amplify.fetchAuthSession.mockResolvedValue(session('boss', ['admins']));
    expect(await auth.signIn(' boss ', 'pw')).toBe('SIGNED_IN');
    expect(amplify.signIn).toHaveBeenCalledWith({ username: 'boss', password: 'pw' });
    expect(auth.user()).toEqual({ username: 'boss', groups: ['admins'] });
    expect(auth.isAdmin()).toBe(true);
    expect(auth.step()).toBeNull();
  });

  it('maps the new-password challenge', async () => {
    amplify.signIn.mockResolvedValue(step('CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED'));
    expect(await auth.signIn('alice', 'temp')).toBe('NEW_PASSWORD');
    expect(auth.step()).toBe('NEW_PASSWORD');
    expect(auth.isSignedIn()).toBe(false);
  });

  it('auto-selects TOTP when Cognito asks to choose an MFA type, then shows setup', async () => {
    const details = {
      sharedSecret: 'ABCDEFGHIJKLMNOP',
      getSetupUri: vi.fn().mockReturnValue(new URL('otpauth://totp/Office:alice?secret=ABCD')),
    };
    amplify.confirmSignIn
      .mockResolvedValueOnce(step('CONTINUE_SIGN_IN_WITH_MFA_SETUP_SELECTION'))
      .mockResolvedValueOnce(step('CONTINUE_SIGN_IN_WITH_TOTP_SETUP', { totpSetupDetails: details }));
    amplify.signIn.mockResolvedValue(step('CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED'));

    await auth.signIn('alice', 'temp');
    expect(await auth.confirm('NewPassword#2026')).toBe('TOTP_SETUP');

    expect(amplify.confirmSignIn).toHaveBeenNthCalledWith(1, { challengeResponse: 'NewPassword#2026' });
    expect(amplify.confirmSignIn).toHaveBeenNthCalledWith(2, { challengeResponse: 'TOTP' });
    expect(details.getSetupUri).toHaveBeenCalledWith('Office Attendance', 'alice');
    expect(auth.totpSetup()).toEqual({
      uri: 'otpauth://totp/Office:alice?secret=ABCD',
      secret: 'ABCDEFGHIJKLMNOP',
    });
  });

  it('maps the TOTP code challenge and finishes on DONE', async () => {
    amplify.signIn.mockResolvedValue(step('CONFIRM_SIGN_IN_WITH_TOTP_CODE'));
    expect(await auth.signIn('alice', 'pw')).toBe('TOTP_CODE');
    amplify.confirmSignIn.mockResolvedValue(step('DONE'));
    expect(await auth.confirm(' 123456 ')).toBe('SIGNED_IN');
    expect(amplify.confirmSignIn).toHaveBeenCalledWith({ challengeResponse: '123456' });
    expect(auth.user()?.username).toBe('alice');
  });

  it('rejects steps it does not support', async () => {
    amplify.signIn.mockResolvedValue(step('CONFIRM_SIGN_IN_WITH_SMS_CODE'));
    await expect(auth.signIn('alice', 'pw')).rejects.toThrow(/Unsupported/);
  });

  it('treats an existing session as signed in', async () => {
    amplify.signIn.mockRejectedValue(Object.assign(new Error('x'), { name: 'UserAlreadyAuthenticatedException' }));
    expect(await auth.signIn('alice', 'pw')).toBe('SIGNED_IN');
  });

  it('propagates other sign-in errors', async () => {
    amplify.signIn.mockRejectedValue(Object.assign(new Error('x'), { name: 'NotAuthorizedException' }));
    await expect(auth.signIn('alice', 'bad')).rejects.toMatchObject({ name: 'NotAuthorizedException' });
  });

  it('restore() sets the user when a session exists and clears it otherwise', async () => {
    amplify.getCurrentUser.mockResolvedValue({ username: 'alice' });
    await auth.restore();
    expect(auth.isSignedIn()).toBe(true);
    amplify.getCurrentUser.mockRejectedValue(new Error('no session'));
    await auth.restore();
    expect(auth.isSignedIn()).toBe(false);
  });

  it('signOut clears local state even if Amplify fails', async () => {
    amplify.signIn.mockResolvedValue(step('DONE'));
    await auth.signIn('alice', 'pw');
    amplify.signOut.mockRejectedValue(new Error('offline'));
    await expect(auth.signOut()).rejects.toThrow();
    expect(auth.user()).toBeNull();
  });

  it('getAccessToken returns the token or null', async () => {
    expect(await auth.getAccessToken()).toBe('access-token');
    amplify.fetchAuthSession.mockRejectedValue(new Error('x'));
    expect(await auth.getAccessToken()).toBeNull();
  });

  it('re-enrols a new phone and makes TOTP preferred', async () => {
    amplify.signIn.mockResolvedValue(step('DONE'));
    await auth.signIn('alice', 'pw');
    amplify.setUpTOTP.mockResolvedValue({
      sharedSecret: 'SECRET',
      getSetupUri: () => new URL('otpauth://totp/x?secret=SECRET'),
    });
    expect(await auth.startTotpEnrolment()).toEqual({ uri: 'otpauth://totp/x?secret=SECRET', secret: 'SECRET' });
    await auth.finishTotpEnrolment('654321');
    expect(amplify.verifyTOTPSetup).toHaveBeenCalledWith({ code: '654321' });
    expect(amplify.updateMFAPreference).toHaveBeenCalledWith({ totp: 'PREFERRED' });
    await auth.changePassword('old', 'new');
    expect(amplify.updatePassword).toHaveBeenCalledWith({ oldPassword: 'old', newPassword: 'new' });
  });
});

describe('authErrorMessage', () => {
  const err = (name: string, message = '') => Object.assign(new Error(message), { name });
  it.each([
    [err('NotAuthorizedException', 'Incorrect username or password.'), /Incorrect user ID/],
    [err('NotAuthorizedException', 'User is disabled.'), /disabled/],
    [err('NotAuthorizedException', 'Password attempts exceeded'), /Too many/],
    [err('NotAuthorizedException', 'Invalid session for the user, session is expired.'), /expired/],
    [err('UserNotFoundException'), /Incorrect user ID/],
    [err('CodeMismatchException'), /didn't match/],
    [err('ExpiredCodeException'), /expired/],
    [err('InvalidPasswordException', 'Password not long enough'), /not long enough/],
    [err('LimitExceededException'), /Too many/],
    [err('PasswordResetRequiredException'), /reset/],
    [err('NetworkError'), /Network/],
    [null, /Something went wrong/],
  ])('%#', (e, expected) => {
    expect(authErrorMessage(e)).toMatch(expected);
  });
});
