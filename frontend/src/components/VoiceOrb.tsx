import { ListeningState } from "../hooks/useVoice";

interface VoiceOrbProps {
  state: ListeningState;
  connecting: boolean;
  audioLevel: number;
  onClick: () => void;
}

const LABELS: Record<ListeningState, string> = {
  idle: "Tap to talk",
  listening: "Listening... (tap to end)",
  processing: "Thinking... (tap or Esc to stop)",
  speaking: "Speaking... (tap or Esc to stop)",
};

export function VoiceOrb({ state, connecting, audioLevel, onClick }: VoiceOrbProps) {
  const scale = 1 + audioLevel * 3;
  const stateColors: Record<ListeningState, string> = {
    idle: "#4f46e5",
    listening: "#4f46e5",
    processing: "#f59e0b",
    speaking: "#10b981",
  };

  const color = stateColors[state];
  const pulseClass = state === "listening" ? "pulse" : "";
  const label = connecting ? "Connecting..." : LABELS[state];
  const showMic = state === "idle";

  return (
    <button
      type="button"
      className={`orb-container ${state === "idle" ? "orb-idle" : ""}`}
      onClick={onClick}
      disabled={connecting}
      aria-label={label}
    >
      <span
        className={`orb ${pulseClass}`}
        style={{
          transform: `scale(${scale})`,
          background: `radial-gradient(circle at 30% 30%, ${color}, ${color}88)`,
          boxShadow: `0 0 ${40 + audioLevel * 100}px ${color}66`,
        }}
      >
        {showMic && (
          <svg className="orb-icon" viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="9" y="2" width="6" height="12" rx="3" />
            <path d="M5 10v1a7 7 0 0 0 14 0v-1" />
            <line x1="12" y1="18" x2="12" y2="22" />
          </svg>
        )}
      </span>
      <span className="orb-label">{label}</span>
    </button>
  );
}
