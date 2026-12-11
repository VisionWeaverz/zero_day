/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

interface Window {
  /** Written by /config.js at runtime (see frontend/docker/40-runtime-config.sh). */
  __APP_CONFIG__?: { API_URL?: string };
}
