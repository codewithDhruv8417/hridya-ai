// Backend client. VITE_API_URL points at FastAPI (see frontend/.env.example)
// and falls back to the local uvicorn port during development.
const BASE_URL = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

export function saveToken(token) {
  localStorage.setItem('access_token', token);
}

export function getToken() {
  return localStorage.getItem('access_token');
}

export function clearToken() {
  localStorage.removeItem('access_token');
}

export async function api(path, method = 'GET', body = null) {
  const token = getToken();

  const headers = {
    'Content-Type': 'application/json',
  };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let res;
  try {
    res = await fetch(BASE_URL + path, {
      method,
      headers,
      body: body ? JSON.stringify(body) : null,
    });
  } catch {
    throw new Error(`Cannot reach the API at ${BASE_URL}. Is the backend running?`);
  }

  // Read as text first: HTML error pages and empty bodies make res.json() throw.
  const raw = await res.text();
  let data = null;

  if (raw) {
    try {
      data = JSON.parse(raw);
    } catch {
      data = { detail: raw.slice(0, 300) };
    }
  }

  if (!res.ok) {
    // A dead token would otherwise fail every later request the same way.
    if (res.status === 401) {
      clearToken();
    }

    let message = 'Server error, please try again';

    if (typeof data?.detail === 'string') {
      message = data.detail;
    } else if (Array.isArray(data?.detail)) {
      // FastAPI request-validation errors: [{msg, loc}, ...]
      message = data.detail.map((item) => item?.msg).filter(Boolean).join(', ') || message;
    }

    throw new Error(message);
  }

  return data;
}
