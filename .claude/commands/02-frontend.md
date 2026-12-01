---
description: Phase 2 — Angular frontend with Amplify Auth (password + authenticator-app MFA) and attendance UI
---

Run Phase 2. Branch `phase-2-frontend`. Follow CLAUDE.md §5, §6.
Use the `frontend-design` guidance if available for visual quality.

## 1. Scaffold
`npx @angular/cli@latest new frontend --routing --style=scss --ssr=false --skip-git`
(standalone components, strict mode). Add `aws-amplify` (v6) and `qrcode` (+ types). Add ESLint via
`ng add @angular-eslint/schematics`. Use the Angular version the CLI installs; read its docs if APIs differ.

## 2. Runtime config
`ConfigService` fetches `/config.json` via `provideAppInitializer` and calls
`Amplify.configure({ Auth: { Cognito: { userPoolId, userPoolClientId, loginWith: { username: true } } } })`.
Add `frontend/public/config.example.json`; real `config.json` is generated (gitignored).
`scripts/write-frontend-config.sh <stack-name> <out-path>` reads stack outputs and writes it.

## 3. Auth (core of this phase)
- `AuthService` (signals): `signIn`, `confirm(step, value)`, `signOut`, `currentUser`, `isAdmin`
  (from `cognito:groups` in the access token via `fetchAuthSession`), `getAccessToken`.
- `/login`: username + password form, clear errors (wrong creds, user disabled, too many attempts).
- `/new-password`: shown on `CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED`; password rules shown live.
- `/mfa`: one component, driven by `nextStep.signInStep`:
  - **First login (TOTP setup)** → short instructions ("Install Google Authenticator or Microsoft
    Authenticator, tap +, scan this code"), QR (from `getSetupUri(appName, username)`), the secret in
    monospace with a copy button for manual entry, 6-digit input, then confirm.
    If Cognito returns a setup-selection step, auto-confirm with TOTP — never show a choice.
  - **Every later login** → 6-digit input, autofocus, `inputmode="numeric"`,
    `autocomplete="one-time-code"`, hint "Open your authenticator app".
- `/settings`: "Move to a new phone" (run `setUpTOTP` → show QR → `verifyTOTPSetup` →
  `updateMFAPreference({ totp: 'PREFERRED' })`), and change password. Tell users to contact the
  admin if they lost their phone.
- Guards: `authGuard`, `adminGuard`, `guestGuard`.
- HTTP interceptor adds `Authorization: Bearer <accessToken>` for `/api` requests only;
  on 401 signs out and routes to `/login`.

## 4. Attendance UI
- `/dashboard`: greeting, live clock in `officeTz`, today card (status, sign-in time, sign-out time,
  hours worked), one primary action button with loading + disabled states; handle 409 nicely
  ("You already signed in at 09:12").
- `/history`: date-range picker (default this month), table with date, in, out, hours; total hours.
- `/admin`: date picker, table of all users for that day, count present / signed out; CSV download.
- Shell: top bar with app name, nav, user menu (Settings, Sign out). Responsive down to 360 px.

## 5. Tests and gates
Unit tests for AuthService step mapping (incl. auto-selecting TOTP) (mock Amplify), guards, interceptor, dashboard button state.
Gate: `ng lint`, `ng test --watch=false --browsers=ChromeHeadless` (configure headless Chrome or the
Angular default test runner), `ng build --configuration production`.

## 6. Manual preview (optional)
If Phase 1 is deployed, generate config.json from stack outputs and run `ng serve` with a dev
`proxy.conf.json` that forwards `/api` to the CloudFront URL (so no CORS is ever needed).

Commit, push, open PR.
