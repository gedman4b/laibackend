"use client";

export default function Sources({ sources, usage }) {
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
            <div className="doc">{s.document_title || `Document ${s.document_index}`}</div>
            <div className="quote">{s.cited_text}</div>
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
