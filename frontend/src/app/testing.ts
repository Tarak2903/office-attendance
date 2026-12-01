import { vi } from 'vitest';
import { AppConfig } from './core/config.service';

export const TEST_CONFIG: AppConfig = {
  region: 'ap-south-1',
  userPoolId: 'ap-south-1_TEST',
  userPoolClientId: 'client',
  apiUrl: 'https://api.example.on.aws/api',
  appName: 'Office Attendance',
  officeTz: 'Asia/Kolkata',
};

export function session(username = 'alice', groups: string[] = [], token = 'access-token') {
  return {
    tokens: {
      accessToken: {
        payload: { username, 'cognito:groups': groups },
        toString: () => token,
      },
    },
  };
}

export function fakeAmplify() {
  return {
    signIn: vi.fn(),
    confirmSignIn: vi.fn(),
    signOut: vi.fn().mockResolvedValue(undefined),
    getCurrentUser: vi.fn(),
    fetchAuthSession: vi.fn().mockResolvedValue(session()),
    setUpTOTP: vi.fn(),
    verifyTOTPSetup: vi.fn().mockResolvedValue(undefined),
    updateMFAPreference: vi.fn().mockResolvedValue(undefined),
    updatePassword: vi.fn().mockResolvedValue(undefined),
  };
}

export function step(signInStep: string, extra: Record<string, unknown> = {}) {
  return { isSignedIn: signInStep === 'DONE', nextStep: { signInStep, ...extra } };
}
