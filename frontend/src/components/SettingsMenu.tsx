import { useEffect, useRef, useState } from "react";
import { CharacterSelect } from "./CharacterSelect";
import { BrightIdeaLogin } from "./BrightIdeaLogin";
import { PromptEditor } from "./PromptEditor";
import type { PromptInfo } from "../hooks/useVoice";

interface SettingsMenuProps {
  onSelectCharacter: (id: string) => void;
  prompt: PromptInfo | null;
  onApplyPrompt: (text: string | null) => void;
  bargeIn: boolean;
  onBargeInChange: (enabled: boolean) => void;
  brightIdeaEnabled: boolean;
}

export function SettingsMenu({
  onSelectCharacter,
  prompt,
  onApplyPrompt,
  bargeIn,
  onBargeInChange,
  brightIdeaEnabled,
}: SettingsMenuProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [open]);

  return (
    <div className="settings-menu" ref={containerRef}>
      <button
        type="button"
        className="gear-button"
        aria-label="Settings"
        aria-haspopup="true"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </svg>
      </button>
      {open && (
        <div className="settings-popover" role="menu">
          <label className="settings-label">Voice</label>
          <CharacterSelect onSelect={onSelectCharacter} />
          <label className="settings-toggle" title="Talking over the assistant stops it and starts a new question. Best with headphones; speaker audio can trigger it.">
            <input
              type="checkbox"
              checked={bargeIn}
              onChange={(e) => onBargeInChange(e.target.checked)}
            />
            Interrupt by talking (headphones recommended)
          </label>
          <label className="settings-label settings-section">System prompt</label>
          <PromptEditor prompt={prompt} onApply={onApplyPrompt} />
          {brightIdeaEnabled && <BrightIdeaLogin />}
        </div>
      )}
    </div>
  );
}
