import { Routes } from '@angular/router';
import { adminGuard, authGuard, guestGuard, stepGuard } from './core/guards';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
  {
    path: 'login',
    title: 'Sign in',
    canActivate: [guestGuard],
    loadComponent: () => import('./pages/login').then((m) => m.Login),
  },
  {
    path: 'new-password',
    title: 'New password',
    canActivate: [stepGuard('NEW_PASSWORD')],
    loadComponent: () => import('./pages/new-password').then((m) => m.NewPassword),
  },
  {
    path: 'mfa',
    title: 'Authenticator code',
    canActivate: [stepGuard('TOTP_SETUP', 'TOTP_CODE')],
    loadComponent: () => import('./pages/mfa').then((m) => m.Mfa),
  },
  {
    path: 'dashboard',
    title: 'Today',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/dashboard').then((m) => m.Dashboard),
  },
  {
    path: 'history',
    title: 'History',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/history').then((m) => m.History),
  },
  {
    path: 'settings',
    title: 'Settings',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/settings').then((m) => m.Settings),
  },
  {
    path: 'admin',
    title: 'Daily report',
    canActivate: [adminGuard],
    loadComponent: () => import('./pages/admin').then((m) => m.Admin),
  },
  { path: '**', redirectTo: 'dashboard' },
];
