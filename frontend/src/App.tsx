import { useEffect, useState } from "react";
import { useVoice } from "./hooks/useVoice";
import { useAppConfig } from "./hooks/useAppConfig";
import { VoiceOrb } from "./components/VoiceOrb";
import { MessageList } from "./components/MessageList";
import { SettingsMenu } from "./components/SettingsMenu";
import "./App.css";

export default function App() {
  const appConfig = useAppConfig();
  const {
    connectionState, listeningState, messages, error, connect, disconnect, sendJson, sendText,
    stop, prompt, setPrompt, bargeIn, setBargeIn, audioLevel, getOutputLevel, textOnly,
  } = useVoice(appConfig?.default_prompt);
  const [inputText, setInputText] = useState("");

  useEffect(() => {
    if (textOnly && connectionState === "disconnected") {
      connect();
    }
  }, [textOnly, connectionState, connect]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") stop();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [stop]);

  const handleOrbClick = () => {
    if (connectionState === "disconnected") {
      connect();
    } else if (listeningState === "speaking" || listeningState === "processing") {
      stop();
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
        {appConfig?.logo_url ? (
          <img className="logo" src={appConfig.logo_url} alt={appConfig.title} />
        ) : (
          <h1 className="app-title">{appConfig?.title ?? ""}</h1>
        )}
        <div className="header-controls">
          <SettingsMenu
            onSelectCharacter={handleCharacterChange}
            prompt={prompt}
            onApplyPrompt={setPrompt}
            bargeIn={bargeIn}
            onBargeInChange={setBargeIn}
            brightIdeaEnabled={appConfig?.brightidea_enabled ?? false}
          />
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
          <VoiceOrb
            state={listeningState}
            connecting={connectionState === "connecting"}
            audioLevel={audioLevel}
            getOutputLevel={getOutputLevel}
            onClick={handleOrbClick}
          />
        )}
      </main>
    </div>
  );
}
