import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "./styles.css";
import "./lib/proj";
import App from "./App";
import { StateProvider } from "./state";
import { TooltipProvider } from "./components/StatusExports";

// Keep last good data on screen if the network drops (low-connectivity rule); retry with backoff.
const qc = new QueryClient({ defaultOptions: { queries: { retry: 3, retryDelay: (n) => Math.min(30_000, 1000 * 2 ** n),
  staleTime: 60_000, refetchOnWindowFocus: false } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <StateProvider><TooltipProvider><App /></TooltipProvider></StateProvider>
    </QueryClientProvider>
  </StrictMode>);
