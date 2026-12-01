import { InjectionToken } from '@angular/core';
import {
  confirmSignIn,
  fetchAuthSession,
  getCurrentUser,
  setUpTOTP,
  signIn,
  signOut,
  updateMFAPreference,
  updatePassword,
  verifyTOTPSetup,
} from 'aws-amplify/auth';

function createAmplifyAuth() {
  return {
    signIn,
    confirmSignIn,
    signOut,
    getCurrentUser,
    fetchAuthSession,
    setUpTOTP,
    verifyTOTPSetup,
    updateMFAPreference,
    updatePassword,
  };
}

/** The Amplify Auth functions we use, behind a token so tests can swap in fakes. */
export type AmplifyAuth = ReturnType<typeof createAmplifyAuth>;

export const AMPLIFY_AUTH = new InjectionToken<AmplifyAuth>('AMPLIFY_AUTH', {
  providedIn: 'root',
  factory: createAmplifyAuth,
});
