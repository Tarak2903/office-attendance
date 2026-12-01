/** Turns Cognito/Amplify errors into messages people can act on. */
export function authErrorMessage(err: unknown): string {
  const name = (err as { name?: string } | null)?.name ?? '';
  const message = (err as { message?: string } | null)?.message ?? '';
  switch (name) {
    case 'NotAuthorizedException':
      if (/disabled/i.test(message)) return 'Your account is disabled. Please contact your admin.';
      if (/attempts exceeded/i.test(message)) {
        return 'Too many failed attempts. Please wait a few minutes and try again.';
      }
      if (/session/i.test(message)) return 'Your sign-in session expired. Please start again.';
      return 'Incorrect user ID or password.';
    case 'UserNotFoundException':
      return 'Incorrect user ID or password.';
    case 'PasswordResetRequiredException':
      return 'You need to reset your password. Please contact your admin.';
    case 'CodeMismatchException':
    case 'EnableSoftwareTokenMFAException':
      return "That code didn't match. Check the time on your phone and try the newest code.";
    case 'ExpiredCodeException':
      return 'That code has expired. Enter the newest code from your authenticator app.';
    case 'InvalidPasswordException':
      return message || 'That password does not meet the rules.';
    case 'LimitExceededException':
    case 'TooManyRequestsException':
    case 'TooManyFailedAttemptsException':
      return 'Too many attempts. Please wait a few minutes and try again.';
    case 'NetworkError':
      return 'Network problem. Check your connection and try again.';
    default:
      return 'Something went wrong. Please try again.';
  }
}
