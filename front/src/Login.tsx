import { useEffect, useRef, useState } from "react";

import { api, errorMessage, setToken } from "./api";

type AuthConfig = { google_client_id: string | null };

// Partie du script Google Identity Services (https://accounts.google.com/gsi/client) utilisée ici
declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize(config: { client_id: string; callback: (response: { credential: string }) => void }): void;
          renderButton(parent: HTMLElement, options: { theme: string; size: string; width: number; locale: string }): void;
        };
      };
    };
  }
}

let googleScript: Promise<void> | undefined;

/** Charge le script Google une seule fois, et seulement si la connexion est configurée. */
function loadGoogleScript(): Promise<void> {
  googleScript ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Script Google injoignable"));
    document.head.append(script);
  });
  return googleScript;
}

export default function Login({ onLogin }: { onLogin: () => void }) {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  const googleButton = useRef<HTMLDivElement>(null);

  async function login(credential: string) {
    setError(null);
    try {
      const { access_token } = await api<{ access_token: string }>("/api/auth/google", { method: "POST", body: { credential } });
      setToken(access_token);
      onLogin();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  useEffect(() => {
    api<AuthConfig>("/api/auth/config").then(setConfig, (err) => setError(errorMessage(err)));
  }, []);

  useEffect(() => {
    const clientId = config?.google_client_id;
    if (!clientId) return;
    let cancelled = false; // évite un double initialize() si l'effet est rejoué (StrictMode)
    loadGoogleScript().then(() => {
      if (cancelled || !window.google || !googleButton.current) return;
      window.google.accounts.id.initialize({ client_id: clientId, callback: ({ credential }) => login(credential) });
      window.google.accounts.id.renderButton(googleButton.current, { theme: "outline", size: "large", width: 326, locale: "fr" });
    }, (err) => setError(errorMessage(err)));
    return () => {
      cancelled = true;
    };
  }, [config]);

  return (
    <main className="login">
      <div className="card">
        <h1>trdr</h1>
        {config?.google_client_id ? <div ref={googleButton} /> : config && <p className="muted">Authentification non configurée.</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </div>
    </main>
  );
}
