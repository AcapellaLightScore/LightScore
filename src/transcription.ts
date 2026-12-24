import { bindRowMenu } from "./design-system/behavior";
import { scanCompareRecipe, transcriptionJobRecipe } from "./design-system/recipes/shell";
import {
  createButton,
  updateButton as updatePrimitiveButton,
  createInput,
  createField,
  createFieldGroup,
  createSwitch,
  updateSwitch,
  createDialog,
  createIconButton,
  createMenu,
  type ButtonOptions,
} from "./design-system/dom";
import { matchBreakpoint } from "./design-system/theme";
import { isOffline } from "./offline-state";
import { photoThumbnail } from "./photo-thumbnail";
import type { Socket } from "socket.io-client";
import { api, ApiError } from "./domain-client";
import { ensembleById, canEditPieces } from "./ensembles";
import { icon, type IconName } from "./icons";
import { lang, tr } from "./i18n";
import { safeSvg } from "./safe-svg";
import { ScanCompare, type Comparison } from "./scanCompare";
import { ScanGrowth } from "./scanGrowth";
import { ScanListen } from "./scanListen";
import { applyEdits } from "./scan-edit";
import { EditsSaver } from "./scanSave";
import { ScanOriginal, inside } from "./scanOriginal";
import { ScanScore, alongside } from "./scanScore";
import { coverDataFromScore } from "./artwork";
import { parseMusicXML } from "./musicxml";
import {
  growthOf,
  jobPresentation,
  printedStops,
  reorderPhotos,
  reviewItems,
  type Place,
  type ReviewItem,
  type ScanReport,
  type TranscriptionJob,
} from "./transcription-model";
const canTranscribe = (id: string) => {
  const e = ensembleById(id);
  return !isOffline() && !!e && (e.isLead || e.capabilities.transcribe);
};
function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  text?: string,
  cls?: string,
) {
  const e = document.createElement(tag);
  if (text) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function button(
  text: string,
  run: () => void,
  options: Omit<ButtonOptions, "text"> = {},
) {
  return createButton({ text, onClick: run, ...options });
}
// Keep the existing class hooks used by browser journeys and screen layout.
// Appearance and state still come exclusively from the shared builder.
const transcriptionControlRecipes = new WeakMap<HTMLButtonElement, string>();
function attachTranscriptionControl(button: HTMLButtonElement, recipe: string) {
  transcriptionControlRecipes.set(button, recipe);
  button.classList.add(...recipe.split(" "));
}
function updateButton(button: HTMLButtonElement, options: Parameters<typeof updatePrimitiveButton>[1]) {
  const recipe = transcriptionControlRecipes.get(button);
  updatePrimitiveButton(button, options);
  if (recipe) button.classList.add(...recipe.split(" "));
}
function errorText(e: unknown) {
  return tr(e instanceof ApiError ? e.code : "error");
}
async function resource(path: string, signal?: AbortSignal) {
  const r = await fetch("/api" + path, { cache: "no-store", signal });
  if (!r.ok) {
    const d = await r.json();
    throw new ApiError(d.code, r.status);
  }
  return r;
}
function download(data: Blob, name: string) {
  const url = URL.createObjectURL(data),
    a = el("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function modal(title: string, wide = false) {
  const modal = createDialog({
      title,
      variant: wide ? "transcription-review" : "transcription",
      behavior: {
        opener: document.activeElement,
        outside: "ignore",
        busyCancel: "allow",
      },
    }),
    d = modal.element;
  d.classList.add(...transcriptionJobRecipe().dialog.split(" "));
  if (wide) d.classList.add("transcription-review");
  const close = createIconButton({
    variant: "transcription",
    label: tr("close"),
    icon: document.createTextNode("×"),
    onClick: () => modal.requestClose(),
  });
  close.classList.add("tx-close");
  d.querySelector("header")!.append(close);
  modal.open();
  return d;
}
interface Upload {
  file: File;
  url?: string;
  id?: string;
  pages?: number;
  error?: string;
  progress: number;
}
export function installTranscription(options: {
  beforeListen: () => boolean;
  socket: Socket;
  ensemble: () => string;
  entry: HTMLElement;
  jobs: HTMLElement;
  open: (xml: string, title: string, id: string) => Promise<void>;
}) {
  let scope = "",
    generation = 0,
    refreshSequence = 0,
    jobs: TranscriptionJob[] = [],
    historyPages = 1,
    nextCursor: string | null = null,
    dialog: HTMLDialogElement | undefined,
    importButton: HTMLButtonElement | undefined,
    permissionNote: HTMLElement | undefined;
  const entry = options.entry,
    host = options.jobs;
  host.classList.add(...transcriptionJobRecipe().list.split(" "));
  const socket = options.socket;
  const jobMenus: (() => void)[] = [];
  // Each scan's lines keep growing while its card is built anew.
  const growths = new Map<string, ScanGrowth>();
  function growthFor(job: TranscriptionJob) {
    let growth = growths.get(job.id);
    if (!growth) {
      const canvas = el("canvas", undefined, transcriptionJobRecipe().growth);
      canvas.setAttribute("aria-hidden", "true");
      growths.set(job.id, (growth = new ScanGrowth(canvas, job.id)));
    }
    growth.update(growthOf(job));
    if (job.state === "completed") void showOwnLines(job, growth);
    return growth;
  }
  const asked = new Set<string>();
  /** A finished scan shows the piece's own voice lines, as its song card will. */
  async function showOwnLines(job: TranscriptionJob, growth: ScanGrowth) {
    if (asked.has(job.id)) return;
    asked.add(job.id);
    try {
      const xml = await (await resource(`${base()}/transcriptions/${job.id}/result`)).text();
      growth.become(coverDataFromScore(parseMusicXML(xml)));
    } catch {
      growth.become(null);
    }
  }
  function endGrowths(keep: (id: string) => boolean = () => false) {
    for (const [id, growth] of growths)
      if (!keep(id)) {
        growth.dispose();
        growths.delete(id);
        asked.delete(id);
      }
  }
  const base = () => `/ensembles/${scope}`;
  async function refresh(pages = historyPages) {
    const e = scope,
      g = generation,
      sequence = ++refreshSequence;
    if (!canTranscribe(e)) return;
    historyPages=pages;
    try {
      const rows: TranscriptionJob[]=[];
      let cursor:string|null=null;
      for(let i=0;i<pages;i++) {
        const page: {items:TranscriptionJob[];nextCursor:string|null}=await api<{items:TranscriptionJob[];nextCursor:string|null}>(`/ensembles/${e}/transcriptions${cursor?'?cursor='+encodeURIComponent(cursor):''}`);
        rows.push(...page.items);cursor=page.nextCursor;
        if(!cursor)break;
      }
      if (g !== generation || sequence !== refreshSequence || !canTranscribe(e))
        return;
      historyPages=pages;
      if (JSON.stringify(jobs) !== JSON.stringify(rows) || nextCursor!==cursor) {
        nextCursor=cursor;
        jobs = rows;
        renderJobs();
      }
    } catch (e) {
      if (g === generation) {
        host.replaceChildren(el("p", errorText(e), transcriptionJobRecipe().error));
      }
    }
  }
  function sync() {
    const next = options.ensemble();
    if (scope !== next) {
      scope = next;
      generation++;
      dialog?.close();
      jobs = [];
      historyPages=1;nextCursor=null;
      host.replaceChildren();
      endGrowths();
    }
    const allowed = canTranscribe(scope);
    entry.hidden = !allowed;
    host.hidden = !allowed;
    if (!allowed) {
      generation++;
      jobs = [];
      historyPages=1;nextCursor=null;
      host.replaceChildren();
      endGrowths();
      dialog?.close();
    }
    if (importButton) {
      updateButton(importButton, {
        disabled:
          !canEditPieces(scope) || importButton.dataset.valid !== "true",
        busy: importButton.dataset.pending === "true",
      });
      permissionNote!.hidden = canEditPieces(scope);
    }
    if (allowed) {
      socket.emit("ensemble:join", scope);
      void refresh();
    }
  }
  function renderJobs() {
    jobMenus.splice(0).forEach((dispose) => dispose());
    host.replaceChildren();
    const visible = jobs.filter((j) => !j.imported_piece_id);
    endGrowths((id) => visible.some((j) => j.id === id));
    host.hidden = !canTranscribe(scope) || !visible.length;
    if (!visible.length) return;
    host.append(el("h2", tr("work")));
    for (const j of visible) {
      const p = jobPresentation(j),
        card = el("article", undefined, transcriptionJobRecipe().root);
      card.dataset.job = j.id;
      const title =
        j.options?.title || j.pages[0]?.original_filename || tr("startTitle");
      card.append(el("h3", title));
      const status = el("p", p.text, transcriptionJobRecipe().pencil);
      status.setAttribute("role", "status");
      card.append(status);
      const segments = el("div", undefined, transcriptionJobRecipe().segments);
      segments.setAttribute("aria-label", p.text);
      segments.append(growthFor(j).canvas);
      p.segments.forEach((s, i) => {
        const bar = el("span", undefined, transcriptionJobRecipe().segment + " " + s);
        bar.title = tr("page", { n: i + 1 });
        segments.append(bar);
      });
      card.append(segments);
      const actions = el("div", undefined, transcriptionJobRecipe().actions);
      // What was read can be used as it is; comparing is an offer, now or later from the song.
      if (j.state === "completed") {
        const compare = button(tr("review"), () => void review(j, title), {
          variant: "standard",
          intent: canEditPieces(scope) ? "quiet" : "secondary",
        });
        if (canEditPieces(scope)) {
          const use = button(tr("import"), () => {
            updateButton(use, { busy: true });
            void take(j, title).catch((e) => {
              updateButton(use, { busy: false });
              status.textContent = errorText(e);
            });
          }, { variant: "standard", intent: "primary" });
          actions.append(use);
        }
        actions.append(compare);
      }
      const menu = el("details"),
        summary = el("summary", "⋯");
      summary.setAttribute("aria-label", title);
      menu.append(summary);
      const items: { label: string; onSelect: () => void }[] = [];
      const action = (kind: string) =>
        items.push({
          label: tr(kind),
          onSelect: () => {
            menu.open = false;
            summary.focus();
            void api(`${base()}/transcriptions/${j.id}/${kind}`, "POST")
              .then(()=>refresh())
              .catch((e) => {
                status.textContent = errorText(e);
              });
          },
        });
      if (["queued", "running"].includes(j.state)) action("cancel");
      if (["failed", "cancelled"].includes(j.state)) action("retry");
      items.push({
        label: tr("original"),
        onSelect: () => {
          menu.open = false;
          summary.focus();
          const page = j.pages[0];
          if (page)
            void resource(`${base()}/originals/${page.object_id}`)
              .then((r) => r.blob())
              .then((b) => download(b, page.original_filename || "original"))
              .catch((e) => {
                status.textContent = errorText(e);
              });
        },
      });
      const built = createMenu({
        variant: "job",
        label: title,
        items,
        onEscape: () => {
          menu.open = false;
          summary.focus();
        },
      });
      jobMenus.push(built.dispose);
      summary.setAttribute("aria-haspopup", "menu");
      summary.setAttribute("aria-controls", built.element.id);
      menu.addEventListener("toggle", () =>
        summary.setAttribute("aria-expanded", String(menu.open)),
      );
      summary.onkeydown = (event) => {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          menu.open = true;
          const choices =
            built.element.querySelectorAll<HTMLElement>("[role=menuitem]");
          (event.key === "ArrowUp"
            ? choices[choices.length - 1]
            : choices[0]
          )?.focus();
        } else if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          menu.open = false;
        }
      };
      menu.append(built.element);
      jobMenus.push(bindRowMenu(menu, built.element));
      actions.append(menu);
      card.append(actions);
      host.append(card);
    }
    if(nextCursor)host.append(button(tr('loadMore'),()=>void refresh(historyPages+1),{variant:'standard'}));
  }
  async function start() {
    sync();
    if (!canTranscribe(scope)) return;
    const limits = await api<{ pdf: number; photo: number; pages: number }>(
      "/transcription/config",
    );
    sync();
    const destination = options.ensemble(),
      path = `/ensembles/${destination}`;
    let key = crypto.randomUUID(),
      lastBody = "";
    let files: Upload[] = [],
      busy = false,
      drag = -1;
    let lyricLanguage = "";
    const d = modal(
      `${tr("startTitle")} ${lang === "de" ? "für" : "for"} ${ensembleById(destination)?.name ?? ""}`,
    );
    dialog = d;
    const choices = el("div", undefined, transcriptionJobRecipe().choices),
      strip = el("div", undefined, transcriptionJobRecipe().photos),
      title = createInput({ variant: "transcription" }),
      language = el("div", undefined, transcriptionJobRecipe().language),
      total = el("p", undefined, transcriptionJobRecipe().pencil),
      notice = el("p", tr("private"), transcriptionJobRecipe().pencil),
      errors = el("p", undefined, transcriptionJobRecipe().error);
    errors.setAttribute("role", "alert");
    title.maxLength = 200;
    title.autocomplete = "off";
    function field(label: string, node: HTMLElement) {
      node.id = `tx-${label}`;
      if (node instanceof HTMLInputElement) {
        d.append(
          createField({
            variant: "transcription",
            layout: "tw:my-section",
            label: tr(label),
            control: node,
          }),
        );
        node.parentElement!.classList.add(...transcriptionJobRecipe().field.split(" "));
        node.previousElementSibling!.classList.add("tx-label");
      } else {
        const wrap = createFieldGroup({ variant: "transcription", labelId: `${node.id}-label`, layout: "tw:my-section", label: tr(label), content: node });
        wrap.classList.add(...transcriptionJobRecipe().field.split(" "));
        wrap.firstElementChild!.classList.add("tx-label");
        d.append(wrap);
      }
    }
    const pdf = el("input"),
      photos = el("input"),
      camera = el("input");
    pdf.type = photos.type = camera.type = "file";
    pdf.accept = "application/pdf";
    photos.accept = "image/jpeg,image/png,image/webp";
    photos.multiple = true;
    camera.accept = "image/jpeg";
    camera.setAttribute("capture", "environment");
    function choose(
      input: HTMLInputElement,
      label: string,
      name: IconName,
      sub: string,
    ) {
      const b = button("", () => input.click(), { variant: "tile" });
      b.innerHTML = icon(name);
      b.append(el("span", tr(label)), el("span", tr(sub), transcriptionJobRecipe().pencil));
      updateButton(b, { pressed: false });
      attachTranscriptionControl(b, transcriptionJobRecipe().tile);
      choices.append(b);
      input.hidden = true;
      d.append(input);
      return b;
    }
    const pdfChoice = choose(pdf, "pdf", "file", "pdfHint"),
      photoChoice = choose(photos, "photos", "camera", "photosHint");
    if (matchMedia("(pointer:coarse)").matches)
      choose(camera, "capture", "camera", "photosHint");
    function setFiles(input: HTMLInputElement, isPdf = false) {
      if (busy) return;
      const added = Array.from(input.files ?? []);
      input.value = "";
      if (isPdf || files.some((f) => f.file.type === "application/pdf")) {
        files.forEach((f) => f.url && URL.revokeObjectURL(f.url));
        files = [];
      }
      for (const file of added) {
        const supported = isPdf
          ? file.type === "application/pdf"
          : ["image/jpeg", "image/png", "image/webp"].includes(file.type);
        files.push({
          file,
          progress: 0,
          error: !supported
            ? tr("unsupported_image_format")
            : file.size > (isPdf ? limits.pdf : limits.photo)
              ? tr("body_too_large")
              : undefined,
        });
      }
      if (isPdf && !title.value)
        title.value = added[0]?.name.replace(/\.pdf$/i, "") ?? "";
      renderFiles();
      for (const f of files)
        if (!isPdf && !f.url && !f.error)
          void photoThumbnail(f.file)
            .then((blob) => {
              if (!d.isConnected || !files.includes(f)) return;
              f.url = URL.createObjectURL(blob);
              renderFiles();
            })
            .catch(() => {
              f.error = tr("invalid_source");
              renderFiles();
            });
    }

    pdf.onchange = () => setFiles(pdf, true);
    photos.onchange = () => setFiles(photos);
    camera.onchange = () => setFiles(camera);
    function renderFiles() {
      title.disabled = busy;
      language
        .querySelectorAll("button")
        .forEach((b) => updateButton(b, { disabled: busy }));
      updateButton(pdfChoice, {
        pressed: files.some((f) => f.file.type === "application/pdf"),
      });
      updateButton(photoChoice, {
        pressed: files.some((f) => f.file.type !== "application/pdf"),
      });
      strip.replaceChildren();
      files.forEach((f, i) => {
        const tile = el("div", undefined, transcriptionJobRecipe().photo);
        tile.draggable = !busy;
        tile.ondragstart = (e) => {
          drag = i;
          e.dataTransfer?.setData("text/plain", String(i));
        };
        tile.ondragover = (e) => e.preventDefault();
        tile.ondrop = (e) => {
          e.preventDefault();
          if (!busy) {
            files = reorderPhotos(files, drag, i);
            renderFiles();
          }
        };
        if (f.url) {
          const img = el("img");
          img.src = f.url;
          img.alt = tr("page", { n: i + 1 });
          tile.append(img);
        }
        tile.append(el("span", `${i + 1}. ${f.file.name}`));
        const controls = el("div", undefined, transcriptionJobRecipe().actions);
        for (const [label, delta] of [
          ["left", -1],
          ["right", 1],
        ] as const) {
          const b = button(
            delta < 0 ? "←" : "→",
            () => {
              files = reorderPhotos(files, i, i + delta);
              renderFiles();
            },
            { variant: "standard", size: "compact" },
          );
          b.setAttribute("aria-label", tr(label));
          updateButton(b, {
            disabled: busy || i + delta < 0 || i + delta >= files.length,
          });
          controls.append(b);
        }
        const remove = button(
          tr("remove"),
          () => {
            if (f.url) URL.revokeObjectURL(f.url);
            files.splice(i, 1);
            renderFiles();
          },
          { variant: "standard", size: "compact" },
        );
        updateButton(remove, { disabled: busy });
        controls.append(remove);
        tile.append(controls);
        const progress = el("progress");
        progress.max = 100;
        progress.value = f.progress;
        progress.setAttribute("aria-label", f.file.name);
        tile.append(progress);
        if (f.error) tile.append(el("p", f.error, transcriptionJobRecipe().error));
        strip.append(tile);
      });
      total.textContent = tr("pages", {
        n: files.reduce((n, f) => n + (f.pages ?? 1), 0),
        size: (
          files.reduce((n, f) => n + f.file.size, 0) /
          1024 /
          1024
        ).toLocaleString(lang === "de" ? "de-DE" : "en-US", {
          minimumFractionDigits: 1,
          maximumFractionDigits: 1,
        }),
      });
      updateButton(submit, {
        disabled:
          !files.length ||
          files.some((f) => !!f.error) ||
          files.reduce((n, f) => n + (f.pages ?? 1), 0) > limits.pages,
        busy,
      });
      if (errors.textContent === tr("page_limit")) errors.textContent = "";
      if (files.reduce((n, f) => n + (f.pages ?? 1), 0) > limits.pages)
        errors.textContent = tr("page_limit");
      choices
        .querySelectorAll("button")
        .forEach((b) => updateButton(b, { disabled: busy }));
    }
    language.setAttribute("role", "group");
    for (const value of ["de", "en", "la", "other", ""]) {
      if (language.childElementCount)
        language.append(el("span", "·", transcriptionJobRecipe().pencil));
      const chip = button(
        value ? tr(value) : "—",
        () => {
          lyricLanguage = value;
          language
            .querySelectorAll("button")
            .forEach((b) =>
              updateButton(b, { pressed: b.dataset.value === value }),
            );
        },
        { variant: "transcription-language" },
      );
      chip.dataset.value = value;
      updateButton(chip, { pressed: value === "" });
      language.append(chip);
    }
    const submit = button(tr("start"), () => void upload(), {
      variant: "standard",
      intent: "primary",
      layout: ["tw:w-full", "tw:mt-inline"],
    });
    async function upload() {
      if (busy || !canTranscribe(destination)) return;
      busy = true;
      errors.textContent = "";
      renderFiles();
      try {
        for (const f of files) {
          if (f.id) continue;
          await new Promise<void>((resolve, reject) => {
            const xhr = new XMLHttpRequest();
            xhr.open("POST", "/api" + path + "/originals");
            xhr.setRequestHeader(
              "X-Original-Filename",
              encodeURIComponent(f.file.name),
            );
            xhr.upload.onprogress = (e) => {
              if (e.lengthComputable) {
                f.progress = (e.loaded / e.total) * 100;
                renderFiles();
              }
            };
            xhr.onload = () => {
              let data;
              try {
                data = JSON.parse(xhr.responseText);
              } catch {
                reject(new ApiError("error", xhr.status));
                return;
              }
              if (xhr.status >= 200 && xhr.status < 300) {
                f.id = data.id;
                f.pages = data.pages;
                resolve();
              } else {
                errors.textContent = tr(data.code);
                reject(new ApiError(data.code, xhr.status));
              }
            };
            xhr.onerror = () => reject(new Error("network"));
            d.addEventListener("close", () => xhr.abort(), { once: true });
            xhr.onabort = () => reject(new Error("aborted"));
            xhr.send(f.file);
          });
        }
        const body = JSON.stringify({
          sourceObjects: files.map((f) => f.id),
          options: {
            title: title.value,
            ...(lyricLanguage ? { language: lyricLanguage } : {}),
          },
        });
        if (body !== lastBody) {
          key = crypto.randomUUID();
          lastBody = body;
        }
        const r = await fetch("/api" + path + "/transcriptions", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": key,
          },
          body,
        });
        if (!r.ok) {
          const data = await r.json();
          throw new ApiError(data.code, r.status);
        }
        d.close();
        await refresh();
      } catch (e) {
        errors.textContent = errorText(e);
      } finally {
        busy = false;
        if (d.isConnected) renderFiles();
      }
    }
    attachTranscriptionControl(submit, transcriptionJobRecipe().start);
    d.append(choices, strip);
    field("title", title);
    field("language", language);
    d.append(total, notice, errors, submit);
    renderFiles();
    d.addEventListener("close", () => {
      files.forEach((f) => f.url && URL.revokeObjectURL(f.url));
      if (dialog === d) dialog = undefined;
    });
  }
  /** Adds what was read to the repertoire and opens it. */
  async function take(job: TranscriptionJob, title: string, known?: string) {
    const path = `/ensembles/${scope}/transcriptions/${job.id}`;
    const xml = known ?? (await (await resource(path + "/result")).text());
    const piece = await api<{ id: string }>(path + "/import", "POST");
    dialog?.close();
    await refresh();
    await options.open(xml, title, piece.id);
  }
  /** kept: it is in the repertoire already and is only looked at once more. */
  async function review(job: TranscriptionJob, title: string, kept = false) {
    const destination = scope,
      path = `/ensembles/${destination}/transcriptions/${job.id}`,
      recipe = transcriptionJobRecipe(),
      d = modal(title, true);
    dialog = d;
    const error = el("p", undefined, recipe.error);
    error.setAttribute("role", "alert");
    d.append(error);
    try {
      const [xml, report, comparison] = await Promise.all([
        resource(path + "/result").then((r) => r.text()),
        api<ScanReport>(path + "/report"),
        api<Comparison | null>(path + "/comparison"),
      ]);
      if (!d.isConnected) return;
      const parts = partsOf(xml),
        items = reviewItems(report, parts.map((p) => p.id)),
        places = report.engine?.places ?? null,
        layout = el("div", undefined, recipe.reviewLayout),
        main = el("div", undefined, recipe.scoreWrap),
        score = el("div", undefined, recipe.score),
        content = el("div", undefined, recipe.scoreContent),
        panel = el("aside", undefined, recipe.reviewPanel);
      const sides = { job, title, xml, report, items, parts, panel, main, error, dialog: d, kept };
      if (comparison?.systems.length && places && (await compareView(comparison, sides))) return;
      if (!d.isConnected) return;
      score.tabIndex = 0;
      score.append(content);
      let engraved: ScanScore | undefined, listening: ScanListen | undefined, comparing = false, chosen: number | null = null;

      // The original: every page it was read from, moving along with the score.
      const placeOf = (measure: number): Place | undefined => {
        const known = places?.printed[places.sung[measure - 1] ?? -1];
        if (known) return known;
        const page = report.measures.find((m) => m.measure <= measure && (m.endMeasure ?? m.measure) >= measure)?.page;
        return page ? { page, shape: null, staves: [] } : undefined;
      };
      /** The printed staves of some parts of the result; null: all of them, or not known. */
      const printedLines = (of: number[] | null | undefined) => {
        const lines = of?.map((i) => places?.lines[i] ?? null);
        return lines?.length && lines.every((l) => l !== null) ? [...new Set(lines)] : null;
      };
      const original = new ScanOriginal({
        pages: job.pages,
        load: (page, signal) => resource(`/ensembles/${destination}/originals/${page.object_id}/pages/${page.source_page}`, signal).then((r) => r.blob()),
        label: (n) => tr("page", { n }),
        failed: errorText,
        onLayout: () => follow(),
        onPick: (page, x, y) => {
          const printed = places?.printed.findIndex((p) => p.page === page && p.shape && inside(p.shape, x, y)) ?? -1;
          if (printed < 0) return;
          // A repeated measure: the time it is sung that is nearest to where the score stands.
          const sung = places!.sung.flatMap((p, i) => (p === printed ? [i + 1] : [])), here = current();
          const measure = sung.sort((a, b) => Math.abs(a - here) - Math.abs(b - here))[0];
          if (measure) pick(measure, true);
        },
      });
      original.showPhoto(true); // people want to see exactly what was photographed
      original.root.hidden = true;
      main.append(score, original.root);
      let anchors: { from: number; to: number }[] = [];
      function measureUp() {
        const middle = (s: { top: number; bottom: number }) => (s.top + s.bottom) / 2;
        anchors = (engraved?.rows ?? []).flatMap((row) => {
          const spots = row.measures.flatMap((m) => { const place = placeOf(m), spot = place && original.spot(place); return spot ? [middle(spot)] : []; });
          return spots.length ? [{ from: content.offsetTop + middle(row), to: spots.reduce((a, b) => a + b, 0) / spots.length }] : [];
        });
      }
      /** Both columns show the same place at the same height; at the top and at the end they meet. */
      function follow() {
        if (original.root.hidden || !d.isConnected) return;
        measureUp();
        slide();
      }
      function slide() {
        if (original.root.hidden) return;
        const room = score.scrollHeight - score.clientHeight, share = room > 4 ? score.scrollTop / room : 0;
        const to = alongside(score.scrollTop + share * score.clientHeight, anchors);
        if (to !== null && room > 4) original.root.scrollTop = share <= 0 ? 0 : to - share * original.root.clientHeight;
      }
      score.addEventListener("scroll", () => { if (performance.now() > led) slide(); }, { passive: true });
      /** What is playing is seen in the original too, even where a line there breaks off earlier or on another page. */
      let led = 0;
      function bringOriginal(measure: number) {
        const place = placeOf(measure), spot = place && !original.root.hidden && original.spot(place), view = original.root.clientHeight;
        if (!spot) return;
        led = performance.now() + 900;
        original.root.scrollTo({ top: (spot.top + spot.bottom - view) / 2, behavior: "smooth" });
      }
      const current = () => {
        const room = score.scrollHeight - score.clientHeight, share = room > 4 ? score.scrollTop / room : 0;
        const y = score.scrollTop + share * score.clientHeight - content.offsetTop;
        return engraved?.rows.find((r) => r.bottom >= y)?.measures[0] ?? 1;
      };
      /** A press on a measure, on either side: the same one is shown on the other, and heard from there. */
      function pick(measure: number, bring = false) {
        const item = items.findIndex((i) => i.measure && i.measure <= measure && (i.endMeasure ?? i.measure) >= measure);
        select(item < 0 ? null : item);
        if (bring) engraved?.reveal(measure);
        if (listening) listening.seek(measure);
        else light(measure, null);
      }
      function light(measure: number | null, of: number[] | null) {
        const place = measure === null ? undefined : placeOf(measure);
        original.light(place ?? null, printedLines(of));
      }
      function select(id: number | null) {
        chosen = id;
        original.select(id);
        content.querySelectorAll<SVGElement>("[data-item]").forEach((m) => { m.dataset.selected = String(m.dataset.item === String(id)); });
        list.querySelectorAll("button").forEach((b, i) => b.setAttribute("aria-current", String(i === id)));
      }

      const beside = createSwitch({ mode: "checkbox", variant: "comparison", label: tr("compare"), checked: false, onChange: setComparison });
      const narrowToggle = createButton({ text: tr("showOriginal"), pressed: false, onClick: () => setComparison(!comparing) });
      const narrowControls = el("div", undefined, recipe.comparisonToggle);
      narrowControls.append(narrowToggle);
      const views = el("div", undefined, recipe.views);
      views.append(beside);
      // Above the panes, so switching back never requires scrolling through the review form.
      function setComparison(checked: boolean) {
        comparing = checked;
        main.dataset.comparison = checked ? "original" : "score";
        updateSwitch(beside, { variant: "comparison", label: tr("compare"), checked });
        updateButton(narrowToggle, { text: tr(checked ? "showScore" : "showOriginal"), pressed: checked });
        original.root.hidden = !checked;
        requestAnimationFrame(() => {
          engraved?.layout();
          follow();
          // On a phone only one of the two is seen: the original opens where the score stood.
          const place = placeOf(chosen === null ? current() : items[chosen].measure ?? current()), spot = place && original.spot(place);
          if (checked && spot && !score.clientHeight) original.root.scrollTop = spot.top - original.root.clientHeight / 4;
        });
      }

      const say = (text: string) => el("p", text, recipe.pencil);
      const uncertain = items.filter((i) => i.kind === "uncertainty").length, warnings = items.length - uncertain, engine = report.engine;
      panel.append(el("h2", tr(report.validation?.structurallyValid ? "compareHint" : "invalid")));
      const told = el("div", undefined, recipe.told);
      // Without the lines of the original there is nothing to lay beside the notes, and nothing to change.
      if (engine && !comparison) told.append(say(tr("olderScan")));
      if (engine?.failedSystems) told.append(say(tr("missing", { n: engine.failedSystems })));
      if (uncertain) told.append(say(tr("doubt", { n: uncertain })));
      else if (engine?.secondReading === "ok" && !warnings) told.append(say(tr("noDoubts")));
      if (engine && engine.secondReading !== "ok") told.append(say(tr("uncheckedAll")));
      if (warnings) told.append(say(tr(warnings === 1 ? "warningCountOne" : "warningCountOther", { n: warnings })));
      if (engine?.syllablesMissing) told.append(say(tr("syllables", { n: engine.syllablesMissing })));
      const actions = el("div", undefined, recipe.reviewActions);
      panel.append(told, actions, views);
      const list = el("ul", undefined, recipe.reviewItems);
      function focusItem(id: number) {
        const item = items[id];
        if (!comparing && item.page) setComparison(true);
        select(id);
        if (!item.measure) return;
        engraved?.reveal(item.measure);
        if (listening) listening.seek(item.measure);
        else light(item.measure, item.lines ?? null);
      }
      items.forEach((item, id) => {
        const li = el("li"),
          who = item.lines?.length && item.lines.length < parts.length ? item.lines.map((i) => parts[i]?.name ?? "").filter(Boolean).join(", ") : item.part ? tr("voice") + " " + item.part : "",
          where = !item.measure ? "" : item.endMeasure && item.endMeasure > item.measure ? tr("measures", { n: item.measure, m: item.endMeasure }) : tr("measure", { n: item.measure }),
          b = button([where, who, item.message ?? reason(item.code)].filter(Boolean).join(" · "), () => focusItem(id), { variant: "review-item" }),
          glyph = el("span", item.kind === "warning" ? "!" : "?", `${recipe.glyph} ${item.kind}`);
        glyph.setAttribute("aria-hidden", "true");
        b.classList.add("tx-review-item");
        b.prepend(glyph);
        b.setAttribute("aria-label", `${tr(item.kind)}: ${b.textContent}`);
        b.title = tr(item.kind) + (item.message ? ": " + item.message : "");
        li.append(b);
        list.append(li);
      });
      panel.append(list);
      for (const p of job.pages)
        if (p.state === "skipped")
          panel.append(
            el("p", tr("skipped", { n: p.page_number + 1 }), recipe.pencil),
          );
      // Listening: what sounds is lit on both sides.
      const listenButton = takeOrListen(sides, actions, () => toggleListening());
      let shown = "", touched = 0, row: unknown;
      const byHand = () => { touched = performance.now(); };
      for (const side of [score, original.root]) for (const event of ["wheel", "touchmove", "keydown"] as const) side.addEventListener(event, byHand, { passive: true });
      function toggleListening() {
        if (listening) {
          listening.dispose();
          listening = undefined;
          engraved?.show(null, null);
          light(null, null);
        } else {
          shown = "";
          row = undefined;
          listening = new ScanListen(parseMusicXML(xml), {
            mayPlay: options.beforeListen,
            onClose: toggleListening,
            onBeat: (beat, of, playing) => {
              if (!engraved || !listening) return;
              const { measure, q } = engraved.at(beat, listening.measureStarts);
              engraved.show(q, of && parts.flatMap((p, i) => (of.includes(i) ? p.staves : [])));
              const key = measure + "|" + of;
              if (key === shown) return;
              shown = key;
              light(measure, of);
              // Along with the music, line by line, unless someone is just looking elsewhere.
              const next = engraved.rowOf(measure);
              if (playing && performance.now() - touched > 3000) {
                if (next !== row) engraved.reveal(measure);
                bringOriginal(measure);
              }
              row = next;
            },
          });
          listenButton.after(listening.root);
          listening.seek(chosen === null ? current() : items[chosen].measure ?? 1);
        }
        updateButton(listenButton, { pressed: !!listening });
        requestAnimationFrame(() => { engraved?.layout(); follow(); });
      }
      layout.append(main, panel);
      d.append(narrowControls, layout);
      const resized = new ResizeObserver(() => { engraved?.layout(); follow(); });
      d.addEventListener("close", () => {
        listening?.dispose();
        listening = undefined;
        resized.disconnect();
        original.dispose();
        importButton = undefined;
        permissionNote = undefined;
        if (dialog === d) dialog = undefined;
      });
      const [{ default: create }, { VerovioToolkit }] = await Promise.all([
        import("verovio/wasm"),
        import("verovio/esm"),
      ]);
      if (!d.isConnected) return;
      const toolkit = new VerovioToolkit(await create());
      toolkit.setOptions({
        scale: 45,
        pageWidth: matchBreakpoint("score", "below").matches ? 900 : 1800,
        pageHeight: matchBreakpoint("score", "below").matches ? 1200 : 2400,
        adjustPageHeight: true,
        svgViewBox: true,
        header: "none",
        footer: "none",
        breaks: "auto",
      });
      const doc = new DOMParser().parseFromString(xml, "application/xml");
      doc
        .querySelectorAll("part")
        .item(0)
        ?.querySelectorAll("measure")
        .forEach((m, i) => m.setAttribute("id", `review-measure-${i + 1}`));
      doc.querySelectorAll("multiple-rest").forEach((rest) => rest.remove());
      if (!toolkit.loadData(new XMLSerializer().serializeToString(doc)))
        throw new Error("engrave");
      for (let page = 1; page <= toolkit.getPageCount(); page++) {
        const container = el("div", undefined, recipe.scorePage);
        container.append(safeSvg(toolkit.renderToSVG(page)));
        content.append(container);
      }
      const timemap = toolkit.renderToTimemap({ includeMeasures: true, includeRests: true });
      // MusicXML ids survive Verovio layout; never renumber rendered systems.
      // Expand multi-measure rests in this review-only copy so every annotated bar is visible.
      const ns = "http://www.w3.org/2000/svg";
      const measures = [...content.querySelectorAll<SVGGraphicsElement>("g.measure")];
      const bounds = new Map<Element, DOMRect>(), washes: [Element, SVGElement][] = [];
      const box = (node: SVGGraphicsElement) => { let b = bounds.get(node); if (!b) bounds.set(node, b = node.getBBox()); return b; };
      const nodesOf = new Map<Element, SVGGraphicsElement[]>(measures.map((m) => [m, [...m.querySelectorAll<SVGGraphicsElement>(":scope > g.staff")]]));
      items.forEach((item, id) => {
        for (let n = item.measure ?? Infinity; n <= (item.endMeasure ?? item.measure ?? 0); n++) {
          const target = measures[n - 1];
          if (!target) continue;
          const staves = nodesOf.get(target)!, about = item.lines?.flatMap((i) => parts[i]?.staves ?? []).flatMap((s) => (staves[s] ? [staves[s]] : [])) ?? [];
          for (const node of about.length ? about : [target]) {
            const b = box(node), rect = document.createElementNS(ns, "rect");
            for (const [k, v] of Object.entries({ x: b.x, y: b.y - 60, width: b.width, height: b.height + 120, rx: 60 })) rect.setAttribute(k, String(v));
            rect.classList.add(...recipe.wash.split(" "));
            rect.dataset.item = String(id);
            washes.push([target, rect]);
          }
          if (item.kind === "warning" && n === item.measure) {
            const b = box(target), mark = document.createElementNS(ns, "text"), circle = document.createElementNS(ns, "circle");
            mark.setAttribute("x", String(b.x));
            mark.setAttribute("y", String(b.y - 20));
            mark.setAttribute("font-size", "320");
            mark.classList.add(...(recipe.mark + " warning").split(" "));
            mark.textContent = "!";
            circle.setAttribute("cx", String(b.x + 80));
            circle.setAttribute("cy", String(b.y - 125));
            circle.setAttribute("r", "155");
            circle.classList.add(...recipe.markRing.split(" "));
            washes.push([target, circle], [target, mark]);
          }
        }
      });
      // After all measuring: a tint counted into a measure's own size would grow the next one.
      for (const [target, node] of washes) if (node instanceof SVGRectElement) target.prepend(node); else target.append(node);
      // Fit the engraved content, including review marks, rather than the source paper size.
      // Cap at 1.8× Verovio's natural scale so short results remain comfortable to read.
      for (const container of content.querySelectorAll<HTMLElement>(
        ".tx-score-page",
      )) {
        const svg = container.querySelector<SVGSVGElement>("svg")!,
          definition = svg.querySelector<SVGSVGElement>(".definition-scale"),
          margin = svg.querySelector<SVGGraphicsElement>(".page-margin");
        if (!definition || !margin) continue;
        const bounds = margin.getBBox(),
          padding = 300;
        if (!bounds.width || !bounds.height) continue;
        const scale =
            svg.viewBox.baseVal.width / definition.viewBox.baseVal.width,
          width = bounds.width + padding * 2,
          height = bounds.height + padding * 2;
        definition.setAttribute(
          "viewBox",
          `${bounds.x + 500 - padding} ${bounds.y + 500 - padding} ${width} ${height}`,
        );
        svg.setAttribute("viewBox", `0 0 ${width * scale} ${height * scale}`);
        container.style.maxWidth = `${Math.min(900, width * scale * 1.8)}px`;
      }
      engraved = new ScanScore(score, content, timemap);
      content.addEventListener("click", (event) => {
        const measure = engraved?.pick(event.target as Element);
        if (measure) pick(measure);
      });
      original.mark(items.flatMap((item, id) => (item.measure ? [{ id, lines: printedLines(item.lines), measures: Array.from({ length: (item.endMeasure ?? item.measure) - item.measure + 1 }, (_, i) => item.measure! + i) }] : [])), placeOf);
      resized.observe(content);
      // Side by side from the start where there is room: comparing is what this view is for.
      if (!matchBreakpoint("panel", "below").matches) setComparison(true);
    } catch (e) {
      console.error("Transcription review failed", e);
      error.textContent = errorText(e);
    }
  }
  interface Sides {
    job: TranscriptionJob; title: string; xml: string; report: ScanReport; items: ReviewItem[]; parts: ReturnType<typeof partsOf>;
    panel: HTMLElement; main: HTMLElement; error: HTMLElement; dialog: HTMLDialogElement; kept: boolean;
    /** The result with everything corrected in it, once that is saved. */
    latest?: () => Promise<string>;
  }
  /** The two things one can do with a scan besides looking at it. Returns the button for listening. */
  function takeOrListen(sides: Sides, actions: HTMLElement, listen: () => void) {
    const { job, title, xml, report, error, kept } = sides, destination = scope;
    const listenButton = button(tr("listen"), listen, { variant: "standard", pressed: false });
    if (kept) {
      actions.append(listenButton);
      return listenButton;
    }
    const valid = !!report.validation?.structurallyValid;
    const b = (importButton = button(tr("import"), () => {
      if (b.disabled || b.dataset.pending === "true") return;
      updateButton(b, { busy: true });
      b.dataset.pending = "true";
      void (sides.latest?.() ?? Promise.resolve(xml)).then((now) => take(job, title, now)).catch((e) => {
        error.textContent = errorText(e);
        b.dataset.pending = "false";
        updateButton(b, { busy: false, disabled: !canEditPieces(destination) });
      });
    }, { variant: "standard", intent: "primary" }));
    b.dataset.valid = String(valid);
    updateButton(b, { disabled: !canEditPieces(destination) || !valid });
    permissionNote = el("p", tr("needEditor"), transcriptionJobRecipe().pencil);
    permissionNote.hidden = canEditPieces(destination);
    actions.append(b, listenButton, permissionNote);
    return listenButton;
  }
  /** The original and the notes line by line and measure by measure. False: it can't be shown, the older view can. */
  async function compareView(comparison: Comparison, sides: Sides): Promise<boolean> {
    const { job, xml, report, items, parts, panel, main, dialog: d } = sides, recipe = transcriptionJobRecipe(), destination = scope;
    const engine = report.engine!, places = engine.places!, layout = el("div", undefined, recipe.reviewLayout);
    const printedParts = (of: number[] | null) => {
      const known = of?.map((i) => places.lines[i] ?? null);
      return known?.length && known.every((p): p is number => p !== null) ? [...new Set(known)] : null;
    };
    const who = (item: ReviewItem) => (item.lines?.length && item.lines.length < parts.length ? item.lines.map((i) => parts[i]?.name ?? "").filter(Boolean).join(", ") : "");
    const stops = printedStops(report, items).map((s) => ({ measure: s.measure, parts: s.parts, why: s.items.map((i) => [who(i), i.message ?? reason(i.code)].filter(Boolean).join(": ")) }));
    let listening: ScanListen | undefined, sung = 1;
    const path = `/ensembles/${destination}/transcriptions/${job.id}`, stored = comparison.edits ?? { revision: 0, cells: [], settled: [] };
    let revision = stored.revision, inSong = comparison.songRevision ?? 0;
    // As it was read: what is corrected here is laid over it anew each time.
    const read = stored.cells.length ? await resource(path + "/result?read=1").then((r) => r.text()) : xml;
    const parse = (text: string) => new DOMParser().parseFromString(text, "application/xml");
    const song = () => {
      const { cells } = compare.edits.edits;
      if (!cells.length) return read;
      const doc = parse(read);
      applyEdits(doc, parse(comparison.printed), cells, (i) => places.lines[i] ?? null, (i) => places.sung[i] ?? null);
      return new XMLSerializer().serializeToString(doc);
    };
    const unsaved = el("p", tr("notKept"), recipe.pencil);
    unsaved.hidden = true;
    unsaved.setAttribute("role", "status");
    const saver = new EditsSaver({ cells: stored.cells, settled: stored.settled }, async (change) => {
      revision = (await api<{ revision: number }>(path + "/edits", "POST", change)).revision;
      offer();
    }, (failed) => { unsaved.hidden = !failed; });
    let refreshing = 0;
    sides.latest = async () => { await saver.flush(); return song(); };
    /** A repeated measure is printed once: the time it is sung that is nearest to where the music stands. */
    const timeOf = (printed: number) => places.sung.flatMap((p, i) => (p === printed ? [i + 1] : [])).sort((a, b) => Math.abs(a - sung) - Math.abs(b - sung))[0];
    const compare = new ScanCompare(comparison, stops, {
      load: (page, signal) => {
        const p = job.pages[page - 1];
        if (!p) throw new Error("page");
        return resource(`/ensembles/${destination}/originals/${p.object_id}/pages/${p.source_page}`, signal).then((r) => r.blob());
      },
      onPick: (printed) => { const n = timeOf(printed); if (n) { sung = n; listening?.seek(n); } },
      onEdit: (edits) => {
        saver.push(edits);
        clearTimeout(refreshing);
        if (listening) refreshing = window.setTimeout(() => listening?.update(parseMusicXML(song())), 150);
      },
    });
    d.addEventListener("close", () => { clearTimeout(refreshing); void saver.flush().catch(() => {}); listening?.dispose(); listening = undefined; compare.dispose(); });
    const actions = el("div", undefined, recipe.reviewActions), told = el("div", undefined, recipe.told), say = (text: string) => told.append(el("p", text, recipe.pencil));
    const missing = comparison.systems.filter((s) => !s.numbers.length).length || engine.failedSystems;
    if (missing) say(tr("missing", { n: missing }));
    if (engine.secondReading !== "ok") say(tr("uncheckedAll"));
    if (engine.syllablesMissing) say(tr("syllables", { n: engine.syllablesMissing }));
    for (const p of job.pages) if (p.state === "skipped") say(tr("skipped", { n: p.page_number + 1 }));
    const listenButton = takeOrListen(sides, actions, () => {
      if (listening) {
        listening.dispose();
        listening = undefined;
        compare.sound(null);
      } else {
        const score = parseMusicXML(song());
        listening = new ScanListen(score, {
          mayPlay: options.beforeListen,
          onClose: () => listenButton.click(),
          onBeat: (beat, of, playing) => {
            const starts = listening?.measureStarts;
            if (!starts) return;
            const i = Math.max(0, starts.findLastIndex((s) => s <= beat + 1e-6));
            sung = i + 1;
            compare.sound(places.sung[i] ?? null, beat - starts[i], (starts[i + 1] ?? score.totalBeats) - starts[i], printedParts(of), playing);
          },
        });
        listenButton.after(listening.root);
        listening.seek(timeOf(compare.here) ?? 1);
      }
      updateButton(listenButton, { pressed: !!listening });
    });
    // Already a song: what was corrected since then goes there only when someone says so.
    const update = button(tr("updateSong"), () => {
      if (update.dataset.pending === "true" || !job.imported_piece_id) return;
      const id = job.imported_piece_id;
      update.dataset.pending = "true";
      updateButton(update, { busy: true });
      void saver.flush().then(async () => {
        await api(path + "/update-song", "POST");
        inSong = revision;
        d.close();
        await options.open(song(), sides.title, id);
      }).catch((e) => {
        sides.error.textContent = errorText(e);
        update.dataset.pending = "false";
        updateButton(update, { busy: false });
      });
    }, { variant: "standard", intent: "primary" });
    const offer = () => { update.hidden = !sides.kept || revision <= inSong || !canEditPieces(destination); };
    offer();
    actions.prepend(update);
    told.append(unsaved);
    main.append(compare.stage);
    main.classList.add(...scanCompareRecipe().held.split(" "));
    panel.append(actions, told, compare.controls);
    layout.append(main, panel);
    d.append(layout);
    try {
      await compare.open();
      return true;
    } catch (e) {
      console.error("Comparison not available", e);
      compare.dispose();
      layout.remove();
      main.replaceChildren();
      panel.replaceChildren();
      return false;
    }
  }
  entry.onclick = () =>
    void start().catch((e) => {
      host.replaceChildren(el("p", errorText(e), transcriptionJobRecipe().error));
    });
  socket.on("connect", sync);
  const onProgress = (event: { ensembleId: string; jobId: string }) => {
    if (event.ensembleId !== scope) return;
    const g = generation;
    void api<TranscriptionJob>(`${base()}/transcriptions/${event.jobId}`)
      .then((job) => {
        if (g !== generation) return;
        const known = jobs.find((j) => j.id === job.id);
        const rest = (j: TranscriptionJob) => JSON.stringify([jobPresentation(j), j.state, j.stage, j.options]);
        if (known && growths.has(job.id) && rest(known) === rest(job)) {
          // Only read further: the lines grow, the card and an open menu stay.
          known.read = job.read;
          growthFor(known);
          return;
        }
        jobs = [job, ...jobs.filter((j) => j.id !== job.id)].sort((a, b) =>
          String(b.created_at ?? "").localeCompare(String(a.created_at ?? "")),
        );
        renderJobs();
      })
      .catch(() => void refresh());
  };
  socket.on("transcription:progress", onProgress);
  window.addEventListener("offline:changed", sync);
  window.addEventListener("membership:changed", sync);
  window.addEventListener("ensemble:changed", sync);
  const timer = setInterval(() => void refresh(), 8000);
  sync();
  return {
    refresh: sync,
    /** Whether a scan can be looked at here and now. */
    comparable: () => canTranscribe(options.ensemble()),
    /** Back from a song to the scan it came from. */
    async compare(id: string, title: string) {
      sync();
      await review(await api<TranscriptionJob>(`${base()}/transcriptions/${id}`), title, true);
    },
    dispose() {
      jobMenus.splice(0).forEach((dispose) => dispose());
      endGrowths();
      clearInterval(timer);
      socket.off("connect", sync);
      socket.off("transcription:progress", onProgress);
      window.removeEventListener("offline:changed", sync);
      window.removeEventListener("membership:changed", sync);
      window.removeEventListener("ensemble:changed", sync);
      dialog?.close();
    },
  };
}
/** Plain language groupings cover structural diagnostic families without exposing validator codes. */
/** The parts of a result and which staves of its engraving are theirs (a piano has two). */
function partsOf(xml: string): { id: string; name: string; staves: number[] }[] {
  const doc = new DOMParser().parseFromString(xml, "application/xml"), names = [...doc.querySelectorAll("part-list > score-part > part-name")].map((n) => n.textContent?.trim() ?? "");
  let next = 0;
  return [...doc.querySelectorAll("score-partwise > part")].map((part, i) => {
    const count = Math.max(1, ...[...part.querySelectorAll("attributes > staves")].map((s) => Number(s.textContent) || 1));
    return { id: part.id, name: names[i] ?? "", staves: Array.from({ length: count }, () => next++) };
  });
}
function reason(code: string) {
  if (code === "reviewPassage" || code.startsWith("uncertain")) return tr(code);
  if (/tie|slur/.test(code)) return tr("checkTies");
  if (/duration|alignment|meter|pickup/.test(code)) return tr("checkTiming");
  if (/identity|part|tacet/.test(code)) return tr("checkVoice");
  if (/lyric/.test(code)) return tr("checkLyrics");
  if (/key|clef|time/.test(code)) return tr("checkNotation");
  return tr("unknown");
}
