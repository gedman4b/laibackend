"use client";

import { useState } from "react";
import CompanyPicker from "@/components/CompanyPicker";
import FilingList from "@/components/FilingList";
import Chat from "@/components/Chat";
import Sources from "@/components/Sources";
import { ask } from "@/lib/api";

export default function Home() {
  const [company, setCompany] = useState(null);
  const [selected, setSelected] = useState([]);
  const [messages, setMessages] = useState([]);
  const [sources, setSources] = useState([]);
  const [usage, setUsage] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  function toggleFiling(sel) {
    setSelected((prev) =>
      prev.some((s) => s.accession === sel.accession)
        ? prev.filter((s) => s.accession !== sel.accession)
        : [...prev, sel]
    );
  }

  async function handleSend(text) {
    setError(null);
    const nextMessages = [...messages, { role: "user", content: text }];
    setMessages(nextMessages);
    setLoading(true);

    // History = prior turns as plain text; documents are re-attached server-side.
    const history = messages.map((m) => ({ role: m.role, content: m.content }));

    try {
      const res = await ask(text, selected, history);
      setMessages([
        ...nextMessages,
        { role: "assistant", content: res.response, sources: res.sources },
      ]);
      setSources(res.sources);
      setUsage(res.usage);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app">
      <header className="header">
        <h1>SEC Filing Intelligence</h1>
        <span className="tagline">Grounded financial answers from SEC filings.</span>
      </header>

      <div className="columns">
        <aside className="panel left">
          <div className="panel-title">Company</div>
          <CompanyPicker onSelect={(c) => { setCompany(c); setSelected([]); }} />
          <div className="panel-title">Filings</div>
          <FilingList company={company} selected={selected} onToggle={toggleFiling} />
        </aside>

        <main className="panel">
          <Chat
            selected={selected}
            messages={messages}
            loading={loading}
            error={error}
            onSend={handleSend}
          />
        </main>

        <Sources sources={sources} usage={usage} />
      </div>
    </div>
  );
}
