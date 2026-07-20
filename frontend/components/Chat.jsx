"use client";

import { useEffect, useRef, useState } from "react";
import Markdown from "@/components/Markdown";

export default function Chat({ selected, messages, loading, error, onSend }) {
  const [input, setInput] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  function submit() {
    const text = input.trim();
    if (!text || loading || selected.length === 0) return;
    onSend(text);
    setInput("");
  }

  function onKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  const canSend = input.trim() && !loading && selected.length > 0;

  return (
    <div className="chat">
      {selected.length > 0 && (
        <div className="selected-bar">
          {selected.length} filing{selected.length > 1 ? "s" : ""} selected:{" "}
          {selected.map((s) => s.title).join(", ")}
        </div>
      )}

      <div className="messages">
        {messages.length === 0 && (
          <div className="empty">
            Select one or more filings on the left, then ask a question — e.g.
            &ldquo;What was total net sales and how did it change year over
            year?&rdquo;
          </div>
        )}

        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.role === "assistant" ? (
              <Markdown>{m.content}</Markdown>
            ) : (
              m.content
            )}
            {m.role === "assistant" && m.sources?.length > 0 && (
              <div className="cite-count">
                {m.sources.length} citation{m.sources.length > 1 ? "s" : ""} →
                see sources
              </div>
            )}
          </div>
        ))}

        {loading && <div className="spinner">Reading the filings…</div>}
        {error && <div className="banner error">{error}</div>}
        <div ref={endRef} />
      </div>

      <div className="composer">
        <textarea
          rows={1}
          placeholder={
            selected.length === 0
              ? "Select a filing to begin…"
              : "Ask about these filings…"
          }
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button className="send-btn" onClick={submit} disabled={!canSend}>
          Ask
        </button>
      </div>
    </div>
  );
}
