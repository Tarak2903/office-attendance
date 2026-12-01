import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AMPLIFY_AUTH } from './amplify-auth';
import { authInterceptor, isApiRequest } from './auth.interceptor';
import { ConfigService } from './config.service';
import { TEST_CONFIG, fakeAmplify } from '../testing';

const API = TEST_CONFIG.apiUrl;
const TODAY = `${API}/attendance/today`;

describe('authInterceptor', () => {
  let amplify: ReturnType<typeof fakeAmplify>;
  let http: HttpClient;
  let ctrl: HttpTestingController;

  beforeEach(() => {
    amplify = fakeAmplify();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: AMPLIFY_AUTH, useValue: amplify },
      ],
    });
    TestBed.inject(ConfigService).setForTesting(TEST_CONFIG);
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
  });

  afterEach(() => ctrl.verify());

  const flushTick = () => new Promise((r) => setTimeout(r, 0));

  it('adds the bearer token to API requests', async () => {
    const res = firstValueFrom(http.get(TODAY));
    await flushTick();
    const req = ctrl.expectOne(TODAY);
    expect(req.request.headers.get('Authorization')).toBe('Bearer access-token');
    req.flush({ status: 'NOT_SIGNED_IN' });
    await res;
  });

  it('never sends the token to other URLs', async () => {
    const res = firstValueFrom(http.get('/config.json'));
    const req = ctrl.expectOne('/config.json');
    expect(req.request.headers.has('Authorization')).toBe(false);
    req.flush({});
    await res;
  });

  it('isApiRequest only matches the configured API base', () => {
    expect(isApiRequest(TODAY, API)).toBe(true);
    expect(isApiRequest(API, `${API}/`)).toBe(true);
    expect(isApiRequest('https://api.example.on.aws.evil.com/api/x', API)).toBe(false);
    expect(isApiRequest('https://evil.example/api/attendance/today', API)).toBe(false);
    expect(isApiRequest(`${API}ary`, API)).toBe(false);
    expect(isApiRequest('/api/attendance/today', '')).toBe(false);
  });

  it('sends no header when there is no session', async () => {
    amplify.fetchAuthSession.mockResolvedValue({ tokens: undefined });
    const res = firstValueFrom(http.get(TODAY));
    await flushTick();
    const req = ctrl.expectOne(TODAY);
    expect(req.request.headers.has('Authorization')).toBe(false);
    req.flush({});
    await res;
  });

  it('signs out and goes to /login on 401', async () => {
    const nav = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const res = firstValueFrom(http.get(TODAY)).catch((e) => e);
    await flushTick();
    ctrl.expectOne(TODAY).flush({}, { status: 401, statusText: 'Unauthorized' });
    expect((await res).status).toBe(401);
    await flushTick();
    expect(amplify.signOut).toHaveBeenCalled();
    expect(nav).toHaveBeenCalledWith('/login');
  });

  it('does not sign out on other errors', async () => {
    const url = `${API}/attendance/sign-in`;
    const res = firstValueFrom(http.post(url, {})).catch((e) => e);
    await flushTick();
    ctrl.expectOne(url).flush({}, { status: 409, statusText: 'Conflict' });
    expect((await res).status).toBe(409);
    expect(amplify.signOut).not.toHaveBeenCalled();
  });
});
