import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { AuthService } from './auth.service';
import { ConfigService } from './config.service';

/** True only for calls to our own API base URL, so tokens never go to any other host. */
export function isApiRequest(url: string, apiUrl: string): boolean {
  const base = apiUrl.replace(/\/+$/, '');
  return !!base && (url === base || url.startsWith(`${base}/`));
}

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const apiUrl = inject(ConfigService).loaded()?.apiUrl ?? '';
  if (!isApiRequest(req.url, apiUrl)) return next(req);
  const auth = inject(AuthService);
  const router = inject(Router);
  return from(auth.getAccessToken()).pipe(
    switchMap((token) =>
      next(token ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req),
    ),
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse && err.status === 401) {
        void auth.signOut().finally(() => router.navigateByUrl('/login'));
      }
      return throwError(() => err);
    }),
  );
};
