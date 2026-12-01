import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService, AuthStep } from './auth.service';

/** Signed-in users only. */
export const authGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  return auth.isSignedIn() || inject(Router).createUrlTree(['/login']);
};

/** Members of the `admins` group only (the API enforces this too). */
export const adminGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (!auth.isSignedIn()) return router.createUrlTree(['/login']);
  return auth.isAdmin() || router.createUrlTree(['/dashboard']);
};

/** Login pages: send signed-in users to the dashboard. */
export const guestGuard: CanActivateFn = () => {
  const auth = inject(AuthService);
  return !auth.isSignedIn() || inject(Router).createUrlTree(['/dashboard']);
};

/** Mid-login pages (/new-password, /mfa) need a matching pending step. */
export function stepGuard(...steps: AuthStep[]): CanActivateFn {
  return () => {
    const step = inject(AuthService).step();
    return (step !== null && steps.includes(step)) || inject(Router).createUrlTree(['/login']);
  };
}

export function routeForStep(step: AuthStep): string {
  switch (step) {
    case 'NEW_PASSWORD':
      return '/new-password';
    case 'TOTP_SETUP':
    case 'TOTP_CODE':
      return '/mfa';
    case 'SIGNED_IN':
      return '/dashboard';
  }
}
