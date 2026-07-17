import { useEffect, useState } from "react";
import { useVoice } from "./hooks/useVoice";
import { VoiceOrb } from "./components/VoiceOrb";
import { MessageList } from "./components/MessageList";
import { SettingsMenu } from "./components/SettingsMenu";
import "./App.css";

export default function App() {
  const { connectionState, listeningState, messages, error, connect, disconnect, sendJson, sendText, audioLevel, textOnly } =
    useVoice();
  const [inputText, setInputText] = useState("");

  useEffect(() => {
    if (textOnly && connectionState === "disconnected") {
      connect();
    }
  }, [textOnly, connectionState, connect]);

  const handleOrbClick = () => {
    if (connectionState === "disconnected") {
      connect();
    } else {
      disconnect();
    }
  };

  const handleCharacterChange = (id: string) => {
    sendJson({ type: "set_character", character: id });
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (inputText.trim() && connectionState === "connected") {
      sendText(inputText.trim());
      setInputText("");
    }
  };

  return (
    <div className="app">
      <header className="header">
        <img
          className="logo"
          src="https://www.brightidea.com/wp-content/uploads/Brightidea-logo-nav.svg"
          alt="Brightidea"
        />
        <div className="header-controls">
          <SettingsMenu onSelectCharacter={handleCharacterChange} />
        </div>
      </header>
      <main className="main">
        <MessageList messages={messages} />
        {error && <div className="error">{error}</div>}
        {textOnly ? (
          <form className="text-input-form" onSubmit={handleSubmit}>
            <input
              type="text"
              className="text-input"
              placeholder={connectionState === "connected" ? "Type a message..." : "Click connect to start"}
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              disabled={connectionState !== "connected"}
              autoFocus
            />
            <button type="submit" className="send-button" disabled={connectionState !== "connected" || !inputText.trim()}>
              Send
            </button>
          </form>
        ) : (
          <VoiceOrb state={listeningState} audioLevel={audioLevel} onClick={handleOrbClick} />
        )}
      </main>
    </div>
  );
}
