"use client";

import { useEffect, useState } from "react";
import { listFilings } from "@/lib/api";

const FORM_FILTERS = ["10-K", "10-Q", "8-K"];

export default function FilingList({ company, selected, onToggle }) {
  const [forms, setForms] = useState(["10-K"]);
  const [filings, setFilings] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!company) return;
    setLoading(true);
    setError(null);
    listFilings(company.cik, forms)
      .then(setFilings)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [company, forms]);

  function toggleForm(f) {
    setForms((prev) =>
      prev.includes(f) ? prev.filter((x) => x !== f) : [...prev, f]
    );
  }

  if (!company) {
    return (
      <div className="empty">
        Search for a company above to browse its SEC filings.
      </div>
    );
  }

  return (
    <>
      <div className="filters">
        {FORM_FILTERS.map((f) => (
          <button
            key={f}
            className={`chip ${forms.includes(f) ? "active" : ""}`}
            onClick={() => toggleForm(f)}
          >
            {f}
          </button>
        ))}
      </div>

      {loading && <div className="empty">Loading filings…</div>}
      {error && <div className="banner error">{error}</div>}
      {!loading && !error && filings.length === 0 && (
        <div className="empty">No filings match the selected form types.</div>
      )}

      {filings.map((f) => {
        const title = `${company.ticker} ${f.form} ${f.year}`;
        const sel = {
          cik: f.cik,
          accession: f.accession,
          primary_doc: f.primary_doc,
          title,
        };
        const checked = selected.some((s) => s.accession === f.accession);
        return (
          <div className="filing-row" key={f.accession}>
            <label>
              <input
                type="checkbox"
                checked={checked}
                onChange={() => onToggle(sel)}
              />
              <span className="filing-meta">
                <span className="form">
                  {f.form} · {f.year}
                </span>
                <br />
                <span className="date">Filed {f.filing_date}</span>
              </span>
            </label>
          </div>
        );
      })}
    </>
  );
}
