import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import Watch from "./Watch";
import "./styles.css";
import "./watch.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Watch />
  </StrictMode>,
);
