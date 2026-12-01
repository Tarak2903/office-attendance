import { Injectable, computed, inject, signal } from '@angular/core';
import type { SignInOutput } from 'aws-amplify/auth';
import { AMPLIFY_AUTH } from './amplify-auth';
import { ConfigService } from './config.service';

/** Where the sign-in state machine is after a call. */
export type AuthStep = 'NEW_PASSWORD' | 'TOTP_SETUP' | 'TOTP_CODE' | 'SIGNED_IN';

export interface SessionUser {
  username: string;
  groups: string[];
}

export interface TotpSetup {
  uri: string;
  secret: string;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly amplify = inject(AMPLIFY_AUTH);
  private readonly configService = inject(ConfigService);

  private readonly _user = signal<SessionUser | null>(null);
  private readonly _step = signal<AuthStep | null>(null);
  private readonly _totpSetup = signal<TotpSetup | null>(null);
  private pendingUsername = '';

  readonly user = this._user.asReadonly();
  /** The step the login flow is waiting on (null when not mid-login). */
  readonly step = this._step.asReadonly();
  readonly totpSetup = this._totpSetup.asReadonly();
  readonly isSignedIn = computed(() => this._user() !== null);
  readonly isAdmin = computed(() => this._user()?.groups.includes('admins') ?? false);

  /** Restore an existing session at startup. Never throws. */
  async restore(): Promise<void> {
    try {
      await this.amplify.getCurrentUser();
      await this.loadUser();
    } catch {
      this._user.set(null);
    }
  }

  async signIn(username: string, password: string): Promise<AuthStep> {
    this.pendingUsername = username.trim();
    try {
      const result = await this.amplify.signIn({ username: this.pendingUsername, password });
      return await this.handle(result);
    } catch (err) {
      if ((err as { name?: string }).name === 'UserAlreadyAuthenticatedException') {
        await this.loadUser();
        return this.finish();
      }
      throw err;
    }
  }

  /** Answer the current challenge (new password or 6-digit code). */
  async confirm(value: string): Promise<AuthStep> {
    const result = await this.amplify.confirmSignIn({ challengeResponse: value.trim() });
    return this.handle(result);
  }

  async signOut(): Promise<void> {
    try {
      await this.amplify.signOut();
    } finally {
      this.reset();
    }
  }

  /** Clear local state only (e.g. after a 401 from the API). */
  reset(): void {
    this._user.set(null);
    this._step.set(null);
    this._totpSetup.set(null);
  }

  async getAccessToken(): Promise<string | null> {
    try {
      const session = await this.amplify.fetchAuthSession();
      return session.tokens?.accessToken?.toString() ?? null;
    } catch {
      return null;
    }
  }

  // --- settings: move to a new phone ---------------------------------------------

  async startTotpEnrolment(): Promise<TotpSetup> {
    const details = await this.amplify.setUpTOTP();
    const username = this._user()?.username ?? '';
    return {
      uri: details.getSetupUri(this.configService.config.appName, username).toString(),
      secret: details.sharedSecret,
    };
  }

  async finishTotpEnrolment(code: string): Promise<void> {
    await this.amplify.verifyTOTPSetup({ code: code.trim() });
    await this.amplify.updateMFAPreference({ totp: 'PREFERRED' });
  }

  async changePassword(oldPassword: string, newPassword: string): Promise<void> {
    await this.amplify.updatePassword({ oldPassword, newPassword });
  }

  // --- internals --------------------------------------------------------------------

  private async handle(result: SignInOutput): Promise<AuthStep> {
    const next = result.nextStep;
    switch (next.signInStep) {
      case 'DONE':
        await this.loadUser();
        return this.finish();
      case 'CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED':
        return this.go('NEW_PASSWORD');
      case 'CONTINUE_SIGN_IN_WITH_MFA_SETUP_SELECTION':
      case 'CONTINUE_SIGN_IN_WITH_MFA_SELECTION':
        // Only authenticator apps are enabled: pick TOTP without asking the user.
        return this.handle(await this.amplify.confirmSignIn({ challengeResponse: 'TOTP' }));
      case 'CONTINUE_SIGN_IN_WITH_TOTP_SETUP':
        this._totpSetup.set({
          uri: next.totpSetupDetails
            .getSetupUri(this.configService.config.appName, this.pendingUsername)
            .toString(),
          secret: next.totpSetupDetails.sharedSecret,
        });
        return this.go('TOTP_SETUP');
      case 'CONFIRM_SIGN_IN_WITH_TOTP_CODE':
        return this.go('TOTP_CODE');
      default:
        throw Object.assign(new Error(`Unsupported sign-in step: ${next.signInStep}`), {
          name: 'UnsupportedStep',
        });
    }
  }

  private go(step: AuthStep): AuthStep {
    this._step.set(step);
    return step;
  }

  private finish(): AuthStep {
    this._step.set(null);
    this._totpSetup.set(null);
    return 'SIGNED_IN';
  }

  private async loadUser(): Promise<void> {
    const session = await this.amplify.fetchAuthSession();
    const payload = session.tokens?.accessToken?.payload ?? {};
    const groups = payload['cognito:groups'];
    this._user.set({
      username: String(payload['username'] ?? ''),
      groups: Array.isArray(groups) ? groups.map(String) : [],
    });
  }
}
