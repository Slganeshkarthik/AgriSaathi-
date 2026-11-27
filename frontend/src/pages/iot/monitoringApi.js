export async function monitoringRequest(path, { method = 'GET', csrf, body, signal, file } = {}) {
  const headers = {};
  if (csrf) headers['X-IoT-CSRF'] = csrf;
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch(`/api/iot${path}`, {
    method, headers, credentials: 'same-origin', signal,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.message || `Monitoring request failed (${response.status}).`);
  }
  if (!file) return response.json();
  const name = /filename="?([^";]+)"?/.exec(response.headers.get('Content-Disposition') || '');
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = name?.[1] || 'agriconnect-sensor-report';
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export function periodQuery({ period, start, end }) {
  const params = new URLSearchParams({ period });
  if (period === 'custom') {
    params.set('start', Math.floor(new Date(start).getTime() / 1000));
    params.set('end', Math.floor(new Date(end).getTime() / 1000));
  }
  return params;
}

export function filterReady({ period, start, end }) {
  return period !== 'custom' || Boolean(start && end && new Date(end) > new Date(start));
}

export function dateTime(seconds) {
  if (seconds == null) return 'No updates yet';
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
    .format(seconds * 1000);
}

export const valueText = value => new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value);
export const emptyFilter = { period: 'day', start: '', end: '' };
