import { useEffect, useState } from "react";
import type { PromptInfo } from "../hooks/useVoice";

interface PromptEditorProps {
  prompt: PromptInfo | null;
  onApply: (text: string | null) => void;
}

export function PromptEditor({ prompt, onApply }: PromptEditorProps) {
  const [draft, setDraft] = useState(prompt?.text ?? "");

  // Follow server-side changes (connect, character switch, reset) into the editor.
  useEffect(() => {
    setDraft(prompt?.text ?? "");
  }, [prompt?.text]);

  if (!prompt) {
    return <span className="prompt-hint">Loading prompt…</span>;
  }

  const dirty = draft.trim() !== prompt.text.trim();

  return (
    <div className="prompt-editor">
      <textarea
        className="prompt-textarea"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && dirty) onApply(draft);
        }}
        rows={10}
        spellCheck={false}
      />
      <div className="prompt-actions">
        <span className="prompt-hint">
          {prompt.overridden ? "Custom prompt (saved in this browser)" : "Default prompt"}
        </span>
        <button
          type="button"
          className="bi-button bi-logout"
          onClick={() => onApply(null)}
          disabled={!prompt.overridden}
        >
          Reset
        </button>
        <button type="button" className="bi-button" onClick={() => onApply(draft)} disabled={!dirty}>
          Apply
        </button>
      </div>
    </div>
  );
}
