import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./design-system/styles.css";
import { ToastProvider } from "./design-system";
import { Catalog } from "./catalog/Catalog";

// The official buyer UI. For now it holds the design system catalog; the screens arrive in UI-02.
function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const onChange = () => setHash(location.hash);
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return hash;
}

function App() {
  const hash = useHash();
  if (!hash.startsWith("#/design-system")) location.hash = "#/design-system";
  return <Catalog />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ToastProvider>
      <App />
    </ToastProvider>
  </StrictMode>,
);
