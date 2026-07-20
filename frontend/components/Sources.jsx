"use client";

import { useState } from "react";
import Markdown from "@/components/Markdown";

export default function Sources({ sources, usage }) {
  const [open, setOpen] = useState({});

  const isOpen = (i) => !!open[i]; // collapsed by default
  const toggle = (i) => setOpen((prev) => ({ ...prev, [i]: !prev[i] }));

  return (
    <div className="panel right">
      <div className="panel-title">Sources &amp; raw values</div>

      {(!sources || sources.length === 0) && (
        <div className="empty">
          Cited passages from the filings will appear here after you ask a
          question.
        </div>
      )}

      {sources &&
        sources.map((s, i) => (
          <div className="source" key={i}>
            <button
              className="source-header"
              onClick={() => toggle(i)}
              aria-expanded={isOpen(i)}
            >
              <span className={`chevron ${isOpen(i) ? "open" : ""}`}>▸</span>
              <span className="doc">
                {s.document_title || `Document ${s.document_index}`}
              </span>
            </button>
            {isOpen(i) && (
              <div className="quote">
                <Markdown>{s.cited_text}</Markdown>
              </div>
            )}
          </div>
        ))}

      {usage && (
        <div className="usage">
          input: {usage.input_tokens?.toLocaleString()} · output:{" "}
          {usage.output_tokens?.toLocaleString()}
          <br />
          cache read: {usage.cache_read_input_tokens?.toLocaleString()} · cache
          write: {usage.cache_creation_input_tokens?.toLocaleString()}
        </div>
      )}
    </div>
  );
}
