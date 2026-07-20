"use client";

import { useEffect, useRef, useState } from "react";
import { searchCompanies } from "@/lib/api";

export default function CompanyPicker({ onSelect }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    if (q.trim().length < 1) {
      setResults([]);
      return;
    }
    timer.current = setTimeout(async () => {
      try {
        setResults(await searchCompanies(q.trim()));
        setOpen(true);
      } catch {
        setResults([]);
      }
    }, 250);
    return () => timer.current && clearTimeout(timer.current);
  }, [q]);

  function pick(company) {
    onSelect(company);
    setQ(`${company.ticker} — ${company.title}`);
    setOpen(false);
  }

  return (
    <div className="search-wrap">
      <input
        className="search-input"
        placeholder="Search company or ticker…"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onFocus={() => results.length && setOpen(true)}
      />
      {open && results.length > 0 && (
        <ul className="results">
          {results.map((c) => (
            <li key={c.cik} onClick={() => pick(c)}>
              <span className="ticker">{c.ticker}</span>
              <span className="name">{c.title}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
