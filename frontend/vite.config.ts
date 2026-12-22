import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import fs from "fs";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    host: "0.0.0.0",
    https: {
      key: fs.readFileSync("./certs/key.pem"),
      cert: fs.readFileSync("./certs/cert.pem"),
    },
    proxy: {
      "/ws": {
        target: "ws://localhost:8765",
        ws: true,
      },
      "/health": {
        target: "http://localhost:8765",
      },
      "/app-config": {
        target: "http://localhost:8765",
      },
      "/characters": {
        target: "http://localhost:8765",
      },
      "/oauth": {
        target: "http://localhost:8765",
      },
    },
  },
});
