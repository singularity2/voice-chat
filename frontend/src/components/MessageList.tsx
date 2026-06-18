import { useEffect, useRef } from "react";

interface Message {
  role: "user" | "assistant";
  text: string;
  streaming?: boolean;
}

interface MessageListProps {
  messages: Message[];
}

export function MessageList({ messages }: MessageListProps) {
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  if (messages.length === 0) {
    return (
      <div className="messages-empty">
        <p>Start speaking to begin a conversation</p>
      </div>
    );
  }

  return (
    <div className="messages">
      {messages.map((msg, i) => (
        <div key={i} className={`message message-${msg.role}`}>
          <span className="message-role">{msg.role === "user" ? "You" : "Assistant"}</span>
          <p>{msg.text}{msg.streaming && <span className="streaming-cursor" />}</p>
        </div>
      ))}
      <div ref={endRef} />
    </div>
  );
}
