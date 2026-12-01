import { StrictMode } from "react"
import { createRoot } from "react-dom/client"

import { TooltipProvider } from "@/components/ui/tooltip"
import "./index.css"
import App from "./App"
import { FiletErreur } from "@/components/FiletErreur"

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <TooltipProvider>
      <FiletErreur>
        <App />
      </FiletErreur>
    </TooltipProvider>
  </StrictMode>,
)
