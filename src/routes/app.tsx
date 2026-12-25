import workspaceCss from '../design-system/workspace.css?url';
import { appShellRecipe } from "../design-system/recipes/shell";
import { WaitingLight } from "../waiting-light";
import { createFileRoute } from "@tanstack/react-router";
import { useEffect } from "react";
export const Route = createFileRoute("/app")({ head: () => ({links:[{rel:'stylesheet',href:workspaceCss}]}), component: Rehearsal });
function Rehearsal() {
  useEffect(() => {
    let active = true;
    let mounted = false;
    const check = async () => {
      if (active && !mounted) {
        const { initializeEnsembles } = await import("../ensembles");
        try { await initializeEnsembles(); }
        catch(error) { if((error as {code?:string}).code!=='SIGNED_OUT')location.replace('/?state=expired'); return; }
        mounted = true;
        // The app shows itself (main.ts); should it not start, what there is of it is better than nothing.
        try { await import("../main"); }
        catch(error) { document.querySelector('#app')?.classList.remove('entering'); throw error; }
      }
    };
    void check();
    const timer = setInterval(() => {
      void check();
    }, 30_000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  // (The app's own classes are main.ts's from then on: this one must stay the same string.)
  return (
    <>
      <div id="app" className={appShellRecipe().root + " entering"} />
      <WaitingLight />
    </>
  );
}
