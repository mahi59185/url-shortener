import http from 'k6/http';
import { check } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE_URL = (__ENV.BASE_URL || '').replace(/\/+$/, '');
const LINK_COUNT = 100;
const UNKNOWN_SHARE = 0.05;

const measuredRequests = new Counter('measured_redirect_requests');
const measuredErrors = new Rate('measured_redirect_error_rate');
const measuredLatency = new Trend('measured_redirect_latency', true);

if (!BASE_URL) {
  throw new Error('BASE_URL must be set to the Nginx URL.');
}

http.setResponseCallback(
  http.expectedStatuses({ min: 302, max: 302 }, { min: 404, max: 404 }),
);

export const options = {
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'],
  scenarios: {
    warmup: {
      executor: 'constant-arrival-rate',
      exec: 'warmup',
      rate: 2,
      timeUnit: '1s',
      duration: '30s',
      preAllocatedVUs: 2,
      maxVUs: 4,
    },
    redirects: {
      executor: 'constant-arrival-rate',
      exec: 'redirects',
      startTime: '30s',
      rate: 10,
      timeUnit: '1s',
      duration: '2m',
      preAllocatedVUs: 10,
      maxVUs: 20,
    },
  },
  thresholds: {
    checks: ['rate>0.99'],
    dropped_iterations: ['count==0'],
    measured_redirect_error_rate: ['rate<0.01'],
  },
};

function assertStatus(response, expectedStatus, description) {
  const passed = response.status === expectedStatus;
  check(response, {
    [description]: () => passed,
  });
  if (!passed) {
    console.error(
      `${description}: expected ${expectedStatus}, received ${response.status}`,
    );
  }
  return passed;
}

function requestRedirect(data, measure) {
  const useUnknown = Math.random() < UNKNOWN_SHARE;
  const code = useUnknown
    ? data.unknownCode
    : data.codes[Math.floor(Math.random() * data.codes.length)];
  const expectedStatus = useUnknown ? 404 : 302;
  const response = http.get(`${BASE_URL}/${code}`, { redirects: 0 });
  const passed = assertStatus(
    response,
    expectedStatus,
    useUnknown ? 'unknown code returns 404' : 'valid code returns 302',
  );

  if (measure) {
    measuredRequests.add(1);
    measuredErrors.add(!passed);
    measuredLatency.add(response.timings.duration);
  }
}

export function setup() {
  const runId = `${Date.now()}-${Math.floor(Math.random() * 1_000_000_000)}`;
  const email = `loadtest-${runId}@example.test`;
  const password = `Loadtest-${runId}-A9!`;
  const jsonHeaders = { headers: { 'Content-Type': 'application/json' } };

  const signup = http.post(
    `${BASE_URL}/auth/signup`,
    JSON.stringify({ email, password }),
    jsonHeaders,
  );
  if (signup.status !== 201) {
    throw new Error(`Load-test signup failed with HTTP ${signup.status}.`);
  }

  const login = http.post(
    `${BASE_URL}/auth/login`,
    JSON.stringify({ email, password }),
    jsonHeaders,
  );
  if (login.status !== 200) {
    throw new Error(`Load-test login failed with HTTP ${login.status}.`);
  }
  const token = login.json('access_token');
  if (typeof token !== 'string' || token.length === 0) {
    throw new Error('Load-test login response did not contain an access token.');
  }

  const codes = [];
  for (let index = 0; index < LINK_COUNT; index += 1) {
    const response = http.post(
      `${BASE_URL}/links`,
      JSON.stringify({
        original_url: `https://example.com/loadtest/${runId}/${index}`,
      }),
      {
        headers: {
          ...jsonHeaders.headers,
          Authorization: `Bearer ${token}`,
        },
      },
    );
    if (response.status !== 201) {
      throw new Error(
        `Load-test link setup failed at index ${index} with HTTP ${response.status}.`,
      );
    }
    const code = response.json('short_code');
    if (typeof code !== 'string' || code.length !== 7) {
      throw new Error(`Load-test link setup returned an invalid code at index ${index}.`);
    }
    codes.push(code);
  }

  let unknownCode;
  do {
    unknownCode = Math.random().toString(36).slice(2, 9).padEnd(7, '0');
  } while (codes.includes(unknownCode));

  return { codes, unknownCode };
}

export function warmup(data) {
  requestRedirect(data, false);
}

export function redirects(data) {
  requestRedirect(data, true);
}
