import { useState } from "react";

import { clearToken, getToken } from "./api";
import Dashboard from "./Dashboard";
import Login from "./Login";

export default function App() {
  const [connected, setConnected] = useState(() => getToken() !== null);

  if (!connected) return <Login onLogin={() => setConnected(true)} />;
  return (
    <Dashboard
      onLogout={() => {
        clearToken();
        setConnected(false);
      }}
    />
  );
}
