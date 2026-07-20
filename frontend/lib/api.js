const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function request(path, options) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {}
    throw new Error(detail);
  }
  return res.json();
}

export function searchCompanies(q) {
  return request(`/companies?q=${encodeURIComponent(q)}&limit=8`);
}

export function listFilings(cik, forms) {
  const params = new URLSearchParams({ cik: String(cik), limit: "60" });
  if (forms && forms.length) params.set("forms", forms.join(","));
  return request(`/filings?${params.toString()}`);
}

export function ask(message, selections, history) {
  return request(`/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, selections, history }),
  });
}
