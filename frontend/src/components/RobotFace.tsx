import { useEffect, useRef } from "react";
import type { ListeningState } from "../hooks/useVoice";

interface RobotFaceProps {
  state: ListeningState;
  asleep: boolean;
  getOutputLevel: () => number;
}

// Geometry in a 1024x1024 viewBox, traced from the robot icon.
const MOUTH_LEFT = 343;
const MOUTH_RIGHT = 580;
const MOUTH_Y = 765;
const MOUTH_MID = (MOUTH_LEFT + MOUTH_RIGHT) / 2;
const SMILE_DEPTH = 75;
const MAX_OPEN = 110;

// Typical speech RMS is ~0.02-0.25; map it onto 0..1 with a little headroom.
const LEVEL_GAIN = 6;
const ATTACK = 0.6;
const RELEASE = 0.25;

function mouthPath(open: number): string {
  // Lower lip follows the smile curve and drops as the mouth opens; the upper lip
  // flattens slightly so the opening reads as a mouth rather than a thicker smile.
  const lower = MOUTH_Y + SMILE_DEPTH + open * MAX_OPEN;
  const upper = MOUTH_Y + SMILE_DEPTH - open * SMILE_DEPTH * 0.9;
  return (
    `M ${MOUTH_LEFT} ${MOUTH_Y} ` +
    `Q ${MOUTH_MID} ${upper} ${MOUTH_RIGHT} ${MOUTH_Y} ` +
    `Q ${MOUTH_MID} ${lower} ${MOUTH_LEFT} ${MOUTH_Y} Z`
  );
}

export function RobotFace({ state, asleep, getOutputLevel }: RobotFaceProps) {
  const mouthRef = useRef<SVGPathElement | null>(null);

  useEffect(() => {
    const mouth = mouthRef.current;
    if (!mouth) return;
    if (state !== "speaking") {
      mouth.setAttribute("d", mouthPath(0));
      return;
    }

    let smoothed = 0;
    let frame = 0;
    const tick = () => {
      const target = Math.min(1, getOutputLevel() * LEVEL_GAIN);
      smoothed += (target - smoothed) * (target > smoothed ? ATTACK : RELEASE);
      mouth.setAttribute("d", mouthPath(smoothed));
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      mouth.setAttribute("d", mouthPath(0));
    };
  }, [state, getOutputLevel]);

  const mood = asleep ? "asleep" : state;

  return (
    <svg className={`robot-face robot-${mood}`} viewBox="0 0 1024 1024" aria-hidden="true">
      <defs>
        <linearGradient id="robot-shell" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#00b3b8" />
          <stop offset="0.45" stopColor="#007a75" />
          <stop offset="1" stopColor="#00665f" />
        </linearGradient>
        <linearGradient id="robot-visor" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#9a9a9a" />
          <stop offset="0.2" stopColor="#666" />
          <stop offset="0.8" stopColor="#666" />
          <stop offset="1" stopColor="#9a9a9a" />
        </linearGradient>
      </defs>

      {/* Back of the cube, including the slanted edges joining it to the front face. */}
      <path
        d="M 40 250 L 118 92 Q 160 5 290 5 H 840 A 160 160 0 0 1 1000 165 V 700 Q 1000 760 960 812 L 880 925 Z"
        fill="url(#robot-shell)"
      />

      <rect
        x="32" y="146" width="860" height="828" rx="130"
        fill="#000" stroke="#0e9aa7" strokeWidth="14"
      />

      <rect className="robot-visor" x="113" y="337" width="697" height="316" rx="110" fill="url(#robot-visor)" />
      <g className="robot-eyes">
        <rect x="268" y="415" width="120" height="160" rx="60" fill="#fff" />
        <rect x="535" y="415" width="120" height="160" rx="60" fill="#fff" />
      </g>

      <path
        ref={mouthRef}
        className="robot-mouth"
        d={mouthPath(0)}
        fill="#fff"
        stroke="#fff"
        strokeWidth="34"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
}
