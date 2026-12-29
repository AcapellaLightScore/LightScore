import { shouldHandlePlayerShortcut } from './player-shortcuts';
import { assignVoiceNumbers, voiceColor } from './voiceIdentity';
import { themeRegistry } from './design-system/theme';
import { appShellRecipe, landingRecipe } from "./design-system/recipes/shell";
import { libraryPartRecipe } from './design-system/recipes/library';
import { createMainScreen, createPanelPart, createSectionMark, createOffsetControl, createCheckbox, createPlayerPart, createVoiceRow, createVoiceChip, createSoundSwitch, createMixerVolume, createPlayerGlyph, createButton, updateButton, updateField, createLoading, createEmptyState, createSwitch, updateSwitch, createStatus, createAccountPart, createIconButton, createInput, createField, createCard, createBadge, createLibraryPart, updateLibraryBanner, createDialog, createSheet, createMenu, createMenuOverlay, toast } from './design-system/dom';
import { matchBreakpoint, hasExperimentalAppearance, setAppearanceRehearsing } from './design-system/theme';
import { localLibrary } from './local-library';
import { appendAdminAccountLink } from './admin-account';
import { isOffline } from './offline-state';
import { off } from './offline-text';
import { registerOfflineWorker } from './offline-worker';
import { offlineStorageAvailable, offlineAccountId, purgeAccount, purgeEnsemble, restoreIdentity } from './offline-store';
import { preparePieces, preparePiece, unpreparePiece, isPrepared, offlineUsage, removeOfflineEnsemble } from './library';
import { installTranscription } from './transcription';
import { tr } from './i18n';
import { playbackDriftMs } from './rehearsal/schedule';
import { timingFromScore, timingMatches, secondsAt } from './rehearsal/timeline';
import { positionAt, lateJoin } from './rehearsal/controller';
import { PlayerSession } from './rehearsal/player-session';
import { clearLoopCommands, preferenceCommands, SeekCoalescer } from './rehearsal/player-controls';
import type { Command, RehearsalState } from './rehearsal/contract';
import { io as accountSocket } from "socket.io-client";
import { api } from './domain-client';
import { createEnsembleSheet, membersSheet, leaveEnsemble } from './ensemble-ui';
import { pt, domainError } from './i18n';
// CSS and self-hosted fonts load eagerly through design-system/app.css in both shells.
import { parseMusicXML, splitStaves } from './musicxml';
import { parseMIDI } from './midi';
import { AudioEngine, onAudioStateChange, unlockAudio, type PartMixState, type Sound } from './audioEngine';
import { distinctTones, startTonesLeadSec } from './startTones';
import { VoiceLight, type VoiceSource } from './voice/voiceLight';
import { PianoRoll, RULER_HEIGHT_PX, type LoopRegion } from './pianoRoll';
import { StaffView } from './staffView';
import { OverviewStrip } from './overview';
import { measureAtBeat, playedBeat, type Score } from './score';
import { tempoMapOf } from './tempoMap';
import { singing, singingKey, timelineOf, type Timeline } from './singing';
import { clearLibrary, scoreBody, deleteImportedSong, readScoreFile, saveSongOrder, songOrder, saveImportedSong, saveScanMarks, saveSongConfig, saveSongSections, subscribeToSongs, updateSongMetadata, saveVoiceNumbers, type ScanMark, type SongFormat, type StoredSong, type VoiceClef } from './library';
const serverLibraryEnabled = true;
import { animateRibbons, drawMark, prepareCanvas } from './artwork';
import { RepertoirePictures } from './booklet';
import { closeBooklet, openBooklet, prepareBooklets, type Opening } from './opening';
import { layLinen } from './linen';
import { DeskLamp } from './deskLamp';
import { HouseLight } from './houseLight';
import { ViewChange } from './viewChange';
import { facesReady } from './faces';
import { composerName, composerOrder, voicing } from './pieceFacts';
import { strandsFromScore, type Strands } from './strands';
import { icon } from './icons';
import { countLabel, keyName, lang, setLang, t, type MessageKey } from './i18n';
import { subscribeRendererTheme } from './rendererTheme';
import { canvasFontsReady } from './theme';
import { DESIGN_CHOICE, setDesignChoice, type DesignChoice } from './design';
import { initPrintMaterial } from './printMaterial';
import { initPaper, paintSwatch, PAPER_KINDS, paperKind, setPaperKind, type PaperKind } from './paper';
import { applyPercussion } from './percussion';
import { lightScoreName, type TitleName } from './lightName';
import { notePixelSizes, observePixelSize } from './pixels';
import { createPowerHint } from './powerHint';
import { attachReorder } from './reorder';
import type { PdfVoice } from './exportPdf';
import { INTRO_ON, introDue, introRunning, startIntro, stopIntro } from './intro';
import { canSwing, printsSwing, swingMap, swingScore, swingZones } from './swing';
import { loadScriptFont } from './goldInk';
import { closeOverlay, isNarrow, type MenuItem } from './ui';
import * as sync from './sync';
import { account, canEditPieces, canManageMembers, activeEnsemble, ensembleById, forgetEnsemble, leads, ensembleName, PUBLIC_ID, refreshEnsembleNames, renameEnsemble, setActiveEnsemble, unlockedEnsembles } from './ensembles';
import type { PlaybackState } from './sync';

/** Trusted application icon markup only; user labels always go through textContent. */
function libraryIcon(name?: Parameters<typeof icon>[0]): Node {
  const template = document.createElement("template");
  template.innerHTML = name ? icon(name) : '<span class="ic"></span>';
  return template.content.firstChild!;
}
function openLibrarySheet(
  title: string,
  content: HTMLElement,
  opener?: Element | null,
  onClose?: () => void,
  closeVariant: "standard" | "player" = "standard",
) {
  const sheet = createSheet({
    variant: "library-sheet",
    title,
    content,
    behavior: { opener, onClose, ...(closeVariant === "player" ? { initialFocus: (): HTMLElement => sheet.element } : {}) },
  });
  const head = sheet.element.querySelector("header")!;
  head.append(
    createIconButton({
      variant: closeVariant,
      label: t("close"),
      icon: libraryIcon("close"),
      onClick: () => sheet.requestClose(),
    }),
  );
  sheet.open();
  return sheet;
}
function openLibraryMenu(
  anchor: HTMLElement,
  items: MenuItem[],
  title = "",
) {
  const label = title || anchor.getAttribute("aria-label") || t("menu");
  let overlay: ReturnType<typeof createDialog>;
  const convert = (
    items: MenuItem[],
  ): Parameters<typeof createMenu>[0]["items"] =>
    items.map((item) => ({
      ...item,
      icon: item.glyph ? createPlayerGlyph(item.glyph.text, item.glyph.kind ?? "") : libraryIcon(item.icon),
      disclosureIcon: libraryIcon("chevronDown"),
      radio: true,
      options: item.options ? convert(item.options) : undefined,
      onSelect: () => {
        overlay.close();
        item.onSelect();
      },
    }));
  const menu = createMenu({
    variant: "library",
    label,
    items: convert(items),
    onEscape: () => overlay.requestClose(),
  });
  // D48/D24: shared policy chooses once; resize only re-bounds this opening.
  overlay = createMenuOverlay({ variant: "library-popover", title: label,
    content: menu.element, anchor, behavior: { onClose: () => menu.dispose() },
  });
  overlay.element.querySelector("header")!.append(createIconButton({
    label: t("close"), icon: libraryIcon("close"), onClick: () => overlay.requestClose(),
  }));
  overlay.open();
  menu.element.querySelector<HTMLElement>('[role^="menuitem"]')?.focus({ preventScroll: true });
}
// Tempo and bar navigation contain forms: retain centered D12 dialogs at every width.
function openPlayerPopover(anchor:HTMLElement,content:HTMLElement,_align:'start'|'center', label:string) {
  return openLibrarySheet(label, content, anchor, undefined, "player");
}

function libraryPrompt(options: {
  title: string;
  body?: string;
  value?: string;
  confirmLabel: string;
  danger?: boolean;
  opener?: Element | null;
}): Promise<string | null> {
  return new Promise((resolve) => {
    let result: string | null = null;
    const form = document.createElement("form");
    form.id = "library-prompt-form";
    const input =
      options.value === undefined
        ? undefined
        : createInput({
            variant: "library-prompt",
            value: options.value,
            attrs: { "aria-label": options.title, autofocus: true },
          });
    if (input) form.append(input);
    const actions = document.createDocumentFragment();
    const cancel = createButton({
      text: t("cancel"),
      onClick: () => dialog.requestClose(),
    });
    const submit = createButton({
      text: options.confirmLabel,
      variant: "library-action",
      intent: options.danger ? "danger" : "primary",
      type: "submit",
      attrs: { form: form.id, autofocus: input ? undefined : true },
    });
    actions.append(cancel, submit);
    const dialog = createDialog({
      variant: "library-prompt",
      destructive: options.danger,
      title: options.title,
      body: options.body,
      content: form,
      actions,
      attrs: { role: "alertdialog" },
      behavior: {
        opener: options.opener ?? document.activeElement,
        initialFocus: input ?? submit,
        onClose: () => resolve(result),
      },
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const value = input?.value.trim();
      result = input ? (value && value !== options.value ? value : null) : "ok";
      dialog.close();
    });
    dialog.open();
    requestAnimationFrame(() => input?.select());
  });
}

interface SongEntry {
  id: string;
  title: string;
  url?: string; // built-in songs, fetched on demand
  xml?: string; // imported songs, already in memory
  format?: SongFormat; // only meaningful alongside `xml`; built-in songs are always MusicXML
  imported?: boolean;
  localOnly?: boolean;
  partNameOverrides?: Record<string, string>;
  voiceNumbers?: Record<string, number>;
  savedConfig?: StoredSong['savedConfig'];
  clefOverrides?: StoredSong['clefOverrides'];
  percussion?: StoredSong['percussion'];
  removedParts?: string[];
  splitParts?: string[];
  swing?: boolean;
  scanMarks?: ScanMark[]; // a scanned song's places to check (transcription review)
  scanId?: string; // the scan it was read from
  contentHash?: string;
  order?: number; // imported songs: their place in the repertoire (songOrder)
}

// import.meta.env.BASE_URL (not a bare "/...") since the app is served from a subpath on
// GitHub Pages (https://<user>.github.io/AI-Capella/) as well as from "/" in local dev.
const BUILTIN_SONGS: SongEntry[] = [
  { id: 'evening-rise', title: 'Evening Rise', url: `${import.meta.env.BASE_URL}evening-rise.musicxml` },
];
let importedSongs: SongEntry[] = [];
let privateSongs:SongEntry[]=[];
const ACCEPTED_EXTENSIONS = ['.musicxml', '.xml', '.mxl', '.mid', '.midi'];
const MIDI_EXTENSIONS = ['.mid', '.midi'];

const BPM_PRESETS = [50, 80, 100, 120, 140];
const DEFAULT_BPM = 100;
const MIN_BPM = 20;
const MAX_BPM = 300;
const MIN_TRANSPOSE = -7;
const MAX_TRANSPOSE = 7;
const MIN_ZOOM = 0.25;
const MAX_ZOOM = 3;
const ZOOM_STEP = 1.25;
const VIEW_EDGE_SLACK_BEATS = 2;
const CLICK_DRAG_THRESHOLD_PX = 5;
const MIN_LOOP_BEATS = 0.5;
const PREVIEW_NOTE_LABEL_MS = 1200;
const SEARCH_THRESHOLD = 8; // the search field only appears once the library is long enough to need it

const app = document.querySelector<HTMLDivElement>('#app')!;
app.classList.add(...appShellRecipe().root.split(' '));
/** The two playback modes: "Ensemble" names the choir (ensembles.ts), so the modes are Alone / Together. */
function modeName(mode: 'solo' | 'ensemble'): string {
  return t(mode === 'solo' ? 'alone' : 'together');
}
// The ensemble whose folder is open (ensembles.ts). Chosen in the repertoire's heading and fixed once it is
// left: switching to another ensemble reloads, like switching modes.
let currentEnsemble: string = activeEnsemble() || PUBLIC_ID;
const editable = () => canEditPieces(currentEnsemble);
function inPublicFolder(): boolean {
  return serverLibraryEnabled && currentEnsemble === PUBLIC_ID;
}
/** The ensemble a new song is added to: the open one. */
function importEnsemble(): string {
  return currentEnsemble;
}
app.replaceChildren(createMainScreen({t,pt,tr,modeName,icon:libraryIcon,onBoth:()=>void chooseSung(true)}));

const libraryEl = document.querySelector<HTMLElement>('#library')!;
const songGridEl = document.querySelector<HTMLUListElement>('#song-grid')!;
const libCountEl = document.querySelector<HTMLParagraphElement>('#lib-count')!;
const libBannerEl = document.querySelector<HTMLDivElement>('#lib-banner')!;
const searchWrapEl = document.querySelector<HTMLLabelElement>('#lib-search-wrap')!;
const searchInput = document.querySelector<HTMLInputElement>('#lib-search')!;
const importBtn = document.querySelector<HTMLButtonElement>('#import-btn')!;
const importInput = document.querySelector<HTMLInputElement>('#import-input')!;
const songTitleEl = document.querySelector<HTMLHeadingElement>('#song-title')!;
const songMetaEl = document.querySelector<HTMLSpanElement>('#song-meta')!;
const voiceListEl = document.querySelector<HTMLUListElement>('#voice-list')!;
const chipsEl = document.querySelector<HTMLDivElement>('#voice-chips')!;
const zoomValueEl = document.querySelector<HTMLSpanElement>('#zoom-value')!;
const sectionMarksEl = document.querySelector<HTMLDivElement>('#section-marks')!;
const sectionAddBtn = document.querySelector<HTMLButtonElement>('#section-add-btn')!;
attachSectionMenu(sectionMarksEl);
const modeBadge = document.querySelector<HTMLButtonElement>('#mode-badge')!;
const canvas = document.querySelector<HTMLCanvasElement>('#roll')!;
const staffCanvas = document.querySelector<HTMLCanvasElement>('#staff')!;
const overviewCanvas = document.querySelector<HTMLCanvasElement>('#overview')!;

let currentScore: Score | null = null;
let currentPartColor: ((partId: string) => string) | null = null;
let audioEngine: AudioEngine | null = null;
let pianoRoll: PianoRoll | null = null;
/** The voice light (D54): the singer's pitch from the microphone, on the roll; practising alone only. */
let voiceLight: VoiceLight | null = null;
let staffView: StaffView | null = null;
let overview: OverviewStrip | null = null;
// Which view is currently visible -- a personal display preference like zoom, not synced across
// devices. The staff view is read-only (see StaffView's doc comment): it just displays and
// follows the shared beat position; every transport control lives on the shared bar regardless of
// which view is showing.
let activeView: 'roll' | 'staff' = 'roll';
let bpm = 100;
let duckVolume = 0.25;
let transpose = 0;
// Horizontal zoom, one per view: the sheet view needs room for its noteheads, stems and lyrics
// that the piano roll's bars don't, so each keeps its own.
const zoomOf = { roll: 1, staff: 1 };
let viewOffsetBeats = 0;
let titleName: TitleName | null = null;
// A view on its way back to the playback position: how far off it started, when, for how long --
// the screen travels there with a gentle start and landing instead of jumping (recenterSmoothly).
let viewGlide: { from: number; t0: number; ms: number } | null = null;
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
let metronomeOn = false;
let customStartBeat: number | null = null; // last spot set via the ruler; Stop returns here
let previewNoteTimeout: number | null = null;
let partMix = new Map<string, PartMixState>();
let loopRegion: LoopRegion | null = null;
// User-added section markers (A/B/C...), used only when the current song's MusicXML has no
// <rehearsal> marks of its own (score.rehearsalMarks) -- otherwise those are used directly and
// this stays empty. Not synced across devices via pushState (like mute/solo, see PlaybackState's
// doc comment) -- only persisted when the user explicitly saves it (saveSongConfig), and reloaded
// from the song's savedConfig on every fresh load in the meantime.
let manualSections: { label: string; beat: number }[] = [];
let loopEnabled = false;
let startTonesOn = false;
let libraryFromCache = false;
// Whether the next Play should count-in (see PlaybackState.freshStart's doc comment in sync.ts).
// Kept in sync via applyPlaybackState the same way metronomeOn/loopEnabled are.
let freshStart = true;
let rafId: number | null = null;
let renderPending = false;
let canvasLeft = 0;
let canvasTop = 0;
// Sorted notes per part, for the voice activity lights (who is singing at the playhead).
let notesByPart = new Map<string, { startBeat: number; durationBeats: number; midi: number; unpitched?: boolean }[]>();

// Multi-device sync: which song is currently loaded locally, plus bookkeeping so an incoming
// shared-session update only actually touches AudioEngine when something timing-relevant
// (play/pause, position, bpm, transpose) genuinely changed -- an update that only changed the
// metronome, say, must NOT reschedule playback, or every remote toggle would audibly retrigger
// every currently-sounding note. See applyPlaybackState().
let loadedSongId: string | null = null;
// The full SongEntry for whatever's currently loaded -- used to know its format (the Sheet Music
// view isn't offered for MIDI imports) and its imported/Firestore-id status (renames and saved
// defaults only apply to actual library entries).
let currentSong: SongEntry | null = null;
let pendingSongId: string | null = null; // set when a remote songId isn't in our library list yet
let lastReceivedPlaybackState: PlaybackState | null = null;
let lastAppliedTiming: { playing: boolean; originBeat: number; originServerTimeMs: number; bpm: number; transpose: number; countInBeats: number; countInPulseBeats: number; startTones: number[] } | null = null;
let lastAppliedMetronomeOn = false;

type LibraryState = 'loading' | 'ready' | 'offline' | 'unconfigured' | 'locked';
let libraryState: LibraryState = serverLibraryEnabled ? 'loading' : 'unconfigured';
let libraryError = '';

function updateCanvasRect() {
  const rect = (activeView === 'staff' ? staffCanvas : canvas).getBoundingClientRect();
  canvasLeft = rect.left;
  canvasTop = rect.top;
}

// ---------------------------------------------------------------------------------------------
// Views
// ---------------------------------------------------------------------------------------------

let stopLandingRibbons: (() => void) | null = null;

/**
 * The app opens in the repertoire of the ensemble (D74); picking a song switches to the player. The
 * title screen is only for who is in no ensemble yet: it says how one gets into one.
 */
/** The booklet that is just being opened (opening.ts). */
let opening: Opening | null = null;
function noOpening() {
  opening?.cancel();
  opening = null;
}
const libraryScreen = document.querySelector<HTMLElement>('#library')!;
const playerScreen = document.querySelector<HTMLElement>('#player')!;
const houseLight = new HouseLight(playerScreen);
const viewChange = new ViewChange(canvas.parentElement!, canvas, staffCanvas);
function setViewMode(mode: 'landing' | 'library' | 'player') {
  if(mode === 'landing') renderLanding();
  app.classList.toggle('mode-landing', mode === 'landing');
  app.classList.toggle('mode-library', mode === 'library');
  app.classList.toggle('mode-player', mode === 'player');
  setAppearanceRehearsing(mode === 'player');
  closeOverlay();
  // Back in the repertoire: a look the device turned to meanwhile can be shown now.
  if (mode === 'landing' && !stopLandingRibbons) {
    // The name is written before anything else moves there (the voice lines wait for it).
    titleName = lightScoreName(document.querySelector<HTMLElement>('.landing-name')!);
    stopLandingRibbons = animateRibbons(
      document.querySelector<HTMLCanvasElement>('#landing-ribbons')!,
      (w, h) =>
        // Five lines, as a staff has.
        w < 700
          ? { voices: 5, x0: -0.1 * w, x1: 1.1 * w, cy: h * 0.5, gap: 14, amp: 22, line: 2.2, halo: 12 }
          : { voices: 5, x0: -0.04 * w, x1: 1.04 * w, cy: h * 0.5, gap: Math.min(26, h * 0.032), amp: Math.min(40, h * 0.048), line: 2.6, halo: 16, bead: 3.6 },
      // With the name: the lines come in as a swarm when "Score" appears, and push it aside as they
      // reach it (lightName.ts). Slow and calm.
      {
        after: titleName.shown,
        pace: 0.72,
        swarm: true,
        onFront: (x) => {
          if (x >= titleName!.scoreLeft()) titleName!.push();
        },
      },
    );
  } else if (mode !== 'landing' && stopLandingRibbons) {
    stopLandingRibbons();
    stopLandingRibbons = null;
    titleName?.dispose();
    titleName = null;
  }
  stopIntro();
  if (mode === 'library') {
    houseLight.up();
    offerIntro('library');
    showRepertoire();
    // The header's mark had no size while the title screen was showing.
    requestAnimationFrame(drawMarks);
  }
  if (mode === 'player') {
    // The canvases were hidden (display:none) while in library mode, so their layout size wasn't
    // knowable until now.
    resizeCanvases();
    // The repertoire stays in sight until the open booklet is the screen; the player is laid out beneath.
    if (opening) libraryScreen.classList.add('is-staying');
    opening?.reveal(() => libraryScreen.classList.remove('is-staying'));
    opening = null;
  } else noOpening();
  if (mode !== 'player') releaseWakeLock();
}

document.querySelector<HTMLButtonElement>('#library-back-btn')!.addEventListener('click', () => {
  // Publishes a normal synced Stop -- in Ensemble mode this stops every device, not just this
  // one, matching the expectation that leaving to browse the library shouldn't leave a song
  // silently still playing for the rest of the group. Safe no-op if nothing is loaded/playing
  // (stopPlayback's own guard).
  stopPlayback();
  leavePlayer();
});
/** Back to the repertoire: the piece closes, and lies there as its booklet. */
function leavePlayer() {
  setViewMode('library');
  const booklet = bookletOf(loadedSongId);
  if (booklet) closeBooklet(booklet, playerScreen, (scale) => pictures.cover(booklet, scale));
}

// Bumped (v2) to force every device that already has a stored choice from earlier testing back
// through the landing screen once -- real rehearsal participants should always land on the
// Solo/Ensemble choice the first time they actually open the app, not silently inherit whatever
// mode a developer's own test pass last left on that device/browser. Ordinary persistence
// (so reopening the app mid-rehearsal doesn't re-ask every time) is unaffected going forward.
const MODE_STORAGE_KEY = 'ai-capella-mode-v2';
// Solo keeps playback local; Together owns the authenticated ensemble session.
// The shared library remains available in either mode. Leaving the account,
// ensemble or mode disposes the playback owner before the next arrival.
let sessionMode: 'solo' | 'ensemble' = 'solo';
let leavingAccount = false;
let playerSession: PlayerSession | null = null;
let sharedState: RehearsalState | null = null;
let sharedReady = false;
function restoreSharedLoopPreview(){
 pianoRoll?.setLoopRegion(loopRegion);overview?.setLoopRegion(loopRegion);scheduleRender();
}
function sendShared(command:Command) {
 if(!sharedReady || !playerSession){if(command.type==='setLoop')restoreSharedLoopPreview();return;}
 void playerSession.send(command).then(ack=>{if(command.type==='setLoop' && ack.status==='rejected')restoreSharedLoopPreview();})
 .catch(e=>{if(command.type==='setLoop')restoreSharedLoopPreview();sharedNotice(errorText(e));});
}
const sharedSeeks=new SeekCoalescer(sendShared);
document.addEventListener('pointerup',()=>sharedSeeks.flush());
function leavePlaybackSession() {sharedSeeks.cancel(); playerSession?.dispose(); playerSession=null; sharedState=null; sharedReady=false; }
function sharedReadiness(ready:boolean) {
 sharedReady=ready;
 app.classList.toggle('sync-connecting',syncEnabled() && !ready);
 document.querySelectorAll<HTMLButtonElement>('.transport button, [data-action=play], [data-action=stop]').forEach(b=>updateButton(b,{disabled:syncEnabled() && !ready}));
 modeBadge.title=syncEnabled() && !ready ? t('syncConnecting') : '';
 let status=document.querySelector<HTMLElement>('#sync-status');
 if(!status){status=createPanelPart('span','ctl-note');status.id='sync-status';status.setAttribute('role','status');document.querySelector('#mode-seg')?.after(status);}
 status.textContent=t('syncConnecting');status.hidden=!syncEnabled() || ready;
 if(syncEnabled() && !ready)modeBadge.innerHTML=`${icon('users')}<span>${t('syncConnecting')}</span>`;else renderModeControls();
}
function sharedNotice(code:string) {
 if(code==='session_expired'){leavePlaybackSession();location.replace('/?state=expired');return;}
 if(code==='forbidden'){leavePlaybackSession();void checkMembership();return;}
 const messages:Record<string,MessageKey>={socket_limit:'syncSocketLimit',stale:'syncStale',unavailable:'syncUnavailable',rate_limited:'syncRateLimited',connecting:'syncConnecting'};
 toast('✎ '+(messages[code]?t(messages[code]):domainError(code)));
}
let sharedTiming: ReturnType<typeof timingFromScore> | null=null;
let sharedVersion:number|null=null;
let sharedScheduleCount=0;
let lastScheduledStartServerMs:number|null=null;
let lastScheduledStartAudioTime:number|null=null;
let lastSharedDrift=0;
async function receiveSharedState(state:RehearsalState) {
  if(!syncEnabled())return;
  if(!state.pieceId){sharedState=state;audioEngine?.stop();setViewMode('library');endArrival();return;}
  if(state.pieceId!==loadedSongId || state.versionNo!==sharedVersion){
    const meta=await api(`/ensembles/${currentEnsemble}/pieces/${state.pieceId}`);
    const response=await fetch(`/api/ensembles/${currentEnsemble}/pieces/${state.pieceId}/versions/${state.versionNo}`,{cache:'no-store'});
    if(!response.ok)throw new Error('not_found');
    const xml=await response.text();
    await loadSongLocally({id:state.pieceId,title:meta.title,format:meta.format,xml,imported:true},state.effectiveAt);
    const canonical=await api(`/ensembles/${currentEnsemble}/pieces/${state.pieceId}/versions/${state.versionNo}?timing=1`);
    const local=timingFromScore(currentScore!);
    if(!timingMatches(local,canonical.timing))console.warn('rehearsal.timing_mismatch',{pieceId:state.pieceId,versionNo:state.versionNo});
    sharedTiming=canonical.timing;
    sharedVersion=state.versionNo;
  }
  sharedState=state;
  scheduleSharedAudio();
  bpm=state.bpm;transpose=state.transposition;metronomeOn=state.metronome;startTonesOn=state.startingTones.enabled;
  loopEnabled=state.loop.enabled;
  loopRegion=state.loop.startBeat!=null && state.loop.endBeat!=null?{start:state.loop.startBeat,end:state.loop.endBeat}:null;
  pianoRoll?.setTranspose(transpose);staffView?.setTranspose(transpose);pianoRoll?.setLoopRegion(loopRegion);overview?.setLoopRegion(loopRegion);
  refreshBindings();
  const moving=lateJoin(state,playerSession!.clock.serverNow(),(sharedTiming ?? timingFromScore(currentScore!))).status;
  syncPlayButtons(moving==='playing'||moving==='countingIn');
  startRenderLoop();
  if(state.status==='paused'||state.status==='stopped')setTimeout(()=>{if(sharedState===state){syncPlayButtons(false);renderNow();}},Math.max(0,(state.effectiveAt??state.anchor.serverTime)-playerSession!.clock.serverNow())+20);
  if(arriveDirectly){viewOffsetBeats=0;if(arrivingAt && (arrivingAt.songId??arrivingAt.behind)===loadedSongId)restoreSongSettings(arrivingAt);endArrival();}
  renderNow();
}
function recalibrateSharedAudio(){
 if(!audioEngine || !playerSession?.clock.usable)return;
 const clock=playerSession.clock;
 if(Math.abs(audioEngine.sharedDriftMs(clock.serverNow(),clock.diagnostics!.offsetMs))>15)scheduleSharedAudio();
}
function scheduleSharedAudio(at?:number){
 if(!audioEngine || !currentScore || !sharedState || !playerSession?.clock.usable)return;
 const now=at??playerSession.clock.serverNow();
 sharedScheduleCount++;
 const result=audioEngine.scheduleShared(sharedState,(sharedTiming ?? timingFromScore(currentScore)),now,playerSession.clock.diagnostics!.offsetMs,startingPitches(positionAt(sharedState,now,(sharedTiming ?? timingFromScore(currentScore)))));
 lastScheduledStartServerMs=result.serverTime;lastScheduledStartAudioTime=result.audioTime;
}
const syncDebug=new URLSearchParams(location.search).get('debug')==='sync';
if(syncDebug || import.meta.env.MODE==='test'){
 Object.defineProperty(window,'__lightscoreSync',{configurable:true,get:()=>{
   const clock=playerSession?.clock, usable=clock?.usable ?? false;
   const now=usable ? clock!.serverNow() : null;
   return {
     state:sharedState ? structuredClone(sharedState) : null,
     timing:sharedTiming ? structuredClone(sharedTiming) : null,
     serverNow:now,
     positionAtServerTime:(at:number,state=sharedState)=>state && sharedTiming ? positionAt(state,at,sharedTiming) : null,
     scheduledClicks:[...(audioEngine?.sharedClickTimes ?? [])],
     driftMs:sharedState && sharedTiming && audioEngine && now!==null ? playbackDriftMs(sharedState,now,audioEngine.getCurrentBeat(),sharedTiming) : null,
     offsetMs:clock?.diagnostics?.offsetMs ?? null,
     uncertaintyMs:clock?.diagnostics?.uncertaintyMs ?? null,
     sharedScheduleCount,
     schedulingDriftMs:audioEngine && clock?.diagnostics && now!==null ? audioEngine.sharedDriftMs(now,clock.diagnostics.offsetMs) : null,
     lastScheduledStartServerMs,lastScheduledStartAudioTime,
     revision:sharedState?.revision ?? null,position:audioEngine?.getCurrentBeat() ?? 0,
     status:sharedState?.status ?? null,contextState:audioEngine?.context.state ?? null,ready:sharedReady && usable,
   };
 }});
}
window.setInterval(()=>{
 if(!syncEnabled() || !sharedState || !currentScore || !playerSession?.clock.usable || !audioEngine)return;
 const timing=(sharedTiming ?? timingFromScore(currentScore)),now=playerSession.clock.serverNow();
 const joined=lateJoin(sharedState,now,timing);
 if(joined.status==='playing' && audioEngine.context.state==='running'){
  lastSharedDrift=audioEngine.sharedDriftMs(now,playerSession.clock.diagnostics!.offsetMs);
  if(Math.abs(lastSharedDrift)>1000 || (playerSession.clock.diagnostics!.uncertaintyMs<15 && Math.abs(lastSharedDrift)>30)){const beat=positionAt(sharedState,now,timing);const delta=(secondsAt(Math.ceil(beat+.01),timing)-secondsAt(beat,timing))*timing.baseBpm/sharedState.bpm*1000;scheduleSharedAudio(now+(delta>=80 && delta<=300?delta:80));}
 }
 if(joined.status==='stopped')syncPlayButtons(false);
 if(syncDebug){let el=document.querySelector<HTMLElement>('#sync-debug');if(!el){el=createPanelPart('pre','sync-debug');el.id='sync-debug';document.body.append(el);}el.textContent=JSON.stringify({offset:playerSession.clock.diagnostics?.offsetMs,uncertainty:playerSession.clock.diagnostics?.uncertaintyMs,drift:lastSharedDrift,revision:sharedState.revision});}
},2000);
function syncEnabled(): boolean {
  return serverLibraryEnabled && sessionMode === 'ensemble';
}

function renderModeControls() {
  document.querySelectorAll<HTMLButtonElement>('#mode-seg [data-mode]').forEach((b) => {
    updateButton(b,{pressed:b.dataset.mode===sessionMode});
  });
  document.querySelector<HTMLElement>('#mode-seg')!.hidden = !serverLibraryEnabled || inPublicFolder();
  const label=document.createElement('span');label.textContent=modeName(sessionMode);
  modeBadge.replaceChildren(libraryIcon(sessionMode==='solo'?'user':'users'),label);
  if(sessionMode==='ensemble')modeBadge.append(createPlayerPart('i','live-dot',{attrs:{'aria-hidden':true}}));
  modeBadge.hidden = !serverLibraryEnabled || inPublicFolder();
  fillBindings(modeBadge);
  // The voice light listens only while practising alone: together, the room is full of sound.
  if (sessionMode !== 'solo' && voiceLight?.active) voiceLight.stop();
  syncVoiceLightButton();
}

// Follow the music (piano roll rows zoom to what's being sung): on by default, remembered per
// device; switchable in the player menu, and on a laptop also in the zoom control (key F). Setting
// the height by hand -- Alt + wheel, or a vertical two-finger pinch on a phone -- switches it off.
const narrowQuery = matchBreakpoint('panel', 'below');
const FOLLOW_KEY = 'ai-capella-follow';
let followPref = localStorage.getItem(FOLLOW_KEY) !== '0';
document.querySelectorAll<HTMLButtonElement>('[data-action=follow]').forEach((b) => updateButton(b,{pressed:followPref}));
function followActive(): boolean {
  return followPref;
}
function applyAutoFit() {
  pianoRoll?.setAutoFit(followActive());
  syncHeightButton();
  requestAnimationFrame(resizeCanvases);
}
/** The height button (key F) is lit while the height sets itself: the roll's following the music, the staves' filling the view. */
function syncHeightButton() {
  const staves = activeView === 'staff';
  const label = t(staves ? 'fitStaves' : 'followMusic');
  document.querySelectorAll<HTMLButtonElement>('[data-action=follow]').forEach((b) => {
    updateButton(b,{pressed:staves ? staffHeight === 1 : followPref});
    b.title = t(staves ? 'fitStavesHint' : 'followMusicHint');
    b.setAttribute('aria-label', label);
  });
}
/** The staves' height: 1 fills the view, else set by hand (a factor on that), around y (px from the top). */
let staffHeight = 1;
let staffHeightByHand = 1.5; // where the height button goes back to
function setStaffHeight(factor: number, y?: number) {
  if (!staffView) return;
  staffHeight = staffView.setHeight(factor, y);
  if (staffHeight !== 1) staffHeightByHand = staffHeight;
  syncHeightButton();
  scheduleRender();
}
function toggleHeight() {
  if (activeView === 'staff') setStaffHeight(staffHeight === 1 ? staffHeightByHand : 1);
  else setFollow(!followPref);
}
/**
 * Full screen, the whole app: the last button of the zoom control, Shift + F, or the menus. Not offered where
 * the browser has none (an iPhone). Esc leaves it, by the browser itself, so the button goes by the event.
 */
const fullscreenBtn = document.querySelector<HTMLButtonElement>('#fullscreen-btn')!;
fullscreenBtn.hidden = !document.fullscreenEnabled;
function toggleFullscreen() {
  if (!document.fullscreenEnabled) return;
  const done = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen({ navigationUI: 'hide' });
  done.catch(() => {}); // refused by the browser: it stays as it is
}
document.addEventListener('fullscreenchange', () => {
  const on = !!document.fullscreenElement;
  fullscreenBtn.innerHTML = icon(on ? 'fullscreenExit' : 'fullscreen');
  updateButton(fullscreenBtn, { pressed: on });
  fullscreenBtn.title = t(on ? 'fullscreenExitHint' : 'fullscreenHint');
});
function fullscreenItems(): MenuItem[] {
  return document.fullscreenEnabled ? [{ label: t('fullscreen'), icon: 'fullscreen', checked: !!document.fullscreenElement, onSelect: toggleFullscreen }] : [];
}
function setFollow(on: boolean) {
  followPref = on;
  if (on) localStorage.removeItem(FOLLOW_KEY);
  else localStorage.setItem(FOLLOW_KEY, '0');
  applyAutoFit();
}
narrowQuery.addEventListener('change', applyAutoFit);
/** The rows' height set by hand around y (px from the roll's top): takes over from follow-the-music, from its current framing. */
function zoomRowsByHand(factor: number, y: number) {
  if (!pianoRoll) return;
  if (followPref) {
    pianoRoll.freezeAutoFit();
    followPref = false;
    localStorage.setItem(FOLLOW_KEY, '0');
    syncHeightButton();
    toast(t('followOff'));
  }
  pianoRoll.zoomRows(factor, y);
  scheduleRender();
}

async function requestModeSwitch(mode: 'solo' | 'ensemble') {
  if (mode === 'ensemble' && isOffline()) { toast(off('together')); return; }
  if (mode === sessionMode) return;
  const name = modeName(mode);
  const ok = await libraryPrompt({
    title: t('switchToTitle', { mode: name }),
    body: mode === 'solo' ? t('switchToSolo') : t('switchToEnsemble'),
    confirmLabel: t('switchAction'),
  });
  if (!ok) return;
  leavePlaybackSession();
  audioEngine?.stop();
  localStorage.setItem(MODE_STORAGE_KEY, mode);
  // After an explicit switch, go straight on in the new mode.
  sessionStorage.setItem(MODE_SWITCH_KEY, mode);
  location.reload();
}
const MODE_SWITCH_KEY = 'ai-capella-mode-switch';
modeBadge.addEventListener('click', () => {
  if (sessionMode === 'solo') {
    openLibraryMenu(modeBadge, [{ label: isOffline() ? off('together') : t('rehearseTogether'), disabled:isOffline(), icon: 'users', onSelect: () => void requestModeSwitch('ensemble') }], t('mode'));
    return;
  }
  const items: MenuItem[] = [];
  items.push({ label: t('practiseAlone'), icon: 'user', onSelect: () => void requestModeSwitch('solo') });
  openLibraryMenu(modeBadge, items, modeName('ensemble'));
});

function chooseMode(mode: 'solo' | 'ensemble') {
  if (mode === 'ensemble' && isOffline()) { toast(off('together')); return; }
  // The public folder is for looking and listening only: no rehearsing together there (and the
  // choice made for an ensemble stays as it was).
  if (inPublicFolder()) mode = 'solo';
  else localStorage.setItem(MODE_STORAGE_KEY, mode);
  sessionMode = mode;
  renderModeControls();
  updateSinging();
  setViewMode('library');
  if(mode==='ensemble'){arriveDirectly=true;app.classList.add(..."arriving".split(" "));setTimeout(endArrival,8000);}
  void runBootstrap();
}

// ---------------------------------------------------------------------------------------------
// Ensembles (ensembles.ts): the switch between them in the repertoire's heading, and the page for who
// is in none yet.
// ---------------------------------------------------------------------------------------------

const libTitleEl = document.querySelector<HTMLHeadingElement>('#lib-title')!;
function renderLanding() {
 currentEnsemble=activeEnsemble() ?? PUBLIC_ID;
 window.dispatchEvent(new Event('ensemble:changed'));
 renderModeControls();
}
const createEnsemble=(opener:HTMLElement)=>createEnsembleSheet(id=>{setActiveEnsemble(id);sessionStorage.setItem(MODE_SWITCH_KEY,'solo');location.reload();},opener);
document.querySelector('#landing-create')!.addEventListener('click',event=>createEnsemble(event.currentTarget as HTMLElement));
document.querySelector('#landing-samples')!.addEventListener('click',()=>{setActiveEnsemble(PUBLIC_ID);currentEnsemble=PUBLIC_ID;chooseMode('solo');});
function renderLibraryHead() {
 const btn=createButton({variant:'ensemble-switch',text:ensembleName(currentEnsemble)});btn.append(libraryIcon('chevronDown'));btn.onclick=()=>void openEnsembleMenu(btn);libTitleEl.replaceChildren(btn);libTitleEl.classList.add('ens-title');
 updateButton(importBtn,{disabled:isOffline()});importBtn.title=isOffline()?off('online'):'';
 importBtn.hidden=inPublicFolder();importBtn.querySelector('span')!.textContent=editable()?t('addShort'):pt('openLocal');importBtn.setAttribute('aria-label',editable()?t('addArrangement'):pt('openLocal'));
}
async function openEnsembleMenu(anchor:HTMLElement) {
 const items:MenuItem[]=[...unlockedEnsembles(),PUBLIC_ID].map(id=>({label:ensembleName(id),icon:'users',checked:id===currentEnsemble,onSelect:()=>void switchEnsemble(id)}));
 items.push({label:pt('createEnsemble'),disabled:isOffline(),icon:'plus',onSelect:()=>createEnsemble(anchor)});
 if(leads(currentEnsemble)||ensembleById(currentEnsemble)?.capabilities.manageMembers)items.push({label:pt('membersInvitations')+(isOffline()?' · '+off('online'):''),disabled:isOffline(),icon:'users',onSelect:()=>void membersSheet(currentEnsemble,anchor)});
 if(leads(currentEnsemble))items.push({disabled:isOffline(),label:t('renameEnsemble'),icon:'pencil',onSelect:()=>void renameCurrentEnsemble()});
 if(!inPublicFolder()) {
 let last=false;if(leads(currentEnsemble)&&!isOffline()){const members=await api(`/ensembles/${currentEnsemble}/members`);last=members.filter((m:any)=>m.isLead).length===1;}
 items.push({label:last?pt('leaveEnsemble')+' · '+pt('lastLead'):pt('leaveEnsemble'),disabled:last||isOffline(),icon:'users',onSelect:()=>void leaveEnsemble(currentEnsemble,()=>{localStorage.removeItem(`lightscore-ensemble:${account?.id}`);location.reload();})});
 }
 if(!inPublicFolder()) {
 const usage=offlineUsage();
 items.push({label:`${usage.count} ${off('usage')} · ${(usage.bytes/1048576).toLocaleString(lang,{maximumFractionDigits:1})} MB offline${usage.quota?` / ${(usage.quota/1048576).toLocaleString(lang,{maximumFractionDigits:0})} MB`:''} · ${lang==='de'?(usage.persistent?'dauerhaft gespeichert':'Speicher kann freigegeben werden'):(usage.persistent?'persistent storage':'storage may be evicted')}`,disabled:true,onSelect:()=>{}});
 items.push({label:off('prepare'),icon:'file',disabled:isOffline()||!offlineStorageAvailable()||!!preparing,onSelect:()=>void prepareRepertoire()});
 if(preparing)items.push({label:off('cancel'),onSelect:()=>preparing?.abort()});
 items.push({label:off('remove'),icon:'trash',onSelect:()=>void removeOfflineEnsemble().catch(e=>toast(errorText(e),'error'))});
 }
 openLibraryMenu(anchor,items,t('ensembleLabel'));
}
let preparing: AbortController | undefined;
async function prepareRepertoire() {
 const controller=new AbortController();preparing=controller;
 try {const {failed,skipped}=await preparePieces(importedSongs.map(song=>song.id),controller.signal,(index,total)=>toast(`${off('progress')} ${index}/${total}`));if(failed+skipped)toast(`${failed+skipped} ${lang==='de'?'Stücke übersprungen/fehlgeschlagen':'pieces skipped/failed'}`,'error'); }
 catch(e){if(!controller.signal.aborted)toast(errorText(e),'error');}
 finally{preparing=undefined;renderSongList();}
}
async function switchEnsemble(id:string) {if(id===currentEnsemble)return;leavePlaybackSession();audioEngine?.stop();clearLibrary();setActiveEnsemble(id);sessionStorage.setItem(MODE_SWITCH_KEY,'solo');location.reload();}

async function renameCurrentEnsemble() {
  const id = currentEnsemble;
  const value = await libraryPrompt({title:t('renameEnsemble'),value:ensembleName(id),confirmLabel:t('save'),opener:libTitleEl.querySelector('.ens-switch')});
  if (!value) return;
  try {
    await renameEnsemble(id, value);
    renderLibraryHead();
  } catch (err) {
    toast(t('renameEnsembleFailed', { msg: errorText(err) }), 'error');
  }
}

function moveItems(_song:SongEntry):MenuItem[] {return [];}

// Piano or singing, chosen per device (not synced -- each singer may prefer another). What plays is the
// singing only where there is one for this tempo and key (or it is being made), else the piano.
const SOUND_KEY = 'ai-capella-sound';
let wantsSung = ['sung', 'both'].includes(localStorage.getItem(SOUND_KEY) ?? '');
let wantsBoth = localStorage.getItem(SOUND_KEY) === 'both'; // the switch laid to rest halfway: the piano plays along
let playbackSound: Sound = 'piano';
// Light against sound, fine-adjusted per device (loudspeakers and Bluetooth differ): + = light later.
const LIGHT_OFFSET_KEY = 'ai-capella-light-offset';
let lightOffsetMs = (() => {
  try {
    return Number(localStorage.getItem(LIGHT_OFFSET_KEY)) || 0;
  } catch {
    return 0;
  }
})();

const OUTPUT_LATENCY_KEY='ai-capella-output-latency-ms';
let outputLatencyMs=(()=>{try{return Math.max(-500,Math.min(500,Number(localStorage.getItem(OUTPUT_LATENCY_KEY))||0));}catch{return 0;}})();
function openOutputLatencySheet(opener:HTMLElement|null){
 const {body,input,out}=createOffsetControl({hint:t('outputLatencyHint'),earlier:'−500 ms',later:'500 ms',value:outputLatencyMs,label:t('outputLatency'),min:-500,max:500,output:`${outputLatencyMs} ms`});
 input.addEventListener('change',()=>{outputLatencyMs=Number(input.value);out.textContent=`${outputLatencyMs} ms`;try{localStorage.setItem(OUTPUT_LATENCY_KEY,String(outputLatencyMs));}catch{}if(audioEngine)audioEngine.outputLatencyOffsetMs=outputLatencyMs;scheduleSharedAudio();});
 openLibrarySheet(t('outputLatency'),body,opener,undefined,'player');
}

/** The "?" by the bar numbers of a scanned song's places to check, in both rulers. */
function renderScanMarks() {
  const bars = new Set((currentSong?.scanMarks ?? []).map((mk) => parseInt(mk.measure, 10)).filter((n) => Number.isFinite(n)));
  pianoRoll?.setMarkedBars(bars);
  staffView?.setMarkedBars(bars);
}

/**
 * A scanned song's places to check (transcription review): where the scan wasn't sure, with a picture of the bar
 * on the scanned page. "Go there" jumps to the bar; "It's right" takes it off the list, for everyone.
 */
function openScanMarksSheet(opener: HTMLElement | null) {
  const song = currentSong;
  if (!song?.scanMarks?.length) return;
  const body = createPanelPart('div','scan-marks-body');
  const urls: string[] = [];
  const render = () => {
    const marks = song.scanMarks ?? [];
    body.replaceChildren();
    const lead = createPanelPart('p','ctl-note');
    lead.textContent = t('scanMarksLead');
    const list = createPanelPart('ul','scan-mark-list');
    marks.forEach((mk, i) => {
      const li = createPanelPart('li','scan-mark');
      const head = createPanelPart('div','scan-q-head');
      const bar = document.createElement('b');
      bar.textContent = t('scanBarShort', { n: mk.measure });
      const part = document.createElement('span');
      part.textContent = mk.part;
      head.append(bar, part);
      li.appendChild(head);
      if (mk.img) {
        const img = createPanelPart('img','scan-mark-img');
        const url = URL.createObjectURL(new Blob([mk.img as BlobPart], { type: 'image/jpeg' }));
        urls.push(url);
        img.src = url;
        img.alt = t('scanBarShort', { n: mk.measure });
        li.appendChild(img);
      }
      const note = createPanelPart('p','scan-q-text');
      note.textContent = mk.note;
      const actions = createPanelPart('div','scan-actions');
      const go = createButton({variant:'scan-mark-go',text:t('scanMarkGo')});
      go.addEventListener('click', () => {
        jumpToMeasure(parseInt(mk.measure, 10));
        closeOverlay();
      });
      const ok = createButton({variant:'scan-mark-ok',text:t('scanMarkOk')});
      ok.addEventListener('click', async () => {
        updateButton(ok,{disabled:true});
        const rest = marks.filter((_, k) => k !== i);
        try {
          await saveScanMarks(song.id, rest);
          song.scanMarks = rest.length ? rest : undefined;
          renderScanMarks();
          toast(t('scanMarkDone'));
          if (rest.length) render();
          else closeOverlay();
        } catch (err) {
          updateButton(ok,{disabled:false});
          toast(errorText(err), 'error');
        }
      });
      actions.append(go, ok);
      li.append(note, actions);
      list.appendChild(li);
    });
    body.append(lead, list);
  };
  render();
  openLibrarySheet(t('scanMarksTitle'), body, opener, () => urls.forEach((u) => URL.revokeObjectURL(u)),'player');
}

function openLightOffsetSheet(opener: HTMLElement | null) {
  const {body,input,out}=createOffsetControl({hint:t('lightOffsetHint'),earlier:t('lightEarlier'),later:t('lightLater'),value:lightOffsetMs,label:t('lightOffset'),id:'light-offset',min:-150,max:150,output:lightOffsetLabel(lightOffsetMs)});
  input.addEventListener('input', () => {
    lightOffsetMs = Number(input.value);
    out.textContent = lightOffsetLabel(lightOffsetMs);
    try {
      if (lightOffsetMs) localStorage.setItem(LIGHT_OFFSET_KEY, String(lightOffsetMs));
      else localStorage.removeItem(LIGHT_OFFSET_KEY);
    } catch {
      // storage unavailable: the setting lasts for this visit
    }
    audioEngine?.setLightOffsetMs(lightOffsetMs);
  });
  openLibrarySheet(t('lightOffset'), body, opener,undefined,'player');
}

/**
 * Export as PDF (exportPdf.ts): the open song in the key it plays in now, all its voices -- or,
 * behind "Choose and rename voices", some of them, under other names (for this PDF only).
 */
function openExportSheet(opener: HTMLElement | null) {
  const song = currentSong;
  const score = currentScore;
  if (!song || !score) return;
  const key = transposedKeyName();
  const body = createPanelPart('div','export-body');
  const note = createPanelPart('p','ctl-note');
  const details = createPanelPart('details','export-voices');
  const summary = createPanelPart('summary','export-summary');
  summary.textContent = t('exportVoices');
  const list = createPanelPart('ul','export-voice-list');
  // One row per part of the file: a part on several staves (a piano's two hands), even with its
  // staves made voices of their own, goes into the PDF whole, under its own name and clefs.
  const sources: { id: string; name: string; color: string; staves: boolean }[] = [];
  score.parts.forEach((part) => {
    const id = part.sourceId ?? part.id;
    if (!sources.some((s) => s.id === id)) sources.push({ id, name: part.sourceName ?? part.name, color: voiceColor(part, score), staves: !!part.sourceId || !!part.staves });
  });
  const rows = sources.map((source) => {
    const li = createPanelPart('li','export-row');
    li.style.setProperty('--c', source.color);
    li.dataset.part = score.parts.find(part => (part.sourceId ?? part.id) === source.id)!.id;
    const checkbox = createCheckbox({variant:'export-voice',checked:true,label:'',attrs:{'aria-label':source.name}});
    const check = checkbox.querySelector('input')!;
    const name = createInput({variant:'panel-export',value:source.name,attrs:{'aria-label':t('renameVoice')}});
    li.append(checkbox, name);
    list.appendChild(li);
    check.addEventListener('change', () => {
      li.classList.toggle('off', !check.checked);
      describe();
    });
    return { source, check, name };
  });
  details.append(summary, list);
  const status = createPanelPart('p','export-status');
  status.setAttribute('role', 'status');
  const go = createButton({variant:'library-action',intent:'primary',text:'',layout:'tw:w-full'});
  go.append(libraryIcon('file'),document.createTextNode(t('exportMake')));
  body.append(note, details, status, go);
  const describe = () => {
    const n = rows.filter((r) => r.check.checked).length;
    note.textContent = `${t('exportNote', { title: score.title, key })} ${n === rows.length ? t('exportNoteAll') : t('exportNoteSome', { n, total: rows.length })}`;
  };
  describe();
  const sheet = openLibrarySheet(t('exportItem'), body, opener,undefined,'player');
  go.addEventListener('click', async () => {
    const shown = new Set(sources.map((s) => s.id));
    const voices: PdfVoice[] = [
      ...rows.map(({ source, check, name }) => ({
        id: source.id,
        name: name.value.trim() || source.name,
        include: check.checked,
        clef: !source.staves && song.clefOverrides?.[source.id] ? CLEF_SPECS[song.clefOverrides[source.id]!] : undefined,
      })),
      // Voices removed from the song in the app aren't in it (a split part: once all its staves are).
      ...[...new Set((song.removedParts ?? []).map((id) => id.replace(/-staff\d+$/, '')))].filter((id) => !shown.has(id)).map((id) => ({ id, name: '', include: false })),
    ];
    if (!voices.some((v) => v.include)) {
      status.textContent = t('exportNone');
      return;
    }
    updateButton(go,{disabled:true});
    try {
      const { makePdf } = await import('./exportPdf');
      const xml = await readSongText(song);
      const blob = await makePdf({ xml, title: score.title, semitones: transpose, voices }, (step, page, pages) => {
        status.textContent = step === 'engraver' ? t('exportLoading') : step === 'engraving' ? t('exportEngraving') : t('exportPage', { n: page ?? 1, total: pages ?? 1 });
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${score.title}${key ? ` (${key})` : ''}.pdf`.replace(/[\\/:*?"<>|]+/g, '-');
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
      toast(t('exportDone'));
      sheet.close();
    } catch (err) {
      status.textContent = t('exportFailed', { msg: errorText(err) });
      updateButton(go,{disabled:false});
    }
  });
}

function lightOffsetLabel(ms: number): string {
  return ms === 0 ? t('lightOffsetNone') : t(ms > 0 ? 'lightOffsetLater' : 'lightOffsetEarlier', { ms: Math.abs(ms) });
}

function wantSung(on: boolean, both = false) {
  // Back to the piano also stops the singing still being made; what is sung is kept, so it goes on from there.
  if (!on && singingAt) singing.cancel(singingAt.key);
  choosing = null;
  wantsSung = on;
  wantsBoth = on && both;
  localStorage.setItem(SOUND_KEY, !on ? 'piano' : both ? 'both' : 'sung');
  updateSinging();
}

// The singing (singing.ts) for what is open now: the played score at the chosen tempo, in the
// chosen key. The key is kept until one of those changes (it hashes the whole timeline).
let playedScore: Score | null = null;
let singingMemo: { score: Score; bpm: number; transpose: number; language?: 'de' | 'en'; expressive: boolean; timeline: Timeline; key: string } | null = null;
// The lyrics' language per piece, chosen on this device (unset: the render service guesses).
const SINGING_LANGUAGE_KEY = 'ai-capella-singing-language';
function singingLanguages(): Record<string, 'de' | 'en'> {
  try { return JSON.parse(localStorage.getItem(SINGING_LANGUAGE_KEY) || '{}'); } catch { return {}; }
}
function singingLanguage(): 'de' | 'en' | undefined {
  return currentSong ? singingLanguages()[currentSong.id] : undefined;
}
function setSingingLanguage(language: 'de' | 'en' | undefined) {
  if (!currentSong) return;
  const all = singingLanguages();
  if (language) all[currentSong.id] = language;
  else delete all[currentSong.id];
  localStorage.setItem(SINGING_LANGUAGE_KEY, JSON.stringify(all));
  const sung = playbackSound !== 'piano', both = wantsBoth;
  updateSinging();
  if (sung) void chooseSung(both); // the language is about the singing itself: sung anew in it
}
// Sung with expression (interpreter.ts), or every phrase just as the voices sing it: a setting of this device.
const EXPRESSION_KEY = 'ai-capella-singing-expression';
let singingExpression = localStorage.getItem(EXPRESSION_KEY) !== 'off';
function setSingingExpression(on: boolean) {
  singingExpression = on;
  localStorage.setItem(EXPRESSION_KEY, on ? 'on' : 'off');
  const sung = playbackSound !== 'piano', both = wantsBoth;
  updateSinging();
  if (sung) void chooseSung(both); // like the language: sung anew, or there from before
}
function currentSinging(): { timeline: Timeline; key: string } | null {
  if (!playedScore) return null;
  const m = singingMemo, language = singingLanguage();
  if (m && m.score === playedScore && m.bpm === bpm && m.transpose === transpose && m.language === language && m.expressive === singingExpression) return m;
  const timeline = timelineOf(playedScore, bpm, language, singingExpression);
  singingMemo = { score: playedScore, bpm, transpose, language, expressive: singingExpression, timeline, key: singingKey(timeline, transpose) };
  return singingMemo;
}

// The singing last looked at: another tempo or key of the same piece is a change made by hand.
let singingAt: { song?: string; key: string } | null = null;
let singingLookup = 0;
/** Chosen a moment ago, and the service still being asked: the switch is there already, the piano plays on. */
let choosing: 'sung' | 'both' | null = null;
let fetchedAhead: string | undefined; // the piece whose finished singing was looked for with the piano on
const LOOKUP_AFTER_MS = 600; // a piece's tempo and key are set one after the other: only where they come to rest counts

/**
 * Piano or singing for what is open now. Any change of tempo or key goes back to the piano, ends the
 * rendering it makes useless, and stays there until "Gesang" is chosen again. A piece opened (or the
 * page reloaded) while singing is chosen sings by itself only if the service has sung it before.
 */
function updateSinging() {
  if (!audioEngine) return;
  window.clearTimeout(singingLookup);
  singingLookup = 0;
  let now = wantsSung && !syncEnabled() ? currentSinging() : null;
  if (now && singingAt && singingAt.song === currentSong?.id && singingAt.key !== now.key) {
    singing.cancel(singingAt.key);
    wantsSung = wantsBoth = false;
    localStorage.setItem(SOUND_KEY, 'piano');
    now = null;
  }
  singingAt = now && { song: currentSong?.id, key: now.key };
  const entry = now ? singing.entry(now.key) : undefined;
  const there = entry?.status === 'ready' || entry?.status === 'rendering';
  const stems = now && there ? entry?.stems ?? null : null;
  if (!stems) audioEngine.setSound('piano'); // (first, or the singing's going would lay the music anew once more)
  audioEngine.setStems(stems);
  playbackSound = !there ? 'piano' : wantsBoth ? 'both' : 'sung';
  // Until there is something sung, the piano plays on as it was: one change, once there is something to hear.
  if (stems) audioEngine.setSound(playbackSound);
  // Made on an earlier visit: loaded from the service; still being made (asked for before the page
  // reloaded): followed again, so it can be cancelled.
  const timeline = now?.timeline;
  if (timeline && !entry)
    singingLookup = window.setTimeout(() => {
      const engine = audioEngine;
      if (engine && playedScore)
        void singing.restore(timeline, transpose, engine.context, currentSong?.title, tempoMapOf(playedScore).steadyBeat(engine.getCurrentBeat()));
    }, LOOKUP_AFTER_MS);
  // With the piano on: what was sung before for this piece is fetched ahead, so that the switch only switches.
  // Only on a device whose switch has been used (elsewhere no service is asked for), and once per piece as opened.
  else if (!wantsSung && !syncEnabled() && currentSong && fetchedAhead !== currentSong.id && localStorage.getItem(SOUND_KEY) !== null)
    singingLookup = window.setTimeout(() => {
      const engine = audioEngine, next = currentSinging();
      if (!engine || !next || !currentSong) return;
      fetchedAhead = currentSong.id;
      singing.forget(next.key);
      void singing.restore(next.timeline, transpose, engine.context, currentSong.title, 0, true);
    }, LOOKUP_AFTER_MS);
  renderSoundSwitch();
}

/** The switches by the voices. */
function renderSoundSwitch() {
  const shown = choosing ?? playbackSound;
  for (const group of document.querySelectorAll<HTMLElement>('[data-sound-switch]')) {
    group.hidden = syncEnabled(); // rehearsals across devices play the piano
    for (const b of group.querySelectorAll<HTMLButtonElement>('[data-sound]')) updateButton(b, { pressed: shown === 'both' || b.dataset.sound === shown });
  }
}

singing.onChange((key, entry) => {
  if (!wantsSung || key !== currentSinging()?.key) return;
  updateSinging();
  if (entry.status === 'failed') toast(t('singingFailed', { msg: entry.error ?? '' }), 'error');
});

/** "Gesang": played if it is there for this tempo and key; else generated, at once. */
async function chooseSung(both = false) {
  const now = currentSinging();
  if (!now || !audioEngine) return;
  const entry = singing.entry(now.key);
  if (entry && (entry.status === 'rendering' || entry.status === 'ready')) {
    wantSung(true, both);
    return;
  }
  // The switch answers at once; it goes back only if there is no singing to be had.
  const asked = (choosing = both ? 'both' : 'sung');
  const current = () => choosing === asked && currentSinging()?.key === now.key && !!audioEngine;
  const giveUp = (message?: string) => {
    if (message && current()) toast(message, 'error');
    if (choosing === asked) choosing = null;
    renderSoundSwitch();
  };
  renderSoundSwitch();
  if (!(await singing.available())) return giveUp(t('singingUnavailable'));
  if (!current()) return giveUp();
  let made = false;
  try {
    const { cached, active } = await singing.estimate(now.timeline, transpose);
    // Other pieces still being sung make way, so this one starts now; what they have sung is kept.
    made = cached;
    if (!cached && !active) await Promise.all((await singing.pending().catch(() => [])).map((j) => singing.stop(j.id)));
  } catch (err) {
    return giveUp(t('singingFailed', { msg: errorText(err) }));
  }
  // Changed meanwhile: not asked for any more.
  if (!current() || !audioEngine) return giveUp();
  singing.start(now.timeline, transpose, audioEngine.context, currentSong?.title, tempoMapOf(playedScore!).steadyBeat(audioEngine.getCurrentBeat()), made);
  wantSung(true, both);
}

/** With expression or without, and the lyrics' language, where the service guesses wrong: in the settings, once singing is chosen. */
function singingItems(): MenuItem[] {
  if (!wantsSung || !currentSong) return [];
  const language = singingLanguage();
  const options = [
    { label: t('singingLanguageAuto'), checked: !language, onSelect: () => setSingingLanguage(undefined) },
    { label: t('singingLanguageDe'), checked: language === 'de', onSelect: () => setSingingLanguage('de') },
    { label: t('singingLanguageEn'), checked: language === 'en', onSelect: () => setSingingLanguage('en') },
  ];
  return [{ label: t('singingExpression'), icon: 'sing', checked: singingExpression, onSelect: () => setSingingExpression(!singingExpression) }, { label: t('singingLanguage'), icon: 'sing', value: options.find((o) => o.checked)?.label ?? '', options, onSelect: () => {} }];
}

/**
 * Erscheinungsbild: the look on this device. There is only one to choose (D55), so the menu shows
 * this only on a device with an experimental one, as the way back. It waits until the repertoire.
 */
function appearanceItems() {
  const choose = (next: DesignChoice) => () => {
    if (setDesignChoice(next)) toast(t('appearanceDeferred'));
  };
  const options = themeRegistry.filter(theme => theme.menuLabel !== null).map(({ menuLabel, label, aliases }) => ({
    label: menuLabel ? t(menuLabel) : label,
    checked: DESIGN_CHOICE === aliases[0],
    onSelect: choose(aliases[0]),
  }));
  if (options.length < 2) return [];
  return [{ label: hasExperimentalAppearance() ? t('experimentalAppearance') : t('appearance'), icon: 'sheet' as const, value: options.find((o) => o.checked)?.label ?? '', options, onSelect: () => {} }];
}

// Theme changes repaint retained resources without touching the audio/session lifecycle.
// Font completion uses the same repaint path.
function repaintForTheme() {
  pianoRoll?.repaint();
  pictures.repaint();
  drawMarks();
  renderNow();
}

function languageItems() {
  return [
    { label: 'Deutsch', icon: 'globe' as const, checked: lang === 'de', onSelect: () => lang !== 'de' && setLang('de') },
    { label: 'English', icon: 'globe' as const, checked: lang === 'en', onSelect: () => lang !== 'en' && setLang('en') },
  ];
}
document.querySelector<HTMLButtonElement>('#lib-menu-btn')!.addEventListener('click', (e) => {
  const anchor = e.currentTarget as HTMLElement;
  openLibraryMenu(anchor, [...fullscreenItems(), ...appearanceItems(), ...paperItems(anchor), ...languageItems(), ...introItems('library'), {label:t('accountArea'),icon:'users',onSelect:()=>{void openAccountArea(anchor);}}], t('librarySettings'));
});

/** The paper design's paper, to choose on this device (paper.ts). */
function paperItems(anchor: HTMLElement) {
  return [{ label: t('paperMenu'), icon: 'sheet' as const, onSelect: () => openPaperSheet(anchor) }];
}

function openPaperSheet(opener: HTMLElement | null) {
  const body = createPanelPart('div','paper-body');
  const lead = createPanelPart('p','ctl-note');
  lead.textContent = t('paperLead');
  const list = createLibraryPart('div', 'paper-list');
  list.setAttribute('role', 'radiogroup');
  list.setAttribute('aria-label', t('paperMenu'));
  const buttons = new Map<PaperKind, HTMLButtonElement>();
  const mark = () => buttons.forEach((b, k) => b.setAttribute('aria-checked', String(k === paperKind())));
  for (const kind of PAPER_KINDS) {
    const b = createButton({text:'',variant:'paper-choice'});
    b.setAttribute('role', 'radio');
    const swatch = createLibraryPart('canvas', 'paper-swatch');
    swatch.setAttribute('aria-hidden', 'true');
    const text = createLibraryPart('span', 'paper-text');
    const name = document.createElement('b');
    name.textContent = t(`paper_${kind}` as MessageKey);
    const desc = document.createElement('span');
    desc.textContent = t(`paper_${kind}_desc` as MessageKey);
    text.append(name, desc);
    b.append(swatch, text);
    b.addEventListener('click', () => {
      if (setPaperKind(kind)) toast(t('appearanceDeferred'));
      mark();
    });
    buttons.set(kind, b);
    list.appendChild(b);
  }
  mark();
  body.append(lead, list);
  openLibrarySheet(t('paperMenu'), body, opener);
  // The previews, one per frame: each paper is made the first time it's shown.
  PAPER_KINDS.forEach((kind, i) =>
    window.setTimeout(() => {
      const c = buttons.get(kind)!.querySelector('canvas')!;
      paintSwatch(c, kind, c.clientWidth || 240, c.clientHeight || 96);
    }, 60 + i * 50),
  );
}

/** The introduction, to see again (intro.ts) -- while it's a draft, only where it's switched on. */
function introItems(tour: 'library' | 'player') {
  return INTRO_ON ? [{ label: t('introMenu'), icon: 'help' as const, onSelect: () => window.setTimeout(() => startIntro(tour), 250) }] : [];
}

/**
 * Starts a screen's tour the first time it opens, once the screen has settled: its content in
 * place, no dialog or menu open, nothing playing, and not in the sing-along view.
 */
function offerIntro(tour: 'library' | 'player') {
  if (!introDue(tour)) return;
  const until = performance.now() + 15000;
  const check = () => {
    const screen = tour === 'library' ? 'mode-library' : 'mode-player';
    if (!app.classList.contains(screen) || performance.now() > until || introRunning() || !introDue(tour)) return;
    const ready =
      !document.querySelector('.overlay') &&
      !app.classList.contains('entering') &&
      !audioEngine?.isPlaying() &&
      !app.classList.contains('sing-along') &&
      (tour === 'player' ? !!currentScore : !!document.querySelector('#song-grid .song-card:not(.skeleton)'));
    if (ready) startIntro(tour);
    else window.setTimeout(check, 400);
  };
  window.setTimeout(check, 900);
}

// Brand marks (static) -- drawn once they have a layout size.
function drawMarks() {
  document.querySelectorAll<HTMLCanvasElement>('canvas.mark').forEach((c) => {
    const p = prepareCanvas(c);
    if (p) drawMark(p.ctx, p.w);
  });
}

// ---------------------------------------------------------------------------------------------
// Repertoire
// ---------------------------------------------------------------------------------------------

function allSongs(): SongEntry[] {
  // The bundled samples belong to the public folder and to the first ensemble (which has everything).
  const builtins = currentEnsemble === PUBLIC_ID ? BUILTIN_SONGS : [];
  return [...builtins, ...importedSongs, ...privateSongs];
}

interface SongMeta {
  tempo?: number;
  by: string;
  voices: string;
  bars: number;
  key: string;
  strands: Strands;
}
const metaCache = new Map<string, Promise<SongMeta | null>>();
const pictures = new RepertoirePictures();
let metaQueue: Promise<unknown> = Promise.resolve();

async function readSongText(song: SongEntry): Promise<string> {
  return song.xml ? song.xml : song.imported ? scoreBody(song.id) : await fetch(song.url!).then(r=>r.text());
}

function parseSong(song: SongEntry, text: string): Score {
  // Built-in songs (fetched by URL) and imported MusicXML/.mxl files are MusicXML text; MIDI
  // imports were already parsed into a Score at import time and stored as its JSON serialization.
  return song.format === 'score' ? normalizeStoredScore(JSON.parse(text) as Partial<Score>) : parseMusicXML(text);
}

/**
 * MIDI imports are stored as the Score JSON of the parser version that imported them -- older
 * ones predate fields added since (rehearsal marks, slurs, key signatures), so fill in the
 * defaults a fresh import would have instead of letting a missing field crash the player.
 */
function normalizeStoredScore(raw: Partial<Score>): Score {
  const notes = raw.notes ?? [];
  return {
    ...raw,
    title: raw.title ?? '',
    parts: raw.parts ?? [],
    notes,
    measures: (raw.measures ?? []).map((m) => ({ ...m, fifths: Number.isFinite(m.fifths) ? m.fifths : 0 })),
    slurs: raw.slurs ?? [],
    totalBeats: raw.totalBeats ?? notes.reduce((max, n) => Math.max(max, n.startBeat + n.durationBeats), 0),
    rehearsalMarks: raw.rehearsalMarks ?? [],
  };
}

/** How many bars the piece has as printed (played out, a repeated bar comes again under its number). */
function barCount(score: Score): number {
  return score.measures.reduce((max, m) => Math.max(max, m.number), 0) || score.measures.length;
}

/** The piece's time signatures in order of appearance, e.g. "12/8, 5/8, 6/8" for a changing metre. */
function timeSignatureList(score: Score): string {
  return [...new Set(score.measures.map((m) => `${m.beats}/${m.beatType}`))].join(', ');
}

/** What a piece's booklet and its line in the index show -- parsed once per song version, one at a time so a big library doesn't freeze the page. */
function songMeta(song: SongEntry): Promise<SongMeta | null> {
  const key = `${song.id}:${song.contentHash ?? song.xml?.length ?? 0}:${JSON.stringify(song.partNameOverrides ?? '')}`;
  let cached = metaCache.get(key);
  if (!cached) {
    cached = (metaQueue = metaQueue.then(
      () =>
        new Promise<SongMeta | null>((resolve) => {
          setTimeout(async () => {
            try {
              const score = parseSong(song, await readSongText(song));
              const first = score.measures[0];
              const by = composerName(score.composer);
              composers.set(song.id, by);
              resolve({
                tempo: score.tempo,
                by,
                voices: voicing(score.parts.map((p) => song.partNameOverrides?.[p.id] ?? p.name)) || countLabel(score.parts.length, 'voicesOne', 'voicesMany'),
                bars: barCount(score),
                // MIDI imports carry no key signature (older ones not even a fifths field), so no key is named for them.
                key: first && song.format !== 'score' ? keyName(first.fifths, first.mode) : '',
                strands: strandsFromScore(score),
              });
            } catch {
              resolve(null);
            }
          }, 0);
        }),
    )) as Promise<SongMeta | null>;
    metaCache.set(key, cached);
  }
  return cached;
}
const composers = new Map<string, string>(); // by song, as far as they are known yet (search, sorting)

// The repertoire lies there as booklets or as a printed index (D67): each device keeps to the one it
// chose; without a choice a phone shows the index, where twice as many pieces fit.
type LibraryView = 'booklets' | 'list';
const LIBRARY_VIEW_KEY = 'lightscore-library-view';
let libraryView: LibraryView = (() => {
  const saved = localStorage.getItem(LIBRARY_VIEW_KEY);
  return saved === 'booklets' || saved === 'list' ? saved : matchBreakpoint('compact', 'max').matches ? 'list' : 'booklets';
})();
// The index can be sorted by a column, for oneself and for now; the numbers stay the ensemble's.
let indexOrder: 'number' | 'title' | 'by' = 'number';
const sorted = () => libraryView === 'list' && indexOrder !== 'number';

/** The piece last opened on this device: its lines shine as long as no other is in the hand. */
let openedBefore: string | null = null; // on an earlier visit (see notePlace)
function lastOpened(): string | null {
  return loadedSongId ?? openedBefore;
}
const cardOf = (id: string | null) => (id ? songGridEl.querySelector<HTMLElement>(`.song-card[data-id="${CSS.escape(id)}"]`) : null);

const OFFLINE_MARK = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M7 17H6a4 4 0 0 1-1-8 6 6 0 0 1 11-2 5 5 0 0 1 2 10h-1M9 16l2 2 4-5"/></svg>';
/** Thicker the longer the piece is. */
const leavesOf = (bars: number) => (bars < 54 ? 'thin' : bars < 90 ? 'slim' : bars < 126 ? 'full' : 'thick');

function songCard(song: SongEntry): HTMLLIElement {
  const row = libraryView === 'list';
  // Built with DOM APIs and textContent throughout -- song titles come from the shared library,
  // where anyone with the PIN can set them, so they must never be parsed as HTML.
  const li = createCard({ as: 'li', variant: row ? 'library-row' : 'library' }) as HTMLLIElement;
  li.dataset.id = song.id;
  const open = createButton({ text: '', variant: row ? 'library-row-open' : 'library-open' });
  open.setAttribute('aria-label', t('open', { title: song.title }));
  const cover = createLibraryPart('canvas', row ? 'row-cover' : 'booklet-cover');
  cover.setAttribute('aria-hidden', 'true');
  const title = createLibraryPart('span', row ? 'row-title' : 'booklet-title', { text: song.title });
  // A word too long for a cover is set smaller, before it would have to break.
  if (song.title.split(/[\s-]+/).some((word) => word.length > 12)) title.dataset.long = '';
  const unavailable = !!song.imported && isOffline() && !isPrepared(song.id);
  const note = unavailable ? off('unavailable') : song.imported ? '' : song.localOnly ? pt('privatePractice') : t('sample');
  const by = createLibraryPart('span', row ? 'row-fact' : 'booklet-by');
  const voices = createLibraryPart('span', row ? 'row-fact-voices' : 'booklet-foot', { text: row ? '' : note });
  let mark: HTMLElement | null = null;
  if (song.imported && isPrepared(song.id)) {
    mark = createBadge({ variant: row ? 'offline-prepared-row' : 'offline-prepared', text: '' });
    mark.title = off('available');
    mark.setAttribute('aria-label', off('available'));
    mark.innerHTML = OFFLINE_MARK;
  }
  if (unavailable) {
    updateButton(open, { disabled: true });
    li.setAttribute('data-offline-unavailable', '');
    open.title = off('unavailable');
  }
  let filled: (m: SongMeta) => void;
  if (row) {
    const body = createLibraryPart('span', 'song-body');
    const phone = createLibraryPart('span', 'row-phone', { text: note });
    body.append(title);
    if (mark) body.append(mark);
    if (note) body.append(createLibraryPart('span', 'row-note', { text: note }));
    body.append(phone);
    const course = createLibraryPart('span', 'row-covers');
    course.append(cover);
    cover.dataset.strip = '';
    const key = createLibraryPart('span', 'row-fact-wide');
    const bars = createLibraryPart('span', 'row-figure');
    open.append(createLibraryPart('span', 'row-number'), body, by, course, voices, key, bars);
    li.append(open);
    filled = (m) => {
      by.textContent = m.by;
      voices.textContent = m.voices;
      key.textContent = m.key;
      bars.textContent = String(m.bars);
      phone.textContent = [m.by, m.voices, note].filter(Boolean).join(' · ');
    };
  } else {
    open.append(by, title, voices);
    li.append(cover, open);
    if (mark) li.append(mark);
    filled = (m) => {
      by.textContent = m.by;
      voices.textContent = [m.voices, note].filter(Boolean).join(' · ');
      li.dataset.leaves = leavesOf(m.bars);
    };
  }
  if (song.imported) {
    const more = createIconButton({ variant: row ? 'library-row-more' : 'library-more', label: t('moreFor', { title: song.title }) });
    more.innerHTML = icon('more');
    li.appendChild(more);
  }
  if (!unavailable) void songMeta(song).then((m) => {
    if (!m || !li.isConnected) return;
    filled(m);
    pictures.show(li, cover, m.strands);
    if (sorted() && indexOrder === 'by') sortSoon();
  });
  return li;
}

/** The index's own headings; "Title" and "By" sort it for oneself, "No." puts it back in order. */
function indexHead(): HTMLLIElement {
  const head = createLibraryPart('li', 'index-head') as HTMLLIElement;
  const word = (key: MessageKey, order?: typeof indexOrder) => {
    if (!order) return createLibraryPart('span', 'index-word', { text: t(key) });
    const button = createButton({ variant: 'library-sort', text: t(key), pressed: indexOrder === order });
    button.dataset.sort = order;
    return button;
  };
  head.append(word('indexNumber', 'number'), word('indexTitle', 'title'), word('indexBy', 'by'), word('indexCourse'), word('indexVoices'), createLibraryPart('span', 'index-word-wide', { text: t('indexKey') }), createLibraryPart('span', 'index-word-figure', { text: t('indexBars') }));
  return head;
}
let sortTimer = 0;
/** The composers arrive one by one: sorted anew once a few more are known. */
function sortSoon() {
  sortTimer ||= window.setTimeout(() => {
    sortTimer = 0;
    renderSongList();
  }, 200);
}

/** The songs' cards as they stand, by what they show: a card that shows the same stays the same. */
const cards = new Map<string, { shows: string; card: HTMLLIElement }>();
function cardFor(song: SongEntry): HTMLLIElement {
  const shows = JSON.stringify([libraryView, song.title, song.contentHash ?? song.xml?.length, song.partNameOverrides, song.imported, song.localOnly, isPrepared(song.id), isOffline()]);
  const known = cards.get(song.id);
  if (known?.shows === shows) return known.card;
  const card = songCard(song);
  cards.set(song.id, { shows, card });
  return card;
}

function renderSongList() {
  // Not under a card being moved: once it's put down.
  if (reorder.dragging()) {
    songListStale = true;
    return;
  }
  const songs = allSongs();
  const q = searchInput.value.trim().toLowerCase();
  searchWrapEl.hidden = songs.length <= SEARCH_THRESHOLD && !q;
  const shown = q ? songs.filter((s) => `${s.title} ${composers.get(s.id) ?? ''}`.toLowerCase().includes(q)) : [...songs];
  if (sorted()) {
    const by = (s: SongEntry) => composerOrder(composers.get(s.id) ?? '');
    const compare = (a: string, b: string) => a.localeCompare(b, lang, { numeric: true, sensitivity: 'base' });
    // (Pieces nobody signed come last.)
    shown.sort((a, b) => (indexOrder === 'by' && (Number(!by(a)) - Number(!by(b)) || compare(by(a), by(b)))) || compare(a.title, b.title));
  }
  for (const id of cards.keys()) if (!songs.some((s) => s.id === id)) cards.delete(id);
  const items: HTMLElement[] = shown.map(cardFor);
  if (libraryView === 'list') {
    shown.forEach((song, i) => (items[i].querySelector('.song-number')!.textContent = String(songs.indexOf(song) + 1)));
    if (shown.length) items.unshift(indexHead());
  }
  if (libraryState === 'loading') {
    const loading = createLibraryPart('li', 'empty-note');
    loading.append(createLoading({text:t('loadingLibrary')}));
    items.push(loading);
  }
  if (q && !shown.length) {
    const empty = createLibraryPart('li', 'empty-note');
    empty.append(createEmptyState({title:t('noMatches', { q: searchInput.value.trim() })}));
    items.push(empty);
  }
  songGridEl.className = libraryPartRecipe(libraryView === 'list' && shown.length ? 'song-index' : 'song-grid');
  songGridEl.replaceChildren(...items);
  pictures.keep((card) => cards.get(card.dataset.id!)?.card === card);
  markLastOpened();
  if (!songs.length && libraryState === 'ready') {const empty=createLibraryPart('li','empty-note');empty.append(createEmptyState({title:pt(editable()?'emptyEditable':'emptyPieces')}));songGridEl.append(empty);}
  // How to add a piece by dropping it is for a repertoire that has only just begun.
  document.querySelector<HTMLElement>('.lib-tip')!.hidden = !editable() || !songs.length || songs.length > SEARCH_THRESHOLD;
  const count = countLabel(songs.length, 'arrangementsOne', 'arrangementsMany');
  libCountEl.textContent = !songs.length ? '' : !serverLibraryEnabled ? t('onThisDevice', { count }) : inPublicFolder() ? t('publicCount', { count }) : libraryState === 'ready' ? t('sharedWithChoir', { count }) : t('onThisDevice', { count });
  renderLibraryBanner();
  if (libraryState !== 'loading') tableLaid();
}
let tableLaid = () => {};
const tableIsLaid = new Promise<void>((done) => (tableLaid = done));

function renderLibraryBanner() {
  libBannerEl.replaceChildren();
  if (isOffline()) {libBannerEl.hidden=false;updateLibraryBanner(libBannerEl, true);libBannerEl.textContent=off('banner');return;}
  // (That it is loading stands where the pieces will lie.)
  libBannerEl.hidden = libraryState === 'loading' || (libraryState === 'ready' && !libraryFromCache);
  if (libBannerEl.hidden) return;
  if (libraryState === 'ready') {
    if (libraryFromCache) {
      updateLibraryBanner(libBannerEl, true);
      libBannerEl.textContent = t('offlineSaved');
    }
    return;
  }
  updateLibraryBanner(libBannerEl, libraryState !== 'offline' && libraryState !== 'locked');
  const text = document.createElement('div');
  if (libraryState === 'unconfigured') text.textContent = t('notConfigured');
  else {
    const b = document.createElement('b');
    b.textContent = t('offlineTitle');
    const p = document.createElement('span');
    p.textContent = t('offlineBody', { msg: libraryError });
    text.append(b, p);
    const retry = createButton({text:t('retry')});
    retry.addEventListener('click', () => location.reload());
    libBannerEl.append(text, retry);
    return;
  }
  libBannerEl.appendChild(text);
}

searchInput.addEventListener('input', renderSongList);

document.querySelectorAll<HTMLButtonElement>('#lib-view [data-library-view]').forEach((b) => {
  updateButton(b, { pressed: b.dataset.libraryView === libraryView });
  b.addEventListener('click', () => {
    libraryView = b.dataset.libraryView as LibraryView;
    localStorage.setItem(LIBRARY_VIEW_KEY, libraryView);
    document.querySelectorAll<HTMLButtonElement>('#lib-view [data-library-view]').forEach((other) => updateButton(other, { pressed: other === b }));
    renderSongList();
  });
});

// Light lies on one piece only: the one in the hand (pointed at, or reached by keyboard), else the
// one last opened, else the first. The desk lamp stays over the latter (D78).
const deskLamp = new DeskLamp(document.querySelector<HTMLElement>('.lib-scroll')!, songGridEl);
const lampCard = () => cardOf(lastOpened()) ?? songGridEl.querySelector<HTMLElement>('.song-card');
function markLastOpened() {
  const last = cardOf(lastOpened());
  songGridEl.querySelector('.song-note[data-last]')?.remove();
  if (last && libraryView === 'list') {
    const note = createLibraryPart('span', 'row-note', { text: t('lastOpened') });
    note.dataset.last = '';
    last.querySelector('.song-title')!.after(note);
  }
  pictures.light(lampCard());
  deskLamp.over(lampCard());
}
/** The repertoire comes into sight. */
function showRepertoire() {
  layLinen();
  markLastOpened();
  if (libraryView !== 'list') setTimeout(prepareBooklets, 400);
}
const cardUnder = (e: Event) => (e.target as HTMLElement).closest<HTMLElement>('.song-card');
songGridEl.addEventListener('pointerover', (e) => pictures.light(cardUnder(e) ?? lampCard()));
songGridEl.addEventListener('pointerleave', () => pictures.light(lampCard()));
songGridEl.addEventListener('focusin', (e) => {
  if ((e.target as HTMLElement).matches(':focus-visible')) pictures.light(cardUnder(e) ?? lampCard());
});
songGridEl.addEventListener('focusout', () => pictures.light(lampCard()));

songGridEl.addEventListener('click', (e) => {
  const target = e.target as HTMLElement;
  const sort = target.closest<HTMLElement>('[data-sort]');
  if (sort) {
    indexOrder = sort.dataset.sort as typeof indexOrder;
    renderSongList();
    songGridEl.querySelector<HTMLElement>(`[data-sort=${indexOrder}]`)?.focus({ preventScroll: true });
    return;
  }
  const li = target.closest<HTMLElement>('li.song-card');
  const song = allSongs().find((s) => s.id === li?.dataset.id);
  if (!song) return;
  const more = target.closest<HTMLButtonElement>('.song-more');
  if (more) {
    openLibraryMenu(
      more,
      [
        {label: isPrepared(song.id)?off('remove'):off('prepare'),icon:'file',disabled:isOffline()&&!isPrepared(song.id),onSelect:()=>void (isPrepared(song.id)?unpreparePiece(song.id):preparePiece(song.id)).catch(e=>toast(errorText(e),'error'))},
        ...compareItems(song),
        ...(editable() ? [
        { label: t('rename'), icon: 'pencil' as const, onSelect: () => void renameSong(song, more) },
        ...moveItems(song),
        { label: t('delete'), icon: 'trash' as const, danger: true, onSelect: () => void confirmDelete(song, more) },
        ] : []),
      ],
      song.title,
    );
    return;
  }
  if (target.closest('.song-open')) void openPiece(song);
});

/** The piece's booklet, if it lies there in sight and may move. (The index is a list: nothing opens in it.) */
function bookletOf(id: string | null): HTMLElement | null {
  const place = libraryView === 'list' ? null : cardOf(id);
  if (!place || matchMedia('(prefers-reduced-motion: reduce)').matches) return null;
  const { top, bottom } = place.getBoundingClientRect();
  return bottom > 0 && top < libraryScreen.clientHeight ? place : null;
}
/** Opens a piece from the repertoire: its booklet is taken in hand, and opens once the piece is read. */
async function openPiece(song: SongEntry) {
  if (opening && !opening.over) return;
  const booklet = syncEnabled() && !sharedReady ? null : bookletOf(song.id);
  if (booklet) opening = openBooklet(booklet, playerScreen, (scale) => pictures.cover(booklet, scale));
  await selectSong(song).catch((err) => {
    noOpening();
    throw err;
  });
}

/** Back to the scan a song was read from: whatever is noticed later can still be held against the original. */
function compareItems(song: SongEntry): MenuItem[] {
  const id = song.scanId;
  if (!id || !transcriptionUi.comparable()) return [];
  return [{ label: tr('compareWithOriginal'), icon: 'file', onSelect: () => void transcriptionUi.compare(id, song.title).catch((err) => toast(errorText(err), 'error')) }];
}

async function confirmDelete(song: SongEntry, opener?:Element|null) {
  // A shared-library delete removes the song for everyone, not just this device -- worth a
  // deliberate confirmation step (unlike this app's usual "any device can change shared state
  // immediately" trust model for renames/playback) since it's the one destructive, unrecoverable
  // action in the whole library.
  const ok = await libraryPrompt({ title: t('deleteTitle', { title: song.title }), body: t('deleteBody'), confirmLabel: t('delete'), danger: true, opener });
  if (!ok) return;
  // No optimistic local removal: the shared onSnapshot listener updates `importedSongs` and
  // re-renders for every device (including this one) once Firestore reflects the delete.
  try {
    await deleteImportedSong(song.id);
  } catch (err) {
    toast(t('deleteFailed', { msg: errorText(err) }), 'error');
  }
}

async function renameSong(song: SongEntry, opener?:Element|null) {
  const value = await libraryPrompt({title:t('renameSong'), value:song.title, confirmLabel:t('save'), opener});
  if (!value) return;
  applySongTitle(song.id, value, song.title);
}

/** Renames a library song everywhere it shows, rolling back if the shared write fails. */
function applySongTitle(songId: string, value: string, previousTitle: string) {
  // Applied immediately, not after the Firestore round-trip resolves -- waiting made every rename
  // visibly flash back to the old title first, and a failed write had no visible sign at all.
  const setLocal = (title: string) => {
    const entry = importedSongs.find((s) => s.id === songId);
    if (entry) entry.title = title;
    if (currentSong?.id === songId) {
      songTitleEl.textContent = title;
      if (currentScore) currentScore.title = title;
    }
    renderSongList();
  };
  setLocal(value);
  void updateSongMetadata(songId, { title: value }).catch((err) => {
    if((err as {status?:number}).status!==409)setLocal(previousTitle);
    toast(t('renameFailed', { msg: errorText(err) }), 'error');
  });
}

function errorText(err: unknown): string {
  if(err && typeof err==='object' && 'code' in err && typeof err.code==='string')return domainError(String(err.code));
  return err instanceof Error ? err.message : String(err);
}

// What notation programs call a score nobody gave a title: the file's name says more.
const PLACEHOLDER_TITLES = /^(untitled( score)?|unbenannte partitur|titel|title|partitur|score)$/i;

/** A title from a file's name: without its extension and a leading running number ("7. "). */
function titleFromFileName(name: string): string {
  return name.replace(/\.(musicxml|xml|mxl|mid|midi)$/i, '').replace(/^\s*\d+\s*[.)_-]\s*/, '').trim() || name;
}

async function importFiles(files: FileList | File[]) {
  if(isOffline()){toast(off('online'));return;}
  if (serverLibraryEnabled && inPublicFolder()) return; // look and listen only
  // In the order of their names, numbers counted as numbers ("2." before "10."): a show's
  // numbered pieces arrive in the repertoire in running order.
  const list = Array.from(files)
    .filter((f) => ACCEPTED_EXTENSIONS.some((ext) => f.name.toLowerCase().endsWith(ext)))
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }));
  if (!list.length) {
    toast(t('wrongFileType'), 'error');
    return;
  }

  let lastImported: SongEntry | null = null;
  for (const file of list) {
    toast(t('adding', { name: file.name }));
    try {
      const isMidi = MIDI_EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext));
      let title: string;
      let xml: string;
      let format: SongFormat;
      if (isMidi) {
        // MIDI notes are already plain numeric pitches with no notation-level spelling to
        // reconstruct, so this stores the parsed Score directly (as JSON) rather than forcing it
        // through a synthetic MusicXML round-trip that would only add a lossy conversion step.
        const score = parseMIDI(await file.arrayBuffer());
        title = score.title && score.title !== 'Untitled' ? score.title : file.name.replace(/\.(mid|midi)$/i, '');
        xml = JSON.stringify(score);
        format = 'score';
      } else {
        xml = await readScoreFile(file);
        const score = parseMusicXML(xml); // validates the file and gives us a title
        title = score.title && !PLACEHOLDER_TITLES.test(score.title) ? score.title : titleFromFileName(file.name);
        format = 'musicxml';
      }
      const id = await saveImportedSong({ title, xml, format, ensemble: importEnsemble() });
      lastImported = { id, title, xml, format, imported: editable(),localOnly:!editable() };
      if(!editable()){privateSongs.push(lastImported);toast(pt('privatePractice'));}else toast(t('added', { title }));
    } catch (err) {
      toast(t('addFailed', { name: file.name, msg: err instanceof Error ? err.message : 'invalid file' }), 'error');
    }
  }
  // The onSnapshot listener will render the confirmed list; select the new song immediately
  // rather than waiting on that round trip.
  if (lastImported) void selectSong(lastImported);
}

// The repertoire's order, set by hand (reorder.ts) by the ensemble's leaders: a long press lifts a
// card, letting go puts it down -- for everyone in the ensemble. The bundled samples stay first; while searching, the list
// is only part of the order, so nothing moves then.
let songListStale = false;
const reorder = attachReorder(songGridEl, document.querySelector<HTMLElement>('.lib-scroll')!, {
  movable: (card) => !inPublicFolder() && editable() && libraryState === 'ready' && !searchInput.value.trim() && !sorted() && !!importedSongs.find((s) => s.id === card.dataset.id),
  onDrop: (ids) => {
    const places=ids.filter(id=>importedSongs.some(song=>song.id===id)).map((id,sortKey)=>({id,sortKey}));
    for(const place of places){const song=importedSongs.find(s=>s.id===place.id);if(song)song.order=place.sortKey;}
    importedSongs.sort((a,b)=>(a.order??0)-(b.order??0));
    // Reload restores the server order; a persistent toast would disappear immediately.
    saveSongOrder(places).catch(()=>location.reload());
  },
  onEnd: () => {
    deskLamp.fall();
    // (In the index the numbers are the order.)
    if (songListStale || libraryView === 'list') {
      songListStale = false;
      renderSongList();
    }
  },
});

// One way to add a piece, two ways to do it: a file that is there already, or read from sheet music.
importBtn.addEventListener('click', () => {
  const read = document.querySelector<HTMLButtonElement>('#transcription-entry')!;
  if (read.hidden) return importInput.click();
  openLibraryMenu(importBtn, [
    { label: t('addFromFile'), icon: 'file', onSelect: () => importInput.click() },
    { label: tr('entry'), icon: 'sheet', disabled: read.disabled, onSelect: () => read.click() },
  ], t('addArrangement'));
});
importInput.addEventListener('change', () => {
  if (importInput.files?.length) void importFiles(importInput.files);
  importInput.value = '';
});
// Files can be dropped anywhere on the repertoire page, not just on one small target.
let dragDepth = 0;
libraryEl.addEventListener('dragenter', (e) => {
  if (!e.dataTransfer?.types.includes('Files') || inPublicFolder()) return;
  dragDepth++;
  libraryEl.classList.add('drag-over');
});
libraryEl.addEventListener('dragover', (e) => e.preventDefault());
libraryEl.addEventListener('dragleave', () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) libraryEl.classList.remove('drag-over');
});
libraryEl.addEventListener('drop', (e) => {
  e.preventDefault();
  dragDepth = 0;
  libraryEl.classList.remove('drag-over');
  if (e.dataTransfer?.files.length) void importFiles(e.dataTransfer.files);
});

// ---------------------------------------------------------------------------------------------
// Loading a song
// ---------------------------------------------------------------------------------------------

/**
 * Announces a song choice to the shared session; every connected device (including this one)
 * actually loads it once that choice comes back through applyPlaybackState(), same as every other
 * control below -- see pushState()'s doc comment for why nothing here applies state directly.
 */
/** Opens a song at its start -- or, `at`, where it was left (back after a reload: see notePlace). */
async function selectSong(song: SongEntry, at?: { beat: number; bpm: number; transpose: number }) {
  if(syncEnabled()){
    if(!sharedReady)return;
    if(song.id===loadedSongId && currentScore){setViewMode('player');renderNow();return;}
    const piece=await api(`/ensembles/${currentEnsemble}/pieces/${song.id}`);
    sendShared({type:'selectPiece',pieceId:piece.id,versionNo:piece.versionNo});return;
  }
  // The piece already open (the repertoire was only looked at): back to it as it was. The shared
  // state wouldn't change, so going through it wouldn't bring the player back.
  if (song.id === loadedSongId && currentScore) {
    setViewMode('player');
    renderNow();
    return;
  }
  // Every song starts at its own tempo -- never the previous song's: the saved default, else the
  // tempo written in the file, else 100.
  const fileTempo = (await songMeta(song))?.tempo;
  const startBpm = Math.min(Math.max(Math.round(at?.bpm ?? song.savedConfig?.bpm ?? fileTempo ?? DEFAULT_BPM), MIN_BPM), MAX_BPM);
  pushState({
    songId: song.id,
    playing: false,
    originBeat: at?.beat ?? 0,
    originServerTimeMs: 0,
    // A saved default (the "Save" action, see saveSongConfig) takes over from the plain reset.
    transpose: at?.transpose ?? song.savedConfig?.transpose ?? 0,
    bpm: startBpm,
    metronomeOn: false,
    loopEnabled: false,
    loopRegion: null,
    // Explicit, not omitted -- publishPlaybackState is a merge write, and a fresh song should
    // always be a fresh start regardless of whatever count-in/freshStart state was left over.
    countInBeats: 0,
    countInPulseBeats: 1,
    freshStart: !at || at.beat === 0,
  });
}

const fontsReady = canvasFontsReady();

/** Does the actual work of loading a song locally. Only ever called from applyPlaybackState(). */
async function loadSongLocally(song: SongEntry, replaceAt?:number) {
  stopRenderLoop();
  const text = await readSongText(song);
  // (Reading it holds the page up: not while its booklet is on the way into the hand.)
  await opening?.inHand;
  const score = parseSong(song, text);
  // Allocate from the stored import, before removal/display ordering. Splits get new IDs.
  const baseNumbers = assignVoiceNumbers(score.parts, song.voiceNumbers);
  if (song.splitParts?.length) splitStaves(score, song.splitParts);
  const numbers = assignVoiceNumbers(score.parts, baseNumbers);
  if (JSON.stringify(numbers) !== JSON.stringify(song.voiceNumbers) && song.imported && !song.localOnly && editable() && !isOffline()) {
    void saveVoiceNumbers(song.id, numbers).then(saved => {
      if (saved) song.voiceNumbers = numbers;
    }).catch(() => { /* Optional persistence must never interrupt rehearsal. */ });
  }
  await fontsReady;
  if (song.partNameOverrides) {
    for (const part of score.parts) {
      const override = song.partNameOverrides[part.id];
      // A part renamed as one voice: its staves, made voices of their own, keep the name with their suffix.
      const whole = part.sourceId ? song.partNameOverrides[part.sourceId] : undefined;
      if (override) part.name = override;
      else if (whole) part.name = whole + part.name.slice((part.sourceName ?? '').length);
    }
  }
  applyVoiceSetup(score, song);
  if(replaceAt && playerSession?.clock.usable){const delay=replaceAt-playerSession.clock.serverNow();if(delay>0)await new Promise(resolve=>setTimeout(resolve,delay));}
  // The library title wins over the title embedded in the file -- it's what the repertoire shows,
  // and the only one a rename changes.
  if (song.title) score.title = song.title;
  currentScore = score;
  currentSong = song;
  loadedSongId = song.id;
  document.querySelector('#local-practice-note')?.remove();
  if(song.localOnly){const note=createPanelPart('p','ctl-note');note.id='local-practice-note';note.textContent=pt('privatePractice');songMetaEl.after(note);}
  // Saving tempo, key and sections as the song's default (laptop: beside the key; library songs only).
  document.querySelector<HTMLElement>('.t-save')!.hidden = !song.imported || !editable();
  notesByPart = new Map(score.parts.map((p) => [p.id, score.notes.filter((n) => n.partId === p.id).sort((a, b) => a.startBeat - b.startBeat)]));
  // Only relevant when the source has no rehearsal marks of its own (see renderSections) --
  // reloaded fresh from this song's saved config every time, never carried over from whatever the
  // previously-open song had.
  // Sections saved before repeats were played out are where their bar is first played.
  const saved = song.savedConfig;
  manualSections = score.rehearsalMarks.length ? [] : (saved?.sections ?? []).map((s) => ({ ...s, beat: saved?.played ? s.beat : playedBeat(score, s.beat) }));
  zoomOf.roll = 1;
  zoomOf.staff = 1;
  staffHeight = 1;
  zoomValueEl.textContent = '100%';
  viewOffsetBeats = 0;
  viewGlide = null;
  customStartBeat = null;
  // Force whatever timing/metronome state applyPlaybackState() applies right after this returns
  // to actually run against the brand-new AudioEngine below, rather than being skipped as
  // "unchanged" by comparison against the previous song's last-applied values.
  lastAppliedTiming = null;
  lastAppliedMetronomeOn = false;

  // What is played (and shown in the roll): with swing, the rhythm as it sounds; the sheet view
  // keeps the notation as written.
  const swing = swingZones(score, swingChosen(song));
  const played = swing.length ? swingScore(score, swing) : score;
  playedScore = played;
  audioEngine?.dispose();
  audioEngine = new AudioEngine(played, playbackSound);
  audioEngine.setLightOffsetMs(lightOffsetMs);
  audioEngine.outputLatencyOffsetMs=outputLatencyMs;
  audioEngine.sharedClockReady=()=>!syncEnabled() || !!playerSession?.clock.usable;
  audioEngine.setDuckedVolume(duckVolume);
  updateSinging();
  const partColor = (partId: string) => voiceColor(score.parts.find(p => p.id === partId)!, score);
  currentPartColor = partColor;
  // Shown first so the canvases have a real layout size when the views measure themselves.
  setViewMode('player');
  pianoRoll = new PianoRoll(canvas, played, partColor);
  pianoRoll.setVoiceLight(voiceLight);
  pianoRoll.setLoopRegion(null);
  pianoRoll.setAutoFit(followActive());
  staffView = new StaffView(staffCanvas, score, partColor);
  staffView.setSwing(swing.length ? swingMap(score, swing) : null);
  overview = new OverviewStrip(overviewCanvas, played, partColor);
  // MIDI imports have no real notated spelling -- only a heuristic chromatic fallback (see
  // staffView.ts) -- so the sheet-music view isn't offered for them at all. Force back to the
  // piano roll if the previous song was left showing the staff view.
  document.querySelector<HTMLElement>('#view-seg')!.hidden = song.format === 'score';
  if (song.format === 'score' && activeView === 'staff') activeView = 'roll';

  // Mute/solo isn't synced (see PlaybackState's doc comment) -- every device starts a new song
  // with its own fresh, all-normal mix.
  partMix = new Map(score.parts.map((p) => [p.id, 'normal' as PartMixState]));
  songTitleEl.textContent = score.title;
  songTitleEl.title = song.imported && editable() ? t('renameSong') : '';
  const first = score.measures[0];
  songMetaEl.textContent = first
    ? [song.format === 'score' ? '' : keyName(first.fifths, first.mode), timeSignatureList(score), countLabel(barCount(score), 'barsOne', 'barsMany')]
        .filter(Boolean)
        .join(' · ')
    : '';
  buildVoiceControls(score);
  applyMixToViews();
  renderSections();
  setActiveView(activeView);
  offerIntro('player');
}

// ---------------------------------------------------------------------------------------------
// Shared playback state
// ---------------------------------------------------------------------------------------------

/** The full shared-session shape reconstructed from this device's own current state. */
function currentStateSnapshot(): PlaybackState {
  return {
    songId: loadedSongId,
    playing: audioEngine?.isPlaying() ?? false,
    originBeat: engineBeat(),
    originServerTimeMs: 0,
    bpm,
    transpose,
    metronomeOn,
    loopEnabled,
    loopRegion,
    countInBeats: 0,
    countInPulseBeats: 1,
    freshStart,
    startTonesOn,
    startTones: [],
    leaderId: null,
  };
}

/**
 * The single way every synced control below changes playback/loop state: publish the change and
 * let it come back through applyPlaybackState(), rather than mutating local state directly.
 * Without the shared session (Solo mode, or no Firebase) there's nothing to round-trip through, so
 * state is applied immediately instead; a "start playing" patch has its sync-buffer origin
 * timestamp zeroed in that case, so AudioEngine.play() takes its normal "as soon as possible" path
 * instead of waiting for a sync instant nothing else is listening for. Mute/solo/true-solo are the
 * one exception -- deliberately local-only, see PlaybackState's doc comment in sync.ts -- so they
 * mutate state directly instead of going through here.
 */
function pushState(patch: Partial<PlaybackState>) {
  if (syncEnabled()) {
    if(sharedState) for(const command of preferenceCommands(patch,sharedState,currentScore?.totalBeats)) sendShared(command);
  } else {
    // The sync-buffer skip below only applies when there's no count-in or starting tones: those
    // need real scheduling room even with nobody else to sync with, so they keep a real future
    // instant instead of collapsing to "now."
    const needsLeadTime = !!patch.countInBeats || !!patch.startTones?.length;
    const local = patch.playing && !needsLeadTime ? { ...patch, originServerTimeMs: 0 } : patch;
    void applyPlaybackState({ ...currentStateSnapshot(), ...local });
  }
}

/**
 * pushState() for every "start playing at this beat" patch (Play, seek-while-playing, BPM/
 * transpose change while playing) -- waits for clock calibration to have attempted at least once
 * first (see sync.ensureCalibrated's doc comment), so the very first Play right after the app
 * loads doesn't compute its sync target against a default, unmeasured offset. `extraLeadMs` (a
 * count-in's real duration) pushes the music's start instant further out so the count-in has room
 * to play before it -- see sync.computeFutureOriginServerTimeMs's doc comment.
 */
async function publishPlayingAt(originBeat: number, extra: Partial<PlaybackState> = {}, extraLeadMs = 0) {
  if(syncEnabled()){if(sharedState)for(const command of preferenceCommands(extra,sharedState,currentScore?.totalBeats))sendShared(command);return;}
  // startTones explicitly empty unless this is a fresh Play that asked for them (merge-write rule).
  pushState({ startTones: [], ...extra, playing: true, originBeat, originServerTimeMs: sync.computeFutureOriginServerTimeMs(extraLeadMs) });
}

// Development-only local playback diagnostics.
if (import.meta.env.DEV) {
  (window as unknown as { __aiCapellaDev: unknown }).__aiCapellaDev = {
    // For the sync tests: where playback is on this device, against the wall clock.
    position: () => ({ at: Date.now(), beat: engineBeat(), playing: !!audioEngine?.isPlaying(), heldUp: !!audioEngine?.isHeldUp(), drift: audioEngine?.clockDrift() ?? 0, offset: sync.getServerTimeOffsetMs(), bpm, applying: applying !== null, song: loadedSongId }),
  };
}

/**
 * The single place that applies shared-session state locally -- see pushState()'s doc comment.
 * One state at a time, the latest winning: applying one can take a while (loading the song), and a
 * second started meanwhile could finish first -- the older state then landing last, stopping a
 * device that should play or loading the song twice. Each state is the whole session, so the ones
 * that arrive while another is being applied are skipped for the newest.
 */
let applying: Promise<void> | null = null;
let nextState: PlaybackState | null = null;
function applyPlaybackState(state: PlaybackState): Promise<void> {
  nextState = state;
  applying ??= (async () => {
    try {
      while (nextState) {
        const s = nextState;
        nextState = null;
        try {
          await applyPlaybackStateNow(s);
        } catch (err) {
          // One state failing (a song that won't load) mustn't stop the ones after it.
          console.error('Could not apply the rehearsal state:', err);
          noOpening();
        }
      }
    } finally {
      applying = null;
    }
  })();
  return applying;
}

async function applyPlaybackStateNow(state: PlaybackState) {
  if (state.songId !== loadedSongId) {
    if (!state.songId) {
      // Nothing selected yet (fresh/empty session) -- coming back into it, the repertoire then.
      if (arrivingAt?.mode === 'ensemble') endArrival();
      return;
    }
    let song = allSongs().find((s) => s.id === state.songId);
    if(!song && !inPublicFolder()){try{await scoreBody(state.songId);song=allSongs().find(s=>s.id===state.songId);}catch{}}
    if (!song) {
      pendingSongId = state.songId;
      toast(t('waitingForSong'));
      noOpening();
      return;
    }
    pendingSongId = null;
    await loadSongLocally(song);
    singingAt = null; // its own tempo and key come now: no change made by hand
  }

  bpm = state.bpm;
  transpose = state.transpose;
  updateSinging();
  pianoRoll?.setTranspose(transpose);
  staffView?.setTranspose(transpose);
  loopEnabled = state.loopEnabled;
  loopRegion = state.loopRegion;
  pianoRoll?.setLoopRegion(loopRegion);
  overview?.setLoopRegion(loopRegion);
  // No side effect of its own (only read later, synchronously, inside togglePlay) -- kept
  // unconditional/undedup'd so it's never staler than necessary.
  freshStart = state.freshStart;
  startTonesOn = state.startTonesOn;
  renderModeControls();

  if (!audioEngine) {
    refreshBindings();
    return;
  }

  if (state.metronomeOn !== lastAppliedMetronomeOn) {
    lastAppliedMetronomeOn = state.metronomeOn;
    metronomeOn = state.metronomeOn;
    audioEngine.setMetronomeEnabled(metronomeOn);
  }
  refreshBindings();

  const timingChanged =
    !lastAppliedTiming ||
    lastAppliedTiming.playing !== state.playing ||
    lastAppliedTiming.originBeat !== state.originBeat ||
    lastAppliedTiming.originServerTimeMs !== state.originServerTimeMs ||
    lastAppliedTiming.bpm !== state.bpm ||
    lastAppliedTiming.transpose !== state.transpose ||
    lastAppliedTiming.countInBeats !== state.countInBeats ||
    lastAppliedTiming.countInPulseBeats !== state.countInPulseBeats ||
    lastAppliedTiming.startTones.join() !== state.startTones.join();
  lastAppliedTiming = {
    playing: state.playing,
    originBeat: state.originBeat,
    originServerTimeMs: state.originServerTimeMs,
    bpm: state.bpm,
    transpose: state.transpose,
    countInBeats: state.countInBeats,
    countInPulseBeats: state.countInPulseBeats,
    startTones: state.startTones,
  };
  if (!timingChanged) {
    renderNow();
    return;
  }

  // Where the screen is right now: after playback moves, the view starts from exactly there and
  // travels to the new position (recenterSmoothly), never jumping first.
  const shownBefore = displayBeat();
  const travel = () => {
    viewGlide = null;
    // (Coming back after a reload: straight to the place, no travel there.)
    if (arriveDirectly) {
      viewOffsetBeats = 0;
      if (arrivingAt) arriveAt(arrivingAt);
      endArrival();
      return;
    }
    viewOffsetBeats = shownBefore - engineBeat();
    recenterSmoothly();
  };
  if (!state.playing) {
    audioEngine.stop();
    voiceLight?.playbackStopped();
    audioEngine.setPausedBeat(state.originBeat);
    customStartBeat = state.originBeat > 0 ? state.originBeat : null;
    travel();
    syncPlayButtons(false);
    stopRenderLoop();
    renderNow();
    return;
  }
  // A zero originServerTimeMs is the single-device-fallback sentinel from pushState() above --
  // no shared instant to translate, so AudioEngine.play() falls back to its own "now" default.
  const startAtEpochMs = state.originServerTimeMs > 0 ? state.originServerTimeMs - sync.getServerTimeOffsetMs() : undefined;
  audioEngine.play(state.originBeat, state.bpm, state.transpose, startAtEpochMs, state.countInBeats, state.countInPulseBeats, state.startTones);
  voiceLight?.playbackStarted(state.originBeat);
  travel();
  syncPlayButtons(true);
  startRenderLoop();
}

/** Current key after transposing, e.g. "A major" -- the key signature moves by fifths with the tonic. */
function transposedKeyName(): string {
  const first = currentScore?.measures[0];
  if (!first || currentSong?.format === 'score') return '';
  const tonic = (((first.fifths * 7) % 12) + 12) % 12;
  let fifths = ((((tonic + transpose) % 12) + 12) % 12) * 7 % 12;
  if (fifths > 6) fifths -= 12;
  return keyName(fifths, first.mode);
}

function signed(n: number): string {
  return n > 0 ? `+${n}` : n < 0 ? `−${-n}` : '±0';
}

/** Pushes the current tempo/key/loop/metronome state into every control bound to it (transport, dock, sheets, popovers). */
function refreshBindings() {
  document.querySelectorAll('[data-bind=count-in]').forEach(el=>el.textContent=t('syncCountIn',{bars:sharedState?.countIn.bars??0}));
  document.querySelectorAll('[data-bind=bpm]').forEach((el) => (el.textContent = String(bpm)));
  document.querySelectorAll('[data-bind=transpose]').forEach((el) => (el.textContent = signed(transpose)));
  const keyNow = transposedKeyName();
  document.querySelectorAll('[data-bind=key]').forEach((el) => (el.textContent = keyNow));
  document.querySelectorAll('[data-bind=key-short]').forEach((el) => (el.textContent = keyNow ? `${keyNow.split(/[ -]/)[0]} · ${signed(transpose)}` : signed(transpose)));
  document.querySelectorAll<HTMLButtonElement>('.bpm-preset').forEach((b) => updateButton(b,{pressed:Number(b.dataset.bpm)===bpm,disabled:b.disabled}));
  // Skipped while a field has focus -- otherwise a remote BPM change (another device's preset
  // click, in Ensemble mode) would overwrite whatever this device is still mid-typing.
  document.querySelectorAll<HTMLInputElement>('.bpm-input').forEach((input) => {
    if (document.activeElement !== input || syncEnabled()) input.value = String(bpm);
  });
  document.querySelectorAll<HTMLElement>('[data-action=metronome]').forEach((el) => {
    if(el.getAttribute('role')==='switch')updateSwitch(el,{variant:'player-preference',label:t('metronome'),checked:metronomeOn});
    else updateButton(el as HTMLButtonElement,{pressed:metronomeOn,disabled:(el as HTMLButtonElement).disabled});
  });
  document.querySelectorAll<HTMLElement>('[data-bind-metro]').forEach((el) => el.classList.toggle('on', metronomeOn));
  document.querySelectorAll<HTMLElement>('[data-bind-tones]').forEach((el) => el.classList.toggle('on', startTonesOn));
  document.querySelectorAll<HTMLElement>('[data-action=start-tones]').forEach((el) => {
    if(el.getAttribute('role')==='switch')updateSwitch(el,{variant:'player-preference',label:t('startTones'),checked:startTonesOn});
    else updateButton(el as HTMLButtonElement,{pressed:startTonesOn,disabled:(el as HTMLButtonElement).disabled});
  });
  let loopTitle: string;
  if (loopEnabled) loopTitle = t('stopLooping');
  else if (loopRegion && currentScore) {
    const from = measureAtBeat(currentScore, loopRegion.start)?.number ?? 1;
    const to = measureAtBeat(currentScore, Math.max(loopRegion.start, loopRegion.end - 0.001))?.number ?? from;
    loopTitle = t('loopRegion', { from, to });
  } else loopTitle = t('loopWhole');
  document.querySelectorAll<HTMLElement>('[data-action=loop]').forEach((el) => {
    updateButton(el as HTMLButtonElement,{pressed:loopEnabled,disabled:(el as HTMLButtonElement).disabled});
    el.setAttribute('aria-label', loopTitle);
    el.title = loopTitle;
  });
}

function syncPlayButtons(playing: boolean) {
  houseLight.playing(playing, (audioEngine?.getPausedBeat() ?? 0) <= (loopRegion?.start ?? 0));
  document.querySelectorAll<HTMLButtonElement>('[data-action=play]').forEach((b) => {
    b.innerHTML = icon(playing ? 'pause' : 'play');
    b.setAttribute('aria-label', playing ? t('pause') : t('play'));
    updateButton(b,{playing,disabled:b.disabled,attrs:{'aria-label':playing?t('pause'):t('play')}});
  });
  if (playing) void requestWakeLock();
  else releaseWakeLock();
}

// Keeps the phone screen on while music plays -- a song running past the screen timeout used to
// dim and lock the phone mid-rehearsal.
let wakeLock: { release: () => Promise<void> } | null = null;
async function requestWakeLock() {
  const nav = navigator as Navigator & { wakeLock?: { request: (type: 'screen') => Promise<{ release: () => Promise<void> }> } };
  if (!nav.wakeLock || wakeLock) return;
  try {
    wakeLock = await nav.wakeLock.request('screen');
  } catch {
    wakeLock = null; // denied or unsupported -- harmless
  }
}
function releaseWakeLock() {
  void wakeLock?.release().catch(() => {});
  wakeLock = null;
}
document.addEventListener('visibilitychange', () => {
  // The browser drops a wake lock whenever the page is hidden; take it again on return.
  wakeLock = null;
  if (document.visibilityState === 'visible' && audioEngine?.isPlaying()) void requestWakeLock();
});

// ---------------------------------------------------------------------------------------------
// Voices: sidebar rows, phone chips, mixer sheet
// ---------------------------------------------------------------------------------------------

function voiceRow(partId: string, name: string, color: string): HTMLLIElement {
  return createVoiceRow({partId,name,color,onlyHint:t('onlyVoice',{name}),muteLabel:t('mute',{name}),soloLabel:t('soloVoice',{name}),
    moreLabel:currentSong?.imported && editable()?t('voiceMenu',{name}):undefined,moreIcon:libraryIcon('more')});
}

function buildVoiceControls(score: Score) {
  voiceListEl.replaceChildren(...score.parts.map((p, i) => voiceRow(p.id, p.name, voiceColor(p, score))));
  chipsEl.replaceChildren(chipsEl.querySelector('[data-sound-switch]')!, ...score.parts.map((p,i)=>createVoiceChip({partId:p.id,name:p.name,color:voiceColor(p,score),title:t('onlyVoice',{name:p.name})})));
  renderChipTitles();
}

function applyMixToViews() {
  if (!currentScore) return;
  pianoRoll?.setPartMix(partMix);
  staffView?.setPartMix(partMix);
  const anySolo = Array.from(partMix.values()).some((s) => s === 'solo');
  const hidden = new Set<string>();
  const dimmed = new Set<string>();
  for (const [id, s] of partMix) {
    if (s === 'muted') hidden.add(id);
    else if (anySolo && s !== 'solo') dimmed.add(id);
  }
  overview?.setMix(dimmed, hidden);
  document.querySelectorAll<HTMLElement>('.voice-row').forEach((row) => {
    const state = partMix.get(row.dataset.part!) ?? 'normal';
    row.classList.toggle('is-muted', state === 'muted');
    row.classList.toggle('is-solo', state === 'solo');
    row.classList.toggle('is-dimmed', dimmed.has(row.dataset.part!));
    const mute=row.querySelector<HTMLButtonElement>('.mute-btn'),solo=row.querySelector<HTMLButtonElement>('.solo-btn');
    if(mute)updateButton(mute,{pressed:state==='muted'});
    if(solo)updateButton(solo,{pressed:state==='solo'});
  });
  document.querySelectorAll<HTMLElement>('.chip[data-part]').forEach((chip) => {
    const state = partMix.get(chip.dataset.part!) ?? 'normal';
    chip.classList.toggle('is-muted', state === 'muted');
    chip.classList.toggle('is-solo', state === 'solo');
    chip.classList.toggle('is-dimmed', dimmed.has(chip.dataset.part!));
    const isolated = state !== 'muted' && currentScore!.parts.every(p => p.id === chip.dataset.part || partMix.get(p.id) === 'muted');
    updateButton(chip as HTMLButtonElement, {pressed: isolated});
  });
  document.querySelectorAll<HTMLInputElement>('.duck-range').forEach((r) => (r.value = String(duckVolume)));
  document.querySelectorAll('.duck-value').forEach((o) => (o.textContent = `${Math.round(duckVolume * 100)}%`));
  renderNow();
}

function setPartMixState(partId: string, next: PartMixState) {
  partMix.set(partId, next);
  audioEngine?.setPartMixState(partId, next);
}

/**
 * "Only this voice": mutes AND hides every other voice so only this one is visible/audible (unlike
 * the Solo button, which just ducks/dims the others). Clicking the same voice again restores everyone.
 */
function toggleTrueSolo(partId: string) {
  if (!audioEngine || !currentScore) return;
  const alreadyIsolated = partMix.get(partId) !== 'muted' && currentScore.parts.every((p) => p.id === partId || partMix.get(p.id) === 'muted');
  for (const p of currentScore.parts) setPartMixState(p.id, alreadyIsolated || p.id === partId ? 'normal' : 'muted');
  applyMixToViews();
}

/** Sing-along chips: a tap switches a voice on or off (the last one heard stays on). */
function toggleHearing(partId: string) {
  if (!currentScore) return;
  const current = partMix.get(partId) ?? 'normal';
  if (current !== 'muted') {
    const heard = currentScore.parts.filter((p) => partMix.get(p.id) !== 'muted').length;
    if (heard <= 1) return;
  }
  setPartMixState(partId, current === 'muted' ? 'normal' : 'muted');
  applyMixToViews();
}

/** Chip tooltips follow what a tap does in the current view. */
function renderChipTitles() {
  const singAlong = app.classList.contains('sing-along');
  document.querySelectorAll<HTMLElement>('.chip[data-part]').forEach((chip) => {
    const part = currentScore?.parts.find(part => part.id === chip.dataset.part);
    if (!part) return;
    const name = part.name;
    chip.title = singAlong ? t('voiceOnOff', { name }) : t('onlyVoice', { name });
  });
}

// Holding a voice chip opens the voices sheet (mute, solo, volume of the others), on every screen.
let chipLongPressed = false;
let chipPressTimer: number | null = null;
chipsEl.addEventListener('pointerdown', (e) => {
  const chip = (e.target as HTMLElement).closest<HTMLElement>('.chip[data-part]');
  if (!chip) return;
  chipLongPressed = false;
  if (chipPressTimer != null) clearTimeout(chipPressTimer);
  chipPressTimer = window.setTimeout(() => {
    chipPressTimer = null;
    chipLongPressed = true;
    openMixerSheet(chip);
  }, 520);
});
for (const type of ['pointerup', 'pointercancel', 'pointerleave'] as const) {
  chipsEl.addEventListener(type, () => {
    if (chipPressTimer != null) clearTimeout(chipPressTimer);
    chipPressTimer = null;
  });
}
chipsEl.addEventListener('contextmenu', (e) => e.preventDefault());

function toggleMix(partId: string, action: PartMixState) {
  const current = partMix.get(partId) ?? 'normal';
  setPartMixState(partId, current === action ? 'normal' : action);
  applyMixToViews();
}

async function renameVoice(partId: string) {
  const part = currentScore?.parts.find((p) => p.id === partId);
  if (!part || (!currentSong?.imported || !editable())) return;
  const songId = currentSong.id;
  const previousName = part.name;
  const value = await libraryPrompt({title:t("renameVoice"),value:previousName,confirmLabel:t("save")});
  if (!value) return;
  const setName = (name: string) => {
    part.name = name;
    document.querySelectorAll<HTMLElement>(`.voice-row[data-part="${CSS.escape(partId)}"] .voice-name`).forEach((el) => {
      el.replaceChildren(document.createTextNode(name));
      updateButton(el as HTMLButtonElement,{variant:name.length>13?'player-voice-name-long':'player-voice-name'});
    });
    document.querySelectorAll<HTMLElement>(`.chip[data-part="${CSS.escape(partId)}"]`).forEach((chip) => {
      const dot = chip.querySelector('i');
      chip.replaceChildren(...(dot ? [dot] : []), document.createTextNode(name));
    });
  };
  // Applied immediately, rolled back on failure -- see applySongTitle.
  setName(value);
  void updateSongMetadata(songId, { partName: { partId, name: value } }).catch((err) => {
    if (currentSong?.id === songId) setName(previousName);
    toast(t('renameFailed', { msg: errorText(err) }), 'error');
  });
}

const CLEF_SPECS: Record<VoiceClef, NonNullable<Score['parts'][number]['clef']>> = {
  treble: { sign: 'G', line: 2 },
  treble8: { sign: 'G', line: 2, octaveChange: -1 },
  bass: { sign: 'F', line: 4 },
};

/** Applies the song's removed voices and clef choices (both stored beside the score, never in it). */
function applyVoiceSetup(score: Score, song: SongEntry) {
  const stored = new Set(song.removedParts ?? []);
  // A part removed as one voice stays removed when its staves are made voices of their own.
  const removed = new Set(score.parts.filter((p) => stored.has(p.id) || (p.sourceId && stored.has(p.sourceId))).map((p) => p.id));
  // Never leave a song without voices, even if the stored list says otherwise.
  if (removed.size && score.parts.some((p) => !removed.has(p.id))) {
    score.parts = score.parts.filter((p) => !removed.has(p.id));
    score.notes = score.notes.filter((n) => !removed.has(n.partId));
    score.slurs = score.slurs.filter((sl) => !removed.has(sl.partId));
  }
  for (const part of score.parts) {
    const choice = song.clefOverrides?.[part.id];
    // A part on several staves keeps its staves' own clefs.
    if (choice && !part.staves) part.clef = CLEF_SPECS[choice];
  }
  // Claps and stamps: recognised (a MIDI file's channel 10, a part's name), or chosen per voice.
  percussionParts = applyPercussion(score, song.percussion, song.format === 'score');
}

/** The open song's voices made percussion by applyVoiceSetup (not those written so in the file). */
let percussionParts = new Set<string>();

function voiceSetupKey(song: SongEntry): string {
  return JSON.stringify([song.contentHash,song.removedParts ?? [], song.splitParts ?? [], song.clefOverrides ?? {}, song.percussion ?? {}, !!song.swing]);
}

// Swing (swing.ts): a library song's choice is stored with it, for everyone; the bundled samples
// remember it on this device.
const SWING_KEY = 'ai-capella-swing';
function swingChosen(song: SongEntry): boolean {
  if (song.imported) return !!song.swing;
  try {
    return (JSON.parse(localStorage.getItem(SWING_KEY) ?? '[]') as string[]).includes(song.id);
  } catch {
    return false;
  }
}

async function setSwing(on: boolean) {
  const song = currentSong;
  if (!song) return;
  stopPlayback();
  if (!song.imported) {
    try {
      const list = (JSON.parse(localStorage.getItem(SWING_KEY) ?? '[]') as string[]).filter((id) => id !== song.id);
      localStorage.setItem(SWING_KEY, JSON.stringify(on ? [...list, song.id] : list));
    } catch {
      /* not remembered */
    }
    await reloadCurrentSong();
    toast(t(on ? 'swingOn' : 'swingOff'));
    return;
  }
  const previous = song.swing;
  const entry = importedSongs.find((s) => s.id === song.id);
  song.swing = on;
  if (entry) entry.swing = on;
  await reloadCurrentSong();
  toast(t(on ? 'swingOn' : 'swingOff'));
  try {
    await updateSongMetadata(song.id, { swing: on });
  } catch (err) {
    song.swing = previous;
    if (entry) entry.swing = previous;
    toast(t('changeFailed', { msg: errorText(err) }), 'error');
    await reloadCurrentSong();
  }
}

/** The clef a voice is shown with -- its chosen/notated clef, else the same pitch heuristic the sheet view uses. */
function currentClef(partId: string): VoiceClef {
  const part = currentScore?.parts.find((p) => p.id === partId);
  if (part?.clef?.sign === 'F') return 'bass';
  if (part?.clef?.sign === 'G') return part.clef.octaveChange === -1 ? 'treble8' : 'treble';
  const notes = notesByPart.get(partId) ?? [];
  const avg = notes.length ? notes.reduce((sum, n) => sum + n.midi, 0) / notes.length : 60;
  return avg >= 60 ? 'treble' : 'bass';
}

function openVoiceMenu(anchor: HTMLElement, partId: string) {
  const part = currentScore?.parts.find((p) => p.id === partId);
  if (!part || (!currentSong?.imported || !editable())) return;
  const items: MenuItem[] = [{ label: t('renameVoice'), icon: 'pencil', onSelect: () => void renameVoice(partId) }];
  // Clefs only matter for the sheet music view, which MIDI imports don't have; a part on several
  // staves keeps theirs.
  if (currentSong.format !== 'score' && !part.staves) {
    const clef = currentClef(partId);
    // Each with its sign, as printed (SMuFL: G clef, G clef with an 8 below, F clef).
    for (const [value, label, text] of [
      ['treble', t('clefTreble'), '\uE050'],
      ['treble8', t('clefTenor'), '\uE052'],
      ['bass', t('clefBass'), '\uE062'],
    ] as const) {
      items.push({ label, glyph: { text, kind: value }, checked: clef === value, onSelect: () => void setVoiceClef(partId, value) });
    }
  }
  // MIDI imports only: played as claps and stamps, or as notes (MIDI has no notation for
  // percussion beyond channel 10, which older imports didn't keep; MusicXML writes it itself).
  if (currentSong.format === 'score' && !part.staves && !part.sourceId) {
    const on = percussionParts.has(partId);
    items.push({ label: t('voicePercussion'), icon: 'quarter', checked: on, onSelect: () => void setVoicePercussion(partId, !on) });
  }
  // A part on several staves is one voice; its staves can be made voices of their own (two people
  // playing a piano's two hands), and joined again.
  const split = currentSong.splitParts ?? [];
  if (part.staves && part.staves.length > 1) {
    items.push({ label: t(part.staves.length === 2 ? 'splitHands' : 'splitStaves'), icon: 'split', onSelect: () => void setSplitParts([...split, part.id]) });
  } else if (part.sourceId) {
    const source = part.sourceId;
    const staves = currentScore?.parts.filter((p) => p.sourceId === source).length ?? 2;
    items.push({ label: t(staves === 2 ? 'joinHands' : 'joinStaves'), icon: 'join', onSelect: () => void setSplitParts(split.filter((id) => id !== source)) });
  }
  items.push({ label: t('removeVoice'), icon: 'trash', danger: true, onSelect: () => void confirmRemoveVoice(partId) });
  openLibraryMenu(anchor, items, part.name);
}

/** Writes which parts' staves are voices of their own, for everyone, and reloads the open song. */
async function setSplitParts(splitParts: string[]) {
  const song = currentSong;
  if (!song?.imported || !editable()) return;
  const previous = song.splitParts;
  song.splitParts = splitParts;
  const entry = importedSongs.find((s) => s.id === song.id);
  if (entry) entry.splitParts = splitParts;
  closeOverlay();
  await reloadCurrentSong();
  try {
    await updateSongMetadata(song.id, { splitParts });
  } catch (err) {
    song.splitParts = previous;
    if (entry) entry.splitParts = previous;
    toast(t('changeFailed', { msg: errorText(err) }), 'error');
    await reloadCurrentSong();
  }
}

/** Plays a voice as claps and stamps, or as notes again -- for everyone; the open song reloads. */
async function setVoicePercussion(partId: string, on: boolean) {
  const song = currentSong;
  if (!song?.imported || !editable()) return;
  const previous = { ...(song.percussion ?? {}) };
  song.percussion = { ...previous, [partId]: on };
  const entry = importedSongs.find((s) => s.id === song.id);
  if (entry && entry !== song) entry.percussion = song.percussion;
  void reloadCurrentSong();
  try {
    await updateSongMetadata(song.id, { percussion: { partId, on } });
  } catch (err) {
    song.percussion = previous;
    if (entry && entry !== song) entry.percussion = previous;
    toast(t('changeFailed', { msg: errorText(err) }), 'error');
    void reloadCurrentSong();
  }
}

async function setVoiceClef(partId: string, clef: VoiceClef) {
  const song = currentSong;
  const part = currentScore?.parts.find((p) => p.id === partId);
  if (!song?.imported || !part) return;
  // Applied locally straight away; written for everyone in the background (rolled back if it fails).
  const previous = { ...(song.clefOverrides ?? {}) };
  song.clefOverrides = { ...previous, [partId]: clef };
  part.clef = CLEF_SPECS[clef];
  rebuildStaffView();
  try {
    await updateSongMetadata(song.id, { clef: { partId, clef } });
  } catch (err) {
    song.clefOverrides = previous;
    toast(t('changeFailed', { msg: errorText(err) }), 'error');
    void reloadCurrentSong();
  }
}

async function confirmRemoveVoice(partId: string) {
  const part = currentScore?.parts.find((p) => p.id === partId);
  if (!part || (!currentSong?.imported || !editable()) || !currentScore) return;
  if (currentScore.parts.length <= 1) {
    toast(t('lastVoice'), 'error');
    return;
  }
  const ok = await libraryPrompt({ title: t('removeVoiceTitle', { name: part.name }), body: t('removeVoiceBody'), confirmLabel: t('remove'), danger: true });
  if (!ok) return;
  await setRemovedParts([...(currentSong.removedParts ?? []), partId]);
}

/** Writes the song's removed-voice list for everyone and reloads the open song with it. */
async function setRemovedParts(removedParts: string[]) {
  const song = currentSong;
  if (!song?.imported || !editable()) return;
  const previous = song.removedParts;
  song.removedParts = removedParts;
  const entry = importedSongs.find((s) => s.id === song.id);
  if (entry) entry.removedParts = removedParts;
  closeOverlay();
  await reloadCurrentSong();
  try {
    await updateSongMetadata(song.id, { removedParts });
  } catch (err) {
    song.removedParts = previous;
    if (entry) entry.removedParts = previous;
    toast(t('changeFailed', { msg: errorText(err) }), 'error');
    await reloadCurrentSong();
  }
}

/** Reloads the open song (paused, same position/tempo/key) after its voice setup changed. */
async function reloadCurrentSong() {
  if (!currentSong) return;
  const song = importedSongs.find((s) => s.id === currentSong!.id) ?? currentSong;
  const state = currentStateSnapshot();
  audioEngine?.stop();
  loadedSongId = null;
  await applyPlaybackState({ ...state, songId: song.id, playing: false, originServerTimeMs: 0 });
}

/** Recreates the sheet view (after a clef change), keeping its zoom/transpose/mix/sections. */
function rebuildStaffView() {
  if (!currentScore || !currentPartColor) return;
  staffView = new StaffView(staffCanvas, currentScore, currentPartColor);
  const swing = swingZones(currentScore, !!currentSong && swingChosen(currentSong));
  staffView.setSwing(swing.length ? swingMap(currentScore, swing) : null);
  staffView.setTranspose(transpose);
  staffView.setZoom(zoomOf.staff);
  syncHeightButton();
  staffView.setPartMix(partMix);
  staffView.setSections(effectiveSections());
  renderScanMarks();
  resizeCanvases();
}

function openMixerSheet(opener: HTMLElement) {
  if (!currentScore) return;
  const wrap=createPlayerPart('div','mixer-body');
  const list=createPlayerPart('ul','voice-list');
  currentScore.parts.forEach((p,i)=>list.append(voiceRow(p.id,p.name,voiceColor(p,currentScore!))));
  const sound=createSoundSwitch({label:t('sound'),place:'sheet',onBoth:()=>void chooseSung(true),choices:[{sound:'piano',label:t('soundPiano'),icon:libraryIcon('piano')},{sound:'sung',label:t('soundSung'),icon:libraryIcon('sing')}]});
  wrap.append(sound,list,createMixerVolume({id:'duck-range-sheet',label:t('othersWhileSoloing')}),createButton({text:t('reset'),variant:'library-action',layout:'tw:w-full',attrs:{'data-action':'mix-reset'}}));
  openLibrarySheet(t('voices'),wrap,opener,undefined,'player');
  renderSoundSwitch();
  applyMixToViews();
}

// ---------------------------------------------------------------------------------------------
// Tempo, key, sections, go-to-bar panels
// ---------------------------------------------------------------------------------------------

function panelHeading(label:string,note?:string) {
 const head=createPanelPart('div','ctl-head');head.append(createPanelPart('span','label',{text:label}));
 if(note!==undefined)head.append(createPanelPart('span','ctl-note',{text:note}));return head;
}
function panelStep(action:string,label:string,glyph:'minus'|'plus') {
 const button=createButton({variant:'panel-round',text:'',attrs:{'data-action':action,'aria-label':label}});button.append(libraryIcon(glyph));return button;
}
function tempoBlock(): HTMLElement {
 const block=createPanelPart('div','ctl-block'),stepper=createPanelPart('div','big-stepper'),value=createPanelPart('span','big-value'),text=document.createElement('span');
 const bound=document.createElement('b');bound.dataset.bind='bpm';text.append('= ',bound);value.append(libraryIcon('quarter'),text);
 stepper.append(panelStep('bpm-down',t('slower'),'minus'),value,panelStep('bpm-up',t('faster'),'plus'));
 const presets=createPanelPart('div','presets');
 for(const bpm of BPM_PRESETS)presets.append(createButton({variant:'panel-preset',text:String(bpm),pressed:false,attrs:{'data-action':'bpm-preset','data-bpm':bpm}}));
 const custom=createPanelPart('label','custom-tempo'),label=document.createElement('span');label.textContent=t('customTempo');
 custom.append(label,createInput({variant:'panel-tempo',type:'number',attrs:{min:MIN_BPM,max:MAX_BPM,step:0.1,inputmode:'decimal'}}));
 block.append(panelHeading(t('tempo')),stepper,presets,custom);return block;
}
function keyBlock(): HTMLElement {
 const block=createPanelPart('div','ctl-block'),stepper=createPanelPart('div','big-stepper'),value=createPanelPart('span','big-value');
 const first=currentScore?.measures[0],note=first&&currentSong?.format!=='score'?t('writtenIn',{key:keyName(first.fifths,first.mode)}):'';
 const transpose=document.createElement('b'),key=document.createElement('small');transpose.dataset.bind='transpose';key.dataset.bind='key';value.append(transpose,key);
 stepper.append(panelStep('transpose-down',t('lower'),'minus'),value,panelStep('transpose-up',t('higher'),'plus'));
 block.append(panelHeading(t('key'),note),stepper);return block;
}

// The bar last typed into "Go to bar" per song, for this visit (kept over a reload): the field
// offers it again -- the bar being played is on show beside it already.
const typedBarKey = (songId: string) => `ai-capella-typed-bar:${songId}`;

function gotoBlock(): HTMLElement {
  const block = createPanelPart('form','ctl-block');
  block.classList.add('goto');
  const maxBar = currentScore?.measures.at(-1)?.number ?? 1;
  let typed = '';
  try {
    typed = (currentSong && sessionStorage.getItem(typedBarKey(currentSong.id))) || '';
  } catch {
    /* none remembered */
  }
  const label=createPanelPart('label','label',{text:t('goToBar'),attrs:{for:'goto-input'}}),row=createPanelPart('div','goto-row');
  row.append(createInput({variant:'panel-measure',type:'number',id:'goto-input',value:typed,attrs:{min:1,max:maxBar,step:1,inputmode:'numeric',placeholder:`1–${maxBar}`}}),createButton({variant:'library-action',intent:'primary',type:'submit',text:t('go')}));
  block.append(label,row);
  block.addEventListener('submit', (e) => {
    e.preventDefault();
    const input = block.querySelector<HTMLInputElement>('input')!;
    if (!input.value.trim()) return;
    const n = Math.min(Math.max(parseInt(input.value, 10) || 1, 1), maxBar);
    input.value = String(n);
    try {
      if (currentSong) sessionStorage.setItem(typedBarKey(currentSong.id), String(n));
    } catch {
      /* not remembered */
    }
    jumpToMeasure(n);
    closeOverlay();
  });
  return block;
}

function sectionsBlock(): HTMLElement | null {
  const sections = effectiveSections();
  if (!sections.length) return null;
  const block=createPanelPart('div','ctl-block'),head=panelHeading(t('sections'),sectionsEditable()?t('addSectionsOnLaptop'):''),row=createPanelPart('div','mark-row');
  sections.forEach((s, i) => row.appendChild(sectionButton(s.label, i)));
  attachSectionMenu(row);
  block.append(head, row);
  return block;
}

function playerPreferenceBlock(action:'metronome'|'start-tones'|'voice-light',label:string,hint:string):HTMLElement {
  const block=createPlayerPart('div','switch-block'),copy=createPlayerPart('span','switch-copy');
  const name=document.createElement('b');name.textContent=label;
  copy.append(name,createPlayerPart('span','note',{text:hint}));
  block.append(copy,createSwitch({variant:'player-preference',label,checked:false,attrs:{'data-action':action}}));
  return block;
}
function metronomeBlock(): HTMLElement { return playerPreferenceBlock('metronome',t('metronome'),t('countInHint')); }
function startTonesBlock(): HTMLElement { return playerPreferenceBlock('start-tones',t('startTones'),t('startTonesHint')); }
/** The voice light's switch in the controls sheet (phones show it there): practising alone only. */
function voiceLightBlock(): HTMLElement {
  const block=playerPreferenceBlock('voice-light',t('voiceLight'),t('voiceLightHeadphones'));
  block.dataset.voiceLight='';block.hidden=sessionMode!=='solo';
  return block;
}

function openControlsSheet(opener: HTMLElement) {
  const body = createPanelPart('div','sheet-body');
  body.append(tempoBlock(), keyBlock(), metronomeBlock(), startTonesBlock(), voiceLightBlock());
  syncVoiceLightButton();
  if(syncEnabled()){const count=createButton({text:'',variant:'landing-mode'});count.dataset.bind='count-in';count.textContent=t('syncCountIn',{bars:sharedState?.countIn.bars??0});count.onclick=()=>sendShared({type:'setCountIn',bars:sharedState?.countIn.bars?0:1});body.append(count);}
  const sections = sectionsBlock();
  if (sections) body.appendChild(sections);
  body.appendChild(gotoBlock());
  openLibrarySheet(t('tempoAndKey'), body, opener,undefined,'player');
  refreshBindings();
}

// ---------------------------------------------------------------------------------------------
// Transport actions
// ---------------------------------------------------------------------------------------------

function togglePlay() {
  if(syncEnabled()){sendShared({type:sharedState?.status==='playing'||sharedState?.status==='countingIn'?'pause':'play'});return;}
  if (!audioEngine || !currentScore) return;
  if (audioEngine.isPlaying()) {
    // A plain Pause -- resuming from here later should NOT count in, only a genuinely fresh start
    // should (see freshStart's doc comment in sync.ts).
    pushState({ playing: false, originBeat: audioEngine.getCurrentBeat(), originServerTimeMs: 0, freshStart: false });
  } else {
    let fromBeat = audioEngine.getPausedBeat();
    if (loopRegion) {
      fromBeat = loopRegion.start;
    } else if (fromBeat >= currentScore.totalBeats) {
      fromBeat = 0;
    }
    // A fresh Play with the metronome on gets a synced count-in ("Einzählen") -- one measure's
    // worth of clicks at the target measure's own time signature, so 6/8 etc. count in dotted-
    // eighth pulses rather than misreading the beats numerator as quarter-note pulses. Only a
    // genuinely fresh Play does this (metronome on AND freshStart) -- BPM/transpose changes and
    // seeks while already playing explicitly zero countInBeats (see those call sites), and a
    // plain Pause->Play resume never has freshStart set, so an ordinary tempo tweak or resuming
    // where you left off never re-triggers one.
    const measure = measureAtBeat(currentScore, fromBeat);
    const countInPulseBeats = measure ? 4 / measure.beatType : 1;
    const countInBeats = metronomeOn && measure && freshStart ? measure.beats : 0;
    // Starting tones, when switched on: before every Play, including a resume.
    const startTones = startTonesOn ? distinctTones(startingPitches(fromBeat), transpose) : [];
    const extraLeadMs = (countInBeats > 0 ? countInBeats * countInPulseBeats * audioEngine.secondsPerBeatAt(fromBeat, bpm) * 1000 : 0) + startTonesLeadSec(startTones.length) * 1000;
    const sung = playbackSound !== 'piano' ? currentSinging() : null;
    if (sung) singing.listen(sung.key, sung.timeline, tempoMapOf(playedScore!).steadyBeat(fromBeat));
    void publishPlayingAt(fromBeat, { countInBeats, countInPulseBeats, startTones }, extraLeadMs);
  }
}

/**
 * The starting tone of each voice that sings in the bar playback starts in -- the note sounding at
 * `beat`, else its next note within that bar; voices that only come in later are left out. In the
 * score's voice order, top to bottom, as the voice list shows them.
 */
function startingPitches(beat: number): number[] {
  if (!currentScore) return [];
  const measure = measureAtBeat(currentScore, beat);
  const barEnd = measure ? measure.startBeat + measure.beats * (4 / measure.beatType) : beat + 4;
  const pitches: number[] = [];
  for (const part of currentScore.parts) {
    // A percussion part (claps, drums) has no note to sing.
    const notes = notesByPart.get(part.id)?.filter((n) => !n.unpitched);
    if (!notes?.length) continue;
    const sounding = notes.find((n) => n.startBeat <= beat + 1e-6 && beat < n.startBeat + n.durationBeats);
    const next = sounding ?? notes.find((n) => n.startBeat >= beat - 1e-6 && n.startBeat < barEnd - 1e-6);
    if (next) pitches.push(next.midi);
  }
  return pitches;
}

/** Stops playback and resets to the loop region's start, the last ruler-set start point, or the beginning. */
function stopPlayback() {
  if(syncEnabled()){sendShared({type:'stop'});return;}
  if (!audioEngine || !currentScore) return;
  const wasPlaying = audioEngine.isPlaying();
  const priorPausedBeat = audioEngine.getPausedBeat();
  const target = loopRegion ? loopRegion.start : (customStartBeat ?? 0);
  // Pressing Stop again while already stopped at the target (loop/custom start) goes the rest of
  // the way to the very beginning, same as a media player's Stop button.
  const alreadyAtTarget = !wasPlaying && Math.abs(priorPausedBeat - target) < 0.01;
  const resetBeat = alreadyAtTarget ? 0 : target;
  pushState({ playing: false, originBeat: resetBeat, originServerTimeMs: 0, freshStart: true });
}

function applyBpm(newBpm: number) {
  const clamped = Math.min(Math.max(Math.round(newBpm*10)/10, MIN_BPM), MAX_BPM);
  if (clamped === bpm) return;
  if (audioEngine?.isPlaying()) {
    // Explicitly zeroed, not omitted: publishPlaybackState is a merge write, so an omitted
    // field would keep whatever count-in the last fresh Play set, silently reattaching a
    // several-second count-in-then-delay to an ordinary BPM change.
    void publishPlayingAt(audioEngine.getCurrentBeat(), { bpm: clamped, countInBeats: 0, countInPulseBeats: 1 });
  } else {
    pushState({ bpm: clamped });
  }
}

/** Reads/clamps a custom BPM field and applies it. Ignores an empty field instead of coercing it
 *  to MIN_BPM, so clearing the field to retype doesn't briefly apply a wrong tempo. */
function applyBpmInput(input: HTMLInputElement) {
  if (!input.value.trim()) return;
  const n = Math.min(Math.max(parseFloat(input.value) || bpm, MIN_BPM), MAX_BPM);
  input.value = String(n);
  applyBpm(n);
}
document.addEventListener('change', (e) => {
  const target = e.target as HTMLElement;
  if (target.classList.contains('bpm-input')) applyBpmInput(target as HTMLInputElement);
});
document.addEventListener('input', (e) => {
  const target = e.target as HTMLInputElement;
  if (!target.classList?.contains('duck-range')) return;
  duckVolume = parseFloat(target.value);
  audioEngine?.setDuckedVolume(duckVolume);
  document.querySelectorAll<HTMLInputElement>('.duck-range').forEach((r) => r !== target && (r.value = target.value));
  document.querySelectorAll('.duck-value').forEach((o) => (o.textContent = `${Math.round(duckVolume * 100)}%`));
});
document.addEventListener('keydown', (e) => {
  const target = e.target as HTMLElement;
  if (e.key === 'Enter' && target.classList?.contains('bpm-input')) {
    e.preventDefault();
    applyBpmInput(target as HTMLInputElement);
    (target as HTMLInputElement).blur();
  }
});

function jumpToMeasure(n: number) {
  if (!currentScore) return;
  const measure = currentScore.measures.find((m) => m.number === n);
  if (measure) seekToBeat(measure.startBeat);
}

/** One bar back/forward from the bar under the playhead -- snapping to the bar start first when mid-bar going back. */
function stepMeasure(delta: number) {
  if (!currentScore) return;
  const measures = currentScore.measures;
  const beat = engineBeat();
  const idx = Math.max(0, measures.findIndex((m) => m === measureAtBeat(currentScore!, beat)));
  let targetIdx = idx + delta;
  if (delta < 0 && beat - measures[idx].startBeat > 0.25) targetIdx = idx;
  targetIdx = Math.min(Math.max(targetIdx, 0), measures.length - 1);
  seekToBeat(measures[targetIdx].startBeat);
}

// Press-and-hold acceleration for previous/next bar: a tap moves one bar, holding repeats and
// speeds up -- the phone substitute for typing a bar number.
const STEPPER_INITIAL_DELAY_MS = 400;
const STEPPER_MIN_INTERVAL_MS = 60;
const STEPPER_ACCELERATION = 0.75;
let stepperTimeoutId: number | null = null;
function stopHold() {
  if (stepperTimeoutId != null) {
    clearTimeout(stepperTimeoutId);
    stepperTimeoutId = null;
  }
}
document.addEventListener('pointerdown', (e) => {
  const btn = (e.target as HTMLElement).closest<HTMLElement>('[data-hold]');
  if (!btn || e.button > 0) return;
  const delta = Number(btn.dataset.hold);
  stepMeasure(delta);
  let intervalMs = STEPPER_INITIAL_DELAY_MS;
  const next = () => {
    stepperTimeoutId = window.setTimeout(() => {
      stepMeasure(delta);
      intervalMs = Math.max(STEPPER_MIN_INTERVAL_MS, intervalMs * STEPPER_ACCELERATION);
      next();
    }, intervalMs);
  };
  stopHold();
  next();
  const end = () => {
    stopHold();
    btn.removeEventListener('pointerup', end);
    btn.removeEventListener('pointerleave', end);
    btn.removeEventListener('pointercancel', end);
  };
  btn.addEventListener('pointerup', end);
  btn.addEventListener('pointerleave', end);
  btn.addEventListener('pointercancel', end);
});

function applyTranspose(delta: number) {
  if (!audioEngine) return;
  const newTranspose = Math.max(MIN_TRANSPOSE, Math.min(MAX_TRANSPOSE, transpose + delta));
  if (newTranspose === transpose) return;
  if (audioEngine.isPlaying()) {
    // See the BPM handler's comment: explicitly zeroed so a stale count-in never reattaches.
    void publishPlayingAt(audioEngine.getCurrentBeat(), { transpose: newTranspose, countInBeats: 0, countInPulseBeats: 1 });
  } else {
    pushState({ transpose: newTranspose });
  }
}

function applyZoom(factor: number) {
  if (!pianoRoll && !staffView) return;
  const zoom = (zoomOf[activeView] = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoomOf[activeView] * factor)));
  if (activeView === 'roll') pianoRoll?.setZoom(zoom);
  else staffView?.setZoom(zoom);
  zoomValueEl.textContent = `${Math.round(zoom * 100)}%`;
  clampViewOffset();
  renderNow();
}

/** Rehearsal marks straight from the source when it has any; otherwise whatever the user has
 *  manually marked for this song (see manualSections' own doc comment). */
function effectiveSections(): { label: string; beat: number }[] {
  return currentScore?.rehearsalMarks.length ? currentScore.rehearsalMarks : manualSections;
}

/** A boxed rehearsal letter that jumps to its section -- the same look as a printed score's marks. */
function sectionButton(label: string, index: number): HTMLButtonElement {
  return createSectionMark({label,index,title:sectionsEditable() ? `${t('jumpToSection', { label })} · ${t(isNarrow() ? 'sectionHoldHint' : 'sectionRightClickHint')}` : t('jumpToSection', { label }),ariaLabel:t('jumpToSection',{label})});
}

/** Hand-set marks can be removed; marks printed in the source file can't. */
function sectionsEditable(): boolean {
  return !(!currentSong?.imported || !editable()) && !currentScore?.rehearsalMarks.length;
}

/**
 * After adding or removing a hand-set mark: letters follow the order in the piece again (A, B, C
 * -- no gaps or doubles after removing one), the views update, and the marks are saved for the
 * song right away.
 */
function sectionsChanged() {
  manualSections.sort((a, b) => a.beat - b.beat);
  manualSections.forEach((s, i) => (s.label = i < 26 ? String.fromCharCode(65 + i) : `#${i + 1}`));
  renderSections();
  renderNow();
  const song = currentSong;
  if (!song?.imported || !editable()) return;
  const saved = manualSections.map((s) => ({ ...s }));
  song.savedConfig = { ...song.savedConfig, sections: saved, played: true };
  saveSongSections(song.id, saved).catch((err) => toast(t('saveDefaultsFailed', { msg: errorText(err) }), 'error'));
}

function removeSection(index: number) {
  const removed = manualSections.splice(index, 1)[0];
  if (!removed) return;
  sectionsChanged();
  toast(t('sectionRemoved', { label: removed.label }));
}

async function removeAllSections() {
  const ok = await libraryPrompt({ title: t('removeAllSectionsTitle'), body: t('removeAllSectionsBody'), confirmLabel: t('removeAllSections'), danger: true });
  if (!ok) return;
  manualSections = [];
  sectionsChanged();
}

/** Right-click or hold on a section letter: jump there, or remove it. */
function openSectionMenu(anchor: HTMLElement) {
  const index = Number(anchor.dataset.index);
  const section = effectiveSections()[index];
  if (!section) return;
  const items: MenuItem[] = [{ label: t('jumpToSection', { label: section.label }), icon: 'flag', onSelect: () => seekToBeat(section.beat) }];
  if (sectionsEditable()) {
    items.push({ label: t('removeSection', { label: section.label }), icon: 'trash', danger: true, onSelect: () => removeSection(index) });
    if (manualSections.length > 1) items.push({ label: t('removeAllSections'), icon: 'trash', danger: true, onSelect: () => void removeAllSections() });
  }
  openLibraryMenu(anchor, items, t('sections'));
}

/** Section letters in `container` open the section menu on right-click or a long press. */
function attachSectionMenu(container: HTMLElement) {
  let timer: number | null = null;
  let held = false;
  const markAt = (e: Event) => (e.target as HTMLElement).closest<HTMLElement>('.rmark[data-index]');
  const cancel = () => {
    if (timer != null) clearTimeout(timer);
    timer = null;
  };
  container.addEventListener('contextmenu', (e) => {
    const mark = markAt(e);
    if (!mark) return;
    e.preventDefault();
    cancel();
    openSectionMenu(mark);
  });
  container.addEventListener('pointerdown', (e) => {
    const mark = markAt(e);
    if (!mark || e.pointerType === 'mouse') return;
    held = false;
    cancel();
    timer = window.setTimeout(() => {
      timer = null;
      held = true;
      openSectionMenu(mark);
    }, 520);
  });
  for (const type of ['pointerup', 'pointercancel', 'pointerleave'] as const) container.addEventListener(type, cancel);
  // The click that ends a long press mustn't also jump.
  container.addEventListener(
    'click',
    (e) => {
      if (!held) return;
      held = false;
      e.stopPropagation();
      e.preventDefault();
    },
    true,
  );
}

/** Places the section letters over the whole-piece strip, and sets whether + (add) is offered. */
function renderSections() {
  const sections = effectiveSections();
  pianoRoll?.setSections(sections);
  staffView?.setSections(sections);
  renderScanMarks();
  const total = currentScore?.totalBeats || 1;
  sectionMarksEl.replaceChildren(
    ...sections.map((s, i) => {
      const b = sectionButton(s.label, i);
      const at = Math.max(0, Math.min(1, s.beat / total));
      b.style.left = `calc(var(--ds-space-content) + (100% - var(--ds-space-panel)) * ${at})`;
      // A mark that is a word ends before the next one (cut short with an ellipsis).
      const room = Math.max(0, Math.min(1, (sections[i + 1]?.beat ?? total) / total) - at);
      b.style.maxWidth = `max(var(--ds-space-action), calc((100% - var(--ds-space-panel)) * ${room} - var(--ds-space-tight)))`;
      return b;
    }),
  );
  // Hand-adding marks only makes sense when the source didn't already provide a complete set --
  // and only for a song this device can write a saved default back to.
  sectionAddBtn.hidden = (!currentSong?.imported || !editable()) || (currentScore?.rehearsalMarks.length ?? 0) > 0;
}

function openPlayerMenu(anchor: HTMLElement) {
  const items: MenuItem[] = [];
  if (currentSong?.imported && editable()) {
    items.push({ label: t('renameSong'), icon: 'pencil', onSelect: () => currentSong && void renameSong(currentSong) });
    const removed = currentSong.removedParts?.length ?? 0;
    if (removed) items.push({ label: t('restoreVoices', { n: removed }), icon: 'users', onSelect: () => void setRemovedParts([]) });
    if (sectionsEditable() && manualSections.length) items.push({ label: t('removeAllSections'), icon: 'flag', onSelect: () => void removeAllSections() });
    const marks = currentSong.scanMarks?.length ?? 0;
    if (marks) items.push({ label: t('scanMarksItem', { n: marks }), icon: 'help', onSelect: () => openScanMarksSheet(anchor) });
  }
  if (currentSong) items.push(...compareItems(currentSong));
  if (activeView === 'roll') items.push({ label: t('followMusic'), icon: 'fitHeight', checked: followPref, onSelect: () => setFollow(!followPref) });
  else items.push({ label: t('fitStaves'), icon: 'fitHeight', checked: staffHeight === 1, onSelect: toggleHeight });
  items.push(...fullscreenItems());
  // The sheet music as a PDF, from the file (not offered for MIDI imports: no notation in them).
  if (currentSong && currentSong.format !== 'score') items.push({ label: t('exportItem'), icon: 'file', onSelect: () => openExportSheet(anchor) });
  items.push({ label: t('settings'), icon: 'gear', onSelect: () => openSettingsMenu(anchor) });
  items.push({ label: t('accountArea'), icon: 'users', onSelect: () => { void openAccountArea(anchor); } });
  openLibraryMenu(anchor, items, t('menu'));
}

/** The player's settings, a menu of their own: swing, light and sound, paper, languages, the introduction. */
function openSettingsMenu(anchor: HTMLElement) {
  const items: MenuItem[] = [];
  // Swing or straight, for this song (not in 6/8 and the like, nor where the score prints it itself).
  // Imported scores require permission to edit.
  if (currentSong && currentScore && canSwing(currentScore) && !printsSwing(currentScore) && (currentSong.imported ? editable() : true)) {
    const on = swingChosen(currentSong);
    items.push({ label: t('swingItem'), icon: 'quarter', checked: on, onSelect: () => void setSwing(!on) });
  }
  items.push({label:t('outputLatency'),icon:'metronome',onSelect:()=>openOutputLatencySheet(anchor)}, { label: t('lightOffset'), icon: 'metronome', onSelect: () => openLightOffsetSheet(anchor) }, ...appearanceItems(), ...paperItems(anchor), ...singingItems(), ...languageItems(), ...introItems('player'));
  openLibraryMenu(anchor, items, t('settings'));
}

function saveDefaults() {
  if ((!currentSong?.imported || !editable())) return;
  saveSongConfig(currentSong.id, { transpose, bpm, sections: manualSections })
    .then(() => toast(t('savedDefaults')))
    .catch((err) => toast(t('saveDefaultsFailed', { msg: errorText(err) }), 'error'));
}

// One delegated click handler for every [data-action] control -- the laptop transport, the phone
// dock, sheets and popovers all share it, so duplicated controls can't drift apart.
document.addEventListener('click', (e) => {
  const target = e.target as HTMLElement;
  const voiceRowEl = target.closest<HTMLElement>('.voice-row');
  if (voiceRowEl) {
    const partId = voiceRowEl.dataset.part!;
    const mixBtn = target.closest<HTMLElement>('.mix-btn');
    if (mixBtn) toggleMix(partId, mixBtn.dataset.mix as PartMixState);
    else if (target.closest('.voice-more')) openVoiceMenu(target.closest<HTMLElement>('.voice-more')!, partId);
    else if (target.closest('.voice-name')) toggleTrueSolo(partId);
    return;
  }
  const chip = target.closest<HTMLElement>('.chip[data-part]');
  if (chip) {
    if (chipLongPressed) {
      chipLongPressed = false;
      return;
    }
    if (app.classList.contains('sing-along')) toggleHearing(chip.dataset.part!);
    else toggleTrueSolo(chip.dataset.part!);
    return;
  }
  const el = target.closest<HTMLElement>('[data-action]');
  if (!el) return;
  switch (el.dataset.action) {
    case 'save-defaults':
      saveDefaults();
      break;
    case 'play':
      togglePlay();
      break;
    case 'stop':
      stopPlayback();
      break;
    case 'loop':
      if (currentScore) pushState({ loopEnabled: !loopEnabled });
      break;
    case 'metronome':
      if (audioEngine) pushState({ metronomeOn: !metronomeOn });
      break;
    case 'start-tones':
      pushState({ startTonesOn: !startTonesOn });
      break;
    case 'voice-light':
      void toggleVoiceLight();
      break;
    case 'bpm-down':
      applyBpm(bpm - (bpm > 60 ? 5 : 2));
      break;
    case 'bpm-up':
      applyBpm(bpm + (bpm >= 60 ? 5 : 2));
      break;
    case 'bpm-preset':
      applyBpm(Number(el.dataset.bpm));
      break;
    case 'transpose-down':
      applyTranspose(-1);
      break;
    case 'transpose-up':
      applyTranspose(1);
      break;
    case 'follow':
      toggleHeight();
      break;
    case 'fullscreen':
      toggleFullscreen();
      break;
    case 'zoom-in':
      applyZoom(ZOOM_STEP);
      break;
    case 'zoom-out':
      applyZoom(1 / ZOOM_STEP);
      break;
    case 'view':
      setActiveView(el.dataset.view === 'staff' ? 'staff' : 'roll', true);
      break;
    case 'sound':
      if (el.dataset.sound === 'sung') void chooseSung();
      else wantSung(false);
      break;
    case 'mode':
      void requestModeSwitch(el.dataset.mode === 'ensemble' ? 'ensemble' : 'solo');
      break;
    case 'mix-reset':
      if (currentScore) {
        for (const p of currentScore.parts) setPartMixState(p.id, 'normal');
        applyMixToViews();
      }
      break;
    case 'open-mixer':
      openMixerSheet(el);
      break;
    case 'open-controls':
      openControlsSheet(el);
      break;
    case 'open-tempo': {
      const panel = createPanelPart('div','popover-body');
      panel.appendChild(tempoBlock());
      openPlayerPopover(el,panel,'center',t('tempo'));
      refreshBindings();
      break;
    }
    case 'goto': {
      const panel = createPanelPart('div','popover-body');
      panel.appendChild(gotoBlock());
      openPlayerPopover(el,panel,'start',t('goToBar'));
      break;
    }
    case 'section-jump': {
      const section = effectiveSections()[Number(el.dataset.index)];
      if (section) seekToBeat(section.beat);
      closeOverlay();
      break;
    }
    case 'section-add':
      if (currentSong?.imported && editable() && audioEngine) {
        manualSections.push({ label: '', beat: engineBeat() });
        sectionsChanged();
      }
      break;
  }
});
document.querySelector<HTMLButtonElement>('#player-menu-btn')!.addEventListener('click', (e) => openPlayerMenu(e.currentTarget as HTMLElement));
voiceListEl.addEventListener('dblclick', (e) => {
  const row = (e.target as HTMLElement).closest<HTMLElement>('.voice-row');
  if (row && (e.target as HTMLElement).closest('.voice-name')) void renameVoice(row.dataset.part!);
});
songTitleEl.addEventListener('dblclick', () => currentSong?.imported && editable() && void renameSong(currentSong));

// A focused button is pressed when the space bar comes up again: where the player took the key, that is off.
let spaceTaken = false;
window.addEventListener('keyup', (e) => {
  if (!spaceTaken || !(e.code === 'Space' || e.key === ' ')) return;
  spaceTaken = false;
  e.preventDefault();
});
window.addEventListener('keydown', (e) => {
  if (!app.classList.contains('mode-player') || !shouldHandlePlayerShortcut(e)) return;
  if (e.code === 'Space' || e.key === ' ') {
    e.preventDefault();
    spaceTaken = true;
    if (!e.repeat) togglePlay();
  } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault();
    stepMeasure(e.key === 'ArrowLeft' ? -1 : 1);
  } else if (e.key === 'l' || e.key === 'L') {
    if (currentScore) pushState({ loopEnabled: !loopEnabled });
  } else if (e.key === 'm' || e.key === 'M') {
    if (audioEngine) pushState({ metronomeOn: !metronomeOn });
  } else if (e.shiftKey && (e.key === 'f' || e.key === 'F')) {
    if (!e.repeat) toggleFullscreen();
  } else if ((e.key === 'f' || e.key === 'F') && !narrowQuery.matches) {
    toggleHeight();
    if (activeView === 'roll') toast(followPref ? t('followOn') : t('followOff'));
  }
});

// ---------------------------------------------------------------------------------------------
// Position, seeking, panning
// ---------------------------------------------------------------------------------------------

function engineBeat(): number {
  if (!audioEngine) return 0;
  return audioEngine.isPlaying() ? audioEngine.getCurrentBeat() : audioEngine.getPausedBeat();
}

function displayBeat(): number {
  return engineBeat() + viewOffsetBeats + glideResidual();
}

/** What is left of the current glide back to the playback position, in beats. */
function glideResidual(): number {
  if (!viewGlide) return 0;
  const t = (performance.now() - viewGlide.t0) / viewGlide.ms;
  if (t >= 1) {
    viewGlide = null;
    return 0;
  }
  const eased = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(2 - 2 * t, 3) / 2; // ease in and out
  return viewGlide.from * (1 - eased);
}

/**
 * Brings the view back to the playback position (a new start point, a bar or section jump) by
 * travelling there -- speeding up, then easing in -- so the reader can follow where it went.
 */
function recenterSmoothly() {
  const from = viewOffsetBeats + glideResidual();
  viewOffsetBeats = 0;
  const px = Math.abs(from) * (pianoRoll?.getPixelsPerBeat() ?? 40);
  if (px < 2 || reducedMotion.matches) {
    viewGlide = null;
    return;
  }
  viewGlide = { from, t0: performance.now(), ms: Math.min(1250, 480 + 26 * Math.sqrt(px)) };
  scheduleRender();
}

/** The reader takes over (pans, drags): the glide stops where it is. */
function settleGlide() {
  viewOffsetBeats += glideResidual();
  viewGlide = null;
}

function clampViewOffset() {
  if (!currentScore) return;
  const base = engineBeat();
  const display = base + viewOffsetBeats;
  const clamped = Math.max(-VIEW_EDGE_SLACK_BEATS, Math.min(currentScore.totalBeats + VIEW_EDGE_SLACK_BEATS, display));
  viewOffsetBeats = clamped - base;
}

function panByBeats(deltaBeats: number) {
  if (!pianoRoll) return;
  // Keep the view locked to the actual playback position while playing: panning it away is
  // exactly what put the playhead out of sync with the music. Still allowed while paused/stopped,
  // to browse the score.
  if (audioEngine?.isPlaying()) return;
  settleGlide();
  viewOffsetBeats += deltaBeats;
  clampViewOffset();
  scheduleRender();
}

/**
 * Sets where the next Play (or an already-playing transport) should be. The view then travels
 * there from wherever it is (see applyPlaybackState).
 */
function seekToBeat(beat: number) {
  if(syncEnabled()){if(sharedReady && sharedState)sharedSeeks.seek(Math.max(0,Math.min(currentScore?.totalBeats??0,beat)),sharedState);return;}
  if (!audioEngine || !currentScore) return;
  const clamped = Math.max(0, Math.min(currentScore.totalBeats, beat));
  // The voices still being sung: from here on first.
  const sung = playbackSound !== 'piano' ? currentSinging() : null;
  if (sung) singing.listen(sung.key, sung.timeline, tempoMapOf(playedScore!).steadyBeat(clamped));
  if (audioEngine.isPlaying()) {
    // See the BPM handler's comment: explicitly zeroed so a stale count-in never reattaches.
    void publishPlayingAt(clamped, { countInBeats: 0, countInPulseBeats: 1 });
  } else {
    pushState({ playing: false, originBeat: clamped, originServerTimeMs: 0, freshStart: true });
  }
  // The view travels to the new position once playback is actually there (applyPlaybackState);
  // the position may change a moment later (a synced start), so nothing moves here yet.
  renderNow();
}

function clearLoopRegion() {
  if (!loopRegion) return;
  if(syncEnabled()){if(sharedState)for(const command of clearLoopCommands(sharedState))sendShared(command);}
  else pushState({ loopRegion: null });
}

function finalizeLoopSelection(beatA: number, beatB: number) {
  if (!currentScore) return;
  const start = Math.max(0, Math.min(beatA, beatB));
  const end = Math.min(currentScore.totalBeats, Math.max(beatA, beatB));
  if (end - start < MIN_LOOP_BEATS) {
    pushState({ loopRegion: null });
  } else {
    pushState({ loopRegion: { start, end }, loopEnabled: true });
  }
}

/**
 * Coalesces render requests to at most one per animation frame. Wheel/trackpad events and
 * pointermove can fire far faster than the display refreshes (100+/sec during a fast swipe);
 * rendering synchronously per event does far more repaint work than can ever be shown.
 */
function scheduleRender() {
  if (renderPending) return;
  renderPending = true;
  requestAnimationFrame(() => {
    renderPending = false;
    renderNow();
  });
}

canvas.addEventListener(
  'wheel',
  (e) => {
    if (!pianoRoll) return;
    e.preventDefault();
    if (e.altKey || e.metaKey) {
      // Alt or Cmd + wheel (or + trackpad pinch): the rows' height, by hand, around the pointer.
      // Takes over from follow-the-music, keeping its current framing as the starting point.
      const delta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
      zoomRowsByHand(Math.exp(-delta * (e.ctrlKey ? 0.01 : 0.0015)), e.clientY - canvas.getBoundingClientRect().top);
    } else if (e.ctrlKey) {
      // Trackpad pinch arrives as ctrl+wheel.
      applyZoom(Math.exp(-e.deltaY * 0.01));
    } else if (e.shiftKey) {
      panByBeats(e.deltaY / pianoRoll.getPixelsPerBeat());
    } else if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      // Trackpad gestures are rarely perfectly axis-aligned; picking whichever delta actually
      // dominates keeps an intended vertical scroll from bleeding horizontal pan into the view.
      panByBeats(e.deltaX / pianoRoll.getPixelsPerBeat());
    } else if (e.deltaY !== 0) {
      pianoRoll.scrollByPixels(e.deltaY);
      scheduleRender();
    }
  },
  { passive: false },
);

/**
 * Two-finger pinch-to-zoom, shared by both canvases. Tracks every currently-down pointer by id;
 * once exactly two are down, each move reports the ratio of the new inter-finger distance to the
 * previous move's (incremental, since applyZoom() expects a per-call multiplicative factor).
 */
class PinchZoomTracker {
  private points = new Map<number, { x: number; y: number }>();
  private lastDist: number | null = null;
  /** How the two fingers lay when the pinch began: side by side ('x') or one above the other ('y'). */
  axis: 'x' | 'y' = 'x';

  /** The fingers' midpoint, vertically (client px). */
  get midY(): number {
    const pts = Array.from(this.points.values());
    return pts.reduce((a, p) => a + p.y, 0) / Math.max(1, pts.length);
  }

  get activeCount(): number {
    return this.points.size;
  }

  private currentDist(): number | null {
    const pts = Array.from(this.points.values());
    return pts.length === 2 ? Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) : null;
  }

  onPointerDown(e: PointerEvent) {
    this.points.set(e.pointerId, { x: e.clientX, y: e.clientY });
    this.lastDist = this.currentDist();
    if (this.points.size === 2) {
      const [a, b] = Array.from(this.points.values());
      this.axis = Math.abs(a.y - b.y) > Math.abs(a.x - b.x) ? 'y' : 'x';
    }
  }

  /** Returns a zoom ratio to apply once two fingers are down, else null (nothing to do). */
  onPointerMove(e: PointerEvent): number | null {
    if (!this.points.has(e.pointerId)) return null;
    this.points.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const dist = this.currentDist();
    if (dist == null) return null;
    const ratio = this.lastDist ? dist / this.lastDist : 1;
    this.lastDist = dist;
    return ratio;
  }

  onPointerUp(e: PointerEvent) {
    this.points.delete(e.pointerId);
    this.lastDist = this.currentDist();
  }
}

let dragPointerId: number | null = null;
let dragStartX = 0;
let dragStartY = 0;
let dragLastX = 0;
let dragLastY = 0;
let dragMoved = false;
let dragAxis: 'x' | 'y' | null = null;
let loopSelectStartBeat: number | null = null;

function clientXToBeat(clientX: number): number {
  return pianoRoll!.xToBeat(clientX - canvasLeft, displayBeat());
}

const rollPinch = new PinchZoomTracker();

/** The finger on the keyboard at the roll's edge, and the key it holds down. */
let keysPointerId: number | null = null;
let keyHeld: number | null = null;
function holdKey(midi: number | null) {
  if (midi === keyHeld) return;
  keyHeld = midi;
  pianoRoll?.pressKey(midi);
  if (midi != null) audioEngine?.previewNote(midi);
  scheduleRender();
}

canvas.addEventListener('pointerdown', (e) => {
  if (!pianoRoll || !currentScore) return;
  rollPinch.onPointerDown(e);
  if (rollPinch.activeCount >= 2) {
    // A second finger just came down mid-drag -- abandon whatever single-pointer gesture (pan,
    // scroll, or a ruler loop-selection) was in progress and hand off to the pinch instead.
    dragPointerId = null;
    keysPointerId = null;
    holdKey(null);
    loopSelectStartBeat = null;
    canvas.classList.remove('dragging');
    return;
  }
  updateCanvasRect();
  // The keyboard is played, as one would: at once, and sliding on to the next key.
  const key = pianoRoll.keyAt(e.clientX - canvasLeft, e.clientY - canvasTop);
  if (key != null) {
    keysPointerId = e.pointerId;
    canvas.setPointerCapture(e.pointerId);
    holdKey(key);
    return;
  }
  dragPointerId = e.pointerId;
  dragStartX = e.clientX;
  dragStartY = e.clientY;
  dragLastX = e.clientX;
  dragLastY = e.clientY;
  dragMoved = false;
  dragAxis = null;
  canvas.setPointerCapture(e.pointerId);

  // The ruler strip at the top of the roll is the only place that sets the playback start point
  // or a loop region -- everywhere else, clicking/scrolling can't accidentally jump playback.
  if (e.clientY - canvasTop < RULER_HEIGHT_PX) {
    loopSelectStartBeat = clientXToBeat(e.clientX);
  } else {
    loopSelectStartBeat = null;
    canvas.classList.add('dragging');
  }
});
canvas.addEventListener('pointermove', (e) => {
  const pinchRatio = rollPinch.onPointerMove(e);
  if (pinchRatio != null) {
    // Fingers one above the other set the rows' height; side by side, the time scale.
    if (rollPinch.axis === 'y') zoomRowsByHand(pinchRatio, rollPinch.midY - canvasTop);
    else applyZoom(pinchRatio);
    return;
  }
  if (keysPointerId === e.pointerId && pianoRoll) {
    holdKey(pianoRoll.keyAt(e.clientX - canvasLeft, e.clientY - canvasTop));
    return;
  }
  if (dragPointerId !== e.pointerId || !pianoRoll) return;
  const totalDx = e.clientX - dragStartX;
  const totalDy = e.clientY - dragStartY;
  if (Math.hypot(totalDx, totalDy) > CLICK_DRAG_THRESHOLD_PX) dragMoved = true;

  if (loopSelectStartBeat != null) {
    const endBeat = clientXToBeat(e.clientX);
    pianoRoll.setLoopRegion({ start: Math.min(loopSelectStartBeat, endBeat), end: Math.max(loopSelectStartBeat, endBeat) });
    scheduleRender();
  } else {
    // Lock to whichever axis the drag committed to early on: real pointer movement is rarely
    // perfectly straight, and applying both axes' deltas on every move let a drag meant as
    // vertical-only bleed a little horizontal pan into the view (and vice versa).
    if (dragAxis === null && dragMoved) dragAxis = Math.abs(totalDx) > Math.abs(totalDy) ? 'x' : 'y';
    const dx = e.clientX - dragLastX;
    const dy = e.clientY - dragLastY;
    if (dragAxis !== 'y') panByBeats(-dx / pianoRoll.getPixelsPerBeat());
    if (dragAxis !== 'x') pianoRoll.scrollByPixels(-dy);
    scheduleRender();
  }
  dragLastX = e.clientX;
  dragLastY = e.clientY;
});
function endDrag(e: PointerEvent) {
  rollPinch.onPointerUp(e);
  if (keysPointerId === e.pointerId) {
    keysPointerId = null;
    holdKey(null);
  }
  if (dragPointerId !== e.pointerId) return;
  dragPointerId = null;
  canvas.classList.remove('dragging');

  if (loopSelectStartBeat != null) {
    if (dragMoved) {
      finalizeLoopSelection(loopSelectStartBeat, clientXToBeat(e.clientX));
    } else {
      // A tap (not a drag) in the ruler sets the start point, snapped to the containing
      // measure's start ("grid locking") so a slightly-off tap lands exactly on a bar line.
      const snapped = currentScore ? (measureAtBeat(currentScore, loopSelectStartBeat)?.startBeat ?? loopSelectStartBeat) : loopSelectStartBeat;
      clearLoopRegion();
      seekToBeat(snapped);
    }
    loopSelectStartBeat = null;
  } else if (!dragMoved && currentScore && pianoRoll) {
    // A tap in the note area (not the ruler) only previews whatever note is under it -- it never
    // moves playback, so casual clicks or short scrolls while playing can't jump the position.
    const hit = pianoRoll.hitTestNote(e.clientX - canvasLeft, e.clientY - canvasTop, displayBeat());
    if (previewNoteTimeout != null) {
      clearTimeout(previewNoteTimeout);
      previewNoteTimeout = null;
    }
    if (hit) {
      audioEngine?.previewNote(hit.midi);
      pianoRoll.setPreviewNote({ startBeat: hit.startBeat, midi: hit.midi });
      // The label is only shown briefly, while the tone plays.
      previewNoteTimeout = window.setTimeout(() => {
        previewNoteTimeout = null;
        pianoRoll?.setPreviewNote(null);
        renderNow();
      }, PREVIEW_NOTE_LABEL_MS);
    } else {
      pianoRoll.setPreviewNote(null);
    }
    // Nothing else forces a redraw while paused -- without this the label would never appear.
    renderNow();
  }
}
canvas.addEventListener('pointerup', endDrag);
canvas.addEventListener('pointercancel', (e) => {
  rollPinch.onPointerUp(e);
  dragPointerId = null;
  keysPointerId = null;
  holdKey(null);
  loopSelectStartBeat = null;
  canvas.classList.remove('dragging');
});

// Whole-piece strip: click jumps (to the bar start); a mouse drag marks a loop; a touch drag
// scrubs through the piece and commits the position on release.
let overviewPointer: { id: number; startX: number; moved: boolean; touch: boolean } | null = null;
function overviewBeat(clientX: number): number {
  const rect = overviewCanvas.getBoundingClientRect();
  return overview ? overview.xToBeat(clientX - rect.left) : 0;
}
overviewCanvas.addEventListener('pointerdown', (e) => {
  if (!overview || !currentScore) return;
  overviewPointer = { id: e.pointerId, startX: e.clientX, moved: false, touch: e.pointerType !== 'mouse' };
  overviewCanvas.setPointerCapture(e.pointerId);
});
overviewCanvas.addEventListener('pointermove', (e) => {
  if (!overviewPointer || overviewPointer.id !== e.pointerId || !overview || !currentScore) return;
  if (Math.abs(e.clientX - overviewPointer.startX) > CLICK_DRAG_THRESHOLD_PX) overviewPointer.moved = true;
  if (!overviewPointer.moved) return;
  if (overviewPointer.touch) {
    if (audioEngine?.isPlaying()) return;
    viewGlide = null;
    viewOffsetBeats = overviewBeat(e.clientX) - engineBeat();
    clampViewOffset();
    scheduleRender();
  } else {
    const a = overviewBeat(overviewPointer.startX);
    const b = overviewBeat(e.clientX);
    const region = { start: Math.min(a, b), end: Math.max(a, b) };
    pianoRoll?.setLoopRegion(region);
    overview.setLoopRegion(region);
    scheduleRender();
  }
});
overviewCanvas.addEventListener('pointerup', (e) => {
  if (!overviewPointer || overviewPointer.id !== e.pointerId || !currentScore) return;
  const p = overviewPointer;
  overviewPointer = null;
  const beat = overviewBeat(e.clientX);
  if (p.moved && !p.touch) {
    finalizeLoopSelection(overviewBeat(p.startX), beat);
    return;
  }
  const snapped = measureAtBeat(currentScore, beat)?.startBeat ?? beat;
  if (!p.moved) clearLoopRegion();
  seekToBeat(snapped);
});
overviewCanvas.addEventListener('pointercancel', () => {
  overviewPointer = null;
  pianoRoll?.setLoopRegion(loopRegion);
  overview?.setLoopRegion(loopRegion);
});

// ---------------------------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------------------------

const boundTexts = new Map<string, string>();
/** Fills freshly created [data-bind] elements with their current text (setBound skips unchanged text). */
function fillBindings(root: ParentNode) {
  root.querySelectorAll<HTMLElement>('[data-bind]').forEach((el) => {
    const text = boundTexts.get(el.dataset.bind!);
    if (text != null) el.textContent = text;
  });
}
function setBound(bind: string, text: string) {
  // During playback this runs every animation frame; writing textContent unconditionally forces a
  // style/layout invalidation even when the string hasn't changed (most frames).
  if (boundTexts.get(bind) === text) return;
  boundTexts.set(bind, text);
  document.querySelectorAll(`[data-bind="${bind}"]`).forEach((el) => (el.textContent = text));
}

function updatePositionDisplay(beat: number) {
  if (!currentScore) return;
  if (audioEngine?.isCountingIn()) {
    setBound('pos-bar', audioEngine.isPlayingStartTones() ? t('startTonesPlaying') : t('countIn'));
    setBound('pos-beat', '');
    setBound('pos-beat-short', '');
    return;
  }
  const measure = measureAtBeat(currentScore, beat);
  if (!measure) return;
  const pulseBeats = 4 / measure.beatType;
  const beatInMeasure = Math.min(Math.floor((beat - measure.startBeat) / pulseBeats) + 1, measure.beats);
  setBound('pos-bar', t('bar', { n: measure.number }));
  setBound('pos-beat', t('beat', { b: beatInMeasure, n: measure.beats }));
  setBound('pos-beat-short', `· ${beatInMeasure}/${measure.beats}`);
}

/** Lights the dot next to each voice that is singing at the playhead. */
let litParts = '';
function updateVoiceLights(beat: number) {
  const lit: string[] = [];
  for (const [partId, notes] of notesByPart) {
    let lo = 0;
    let hi = notes.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (notes[mid].startBeat <= beat) lo = mid + 1;
      else hi = mid;
    }
    // Notes within a part rarely overlap; checking a few before the insertion point covers chords.
    for (let i = lo - 1; i >= Math.max(0, lo - 4); i--) {
      if (notes[i].startBeat + notes[i].durationBeats > beat) {
        lit.push(partId);
        break;
      }
    }
  }
  const key = lit.join('|');
  if (key === litParts) return;
  litParts = key;
  document.querySelectorAll<HTMLElement>('.light[data-part]').forEach((el) => el.classList.toggle('on', lit.includes(el.dataset.part!)));
}

/** Renders only whichever view is currently visible -- the hidden one costs nothing per frame. */
function renderActiveView(displayBeatValue: number, playheadBeatValue: number, moving = false, playing = false) {
  if (voiceLight?.active) updateVoiceTarget();
  if (viewChange.active && viewChange.frame(displayBeatValue, playheadBeatValue, moving, playing, currentPartColor!)) {
    if (rafId == null) scheduleRender();
  } else if (activeView === 'staff') staffView?.render(displayBeatValue, playheadBeatValue, moving, playing);
  else {
    pianoRoll?.render(displayBeatValue, playheadBeatValue, moving, playing);
    // A follow-the-music glide keeps going while paused (e.g. after switching a voice off).
    if (pianoRoll?.isAnimating() && rafId == null) scheduleRender();
  }
  overview?.render(playheadBeatValue);
  updateVoiceLights(playheadBeatValue);
}

/**
 * The voice the singer sings, as the mix says it: the one voice soloed; else the one voice left
 * audible ("only this voice"); else the one voice muted (sung oneself, the rest accompanying). With
 * none of these the light is neutral and nothing is judged.
 */
function sungPart(): string | null {
  const parts = currentScore?.parts ?? [];
  const state = (id: string) => partMix.get(id) ?? 'normal';
  const solo = parts.filter((p) => state(p.id) === 'solo');
  if (solo.length === 1) return solo[0].id;
  const heard = parts.filter((p) => state(p.id) !== 'muted');
  if (heard.length === 1 && parts.length > 1) return heard[0].id;
  const muted = parts.filter((p) => state(p.id) === 'muted');
  if (muted.length === 1) return muted[0].id;
  return null;
}

function updateVoiceTarget() {
  if (!voiceLight || !pianoRoll) return;
  const part = sungPart();
  voiceLight.setTarget(part ? pianoRoll.partNotes(part) : [], transpose, part ? currentPartColor?.(part) ?? null : null);
}

function syncVoiceLightButton() {
  const on = !!voiceLight?.active;
  document.querySelectorAll<HTMLElement>('[data-action=voice-light]').forEach((el) => {
    if (el.getAttribute('role') === 'switch') updateSwitch(el, { variant: 'player-preference', label: t('voiceLight'), checked: on });
    else {
      el.hidden = sessionMode !== 'solo';
      updateButton(el as HTMLButtonElement, { pressed: on });
    }
  });
  document.querySelectorAll<HTMLElement>('[data-voice-light]').forEach((el) => (el.hidden = sessionMode !== 'solo'));
}

/** Switches the voice light on (the microphone, or a recording standing in for it) or off. */
async function toggleVoiceLight(source?: VoiceSource) {
  if (sessionMode !== 'solo' || !audioEngine) return;
  const engine = audioEngine;
  voiceLight ??= new VoiceLight({
    context: () => engine.context,
    beatAt: (time) => audioEngine?.beatAtContextTime(time) ?? null,
    timeAt: (beat) => audioEngine?.contextTimeAtBeat(beat) ?? null,
    secPerBeat: () => audioEngine?.secondsPerBeat ?? 0.6,
    outputDelay: () => audioEngine?.outputDelay() ?? 0,
    // While the music plays the render loop draws every frame anyway; standing still, a new reading asks for one.
    changed: () => { if (rafId == null) scheduleRender(); },
  });
  pianoRoll?.setVoiceLight(voiceLight);
  if (voiceLight.active && !source) {
    voiceLight.stop();
    syncVoiceLightButton();
    return;
  }
  unlockAudio();
  try {
    await voiceLight.start(source ?? { kind: 'microphone' });
    updateVoiceTarget();
    if (audioEngine?.isPlaying()) voiceLight.playbackStarted(audioEngine.getCurrentBeat());
    if (!source) toast(activeView === 'staff' ? t('voiceLightRollOnly') : t('voiceLightHeadphones'));
  } catch {
    toast(t('voiceLightNoMic'));
  }
  syncVoiceLightButton();
}

function renderNow() {
  if (!pianoRoll || !audioEngine) return;
  const beat = displayBeat();
  renderActiveView(beat, engineBeat(), !!viewGlide && evenMotion);
  updatePositionDisplay(beat);
  if (viewGlide && rafId == null) scheduleRender();
}

// Scheduling top-up (audioEngine.tick()) and the loop/end-of-piece boundary check run on their
// own setInterval tick, separate from the purely-visual rAF loop below: browsers throttle rAF to
// near-zero (or stop it) once the tab/screen is backgrounded, which used to silence playback a few
// seconds after switching away. setInterval keeps firing (throttled to about once a second, well
// within LOOKAHEAD_REFILL_SEC's margin) while hidden.
const AUDIO_TICK_INTERVAL_MS = 200;
let audioTickIntervalId: number | null = null;

function audioTick() {
  if (!audioEngine || !currentScore) return;
  audioEngine.tick();
  if(syncEnabled())return;
  const beat = audioEngine.getCurrentBeat();
  // A loop region, once marked, bounds playback; the Loop button decides whether hitting that
  // bound (or the end of the piece, when no region is marked) wraps around or stops there.
  const boundary = loopRegion ? loopRegion.end : currentScore.totalBeats;
  if (beat < boundary) return;

  if (loopEnabled) {
    audioEngine.play(loopRegion ? loopRegion.start : 0, bpm, transpose);
    voiceLight?.playbackStarted(loopRegion ? loopRegion.start : 0);
    return;
  }

  const resetBeat = loopRegion ? loopRegion.start : 0;
  viewOffsetBeats += beat - resetBeat;
  audioEngine.stop();
  voiceLight?.playbackStopped();
  audioEngine.setPausedBeat(resetBeat);
  recenterSmoothly();
  syncPlayButtons(false);
  stopRenderLoop();
  renderNow();
}
let heldUpSince = 0;
window.setInterval(updateSoundPrompt, 1000);

// Browsers let sound start only in answer to a touch, click or key: any of them lets it (and a
// device that follows a rehearsal untouched gets a button for it, below).
for (const type of ['pointerdown', 'pointerup', 'touchend', 'click', 'keydown']) document.addEventListener(type, unlockAudio, { capture: true, passive: true });

/** "Tap for sound": shown while the music plays here but the browser holds its sound up. */
function updateSoundPrompt() {
  const held = !!audioEngine?.isHeldUp() || (syncEnabled() && (sharedState?.status==='playing' || sharedState?.status==='countingIn') && audioEngine?.context.state==='suspended');
  heldUpSince = held ? heldUpSince || performance.now() : 0;
  let el = document.getElementById('sound-prompt');
  const show = held && performance.now() - heldUpSince > 700;
  if (!show) {
    el?.classList.remove('show');
    return;
  }
  if (!el) {
    const button = createButton({text:'',variant:'sound-prompt',attrs:{id:'sound-prompt'}});
    button.innerHTML = `${icon('play')}<span></span>`;
    button.addEventListener('click', () => {
      unlockAudio();
      if(syncEnabled())void playerSession?.resume().then(()=>scheduleSharedAudio());
      button.classList.remove('show');
    });
    document.body.appendChild(button);
    el = button;
  }
  el.querySelector('span')!.textContent = syncEnabled() ? t('syncListen') : t('tapForSound');
  el.classList.add('show');
}
onAudioStateChange(()=>{
 updateSoundPrompt();
 if(syncEnabled() && audioEngine?.context.state==='running')scheduleSharedAudio();
});

function startAudioTick() {
  if (audioTickIntervalId == null) audioTickIntervalId = window.setInterval(audioTick, AUDIO_TICK_INTERVAL_MS);
}
function stopAudioTick() {
  if (audioTickIntervalId != null) {
    clearInterval(audioTickIntervalId);
    audioTickIntervalId = null;
  }
}

// Development only: the shown position and render time of each frame, for measuring smoothness.
const frameLog: { t: number; beat: number; ms: number; heard: number; scale?: number; rebuilds?: number }[] | null = import.meta.env.DEV ? [] : null;
if (frameLog) (window as unknown as { __frames: typeof frameLog }).__frames = frameLog;
// Development only: repaint the roll's buffers in one piece (to compare with the sliced painting).
if (import.meta.env.DEV) (window as unknown as { __repaintRoll: () => void }).__repaintRoll = () => {
  (pianoRoll as unknown as { invalidateBuffers(): void } | null)?.invalidateBuffers();
  renderNow();
};
// A frame-rate probe for finding out what a device really shows (?fps=1 in the address, also before
// signing in; for this tab, until ?fps=0): frames per second, how long drawing a frame takes, how many frames came late -- and over the
// last ten seconds the longest wait for a frame, the furthest the picture jumped off its even course
// (its clock), the range of the delay the sound output reports, and how many of the late frames came
// right after music was painted ahead.
function fpsAsked(): boolean {
  const asked = new URLSearchParams(location.search).get('fps');
  try {
    if (asked === '0') sessionStorage.removeItem('lightscore-fps');
    else if (asked !== null) sessionStorage.setItem('lightscore-fps', '1');
    return sessionStorage.getItem('lightscore-fps') !== null;
  } catch {
    return asked !== null && asked !== '0';
  }
}
const fpsProbe = fpsAsked()
  ? (() => {
      const el = createPanelPart('div','fps-probe');
      document.body.appendChild(el);
      el.textContent = 'Messanzeige: jetzt etwas abspielen';
      const stamps: number[] = [];
      const draws: number[] = [];
      let shownAt = 0;
      let last: { ms: number; beat: number } | null = null;
      const moves: { ms: number; gap: number; jump: number; delay: number; painted: boolean }[] = [];
      let work = '';
      let sincePainting = 9; // frames
      return (frameMs: number, drawMs: number, beat: number) => {
        const gap = last ? frameMs - last.ms : 0;
        const moved = last ? (beat - last.beat) * (audioEngine?.secondsPerBeat ?? 60 / bpm) * 1000 : 0;
        const roll = activeView === 'roll' ? pianoRoll?.debugInfo() : null;
        const now = roll ? `${roll.rebuilds} ${roll.swaps} ${roll.next}` : `${staffView?.debugInfo().slices}`;
        sincePainting = now === work ? sincePainting + 1 : 0;
        work = now;
        // (A pause, a seek or the count-in is not a jump.)
        if (last && gap > 0 && gap < 1000 && moved !== 0 && Math.abs(moved) < 1000) moves.push({ ms: frameMs, gap, jump: Math.abs(moved - gap), delay: (audioEngine?.outputDelay() ?? 0) * 1000, painted: sincePainting <= 2 });
        last = { ms: frameMs, beat };
        while (moves.length && moves[0].ms < frameMs - 10_000) moves.shift();
        stamps.push(frameMs);
        draws.push(drawMs);
        while (stamps.length && stamps[0] < frameMs - 2000) {
          stamps.shift();
          draws.shift();
        }
        if (frameMs - shownAt < 500 || stamps.length < 3) return;
        shownAt = frameMs;
        const gaps = stamps.slice(1).map((t, i) => t - stamps[i]);
        const sorted = [...gaps].sort((a, b) => a - b);
        const typical = sorted[sorted.length >> 1];
        const late = gaps.filter((g) => g > typical * 1.5).length;
        const fps = (gaps.length / (stamps[stamps.length - 1] - stamps[0])) * 1000;
        const avgDraw = draws.reduce((a, b) => a + b, 0) / draws.length;
        el.textContent = `${fps.toFixed(0)} Bilder/s · Abstand ${typical.toFixed(1)} ms · zu spät ${late} in 2 s · Zeichnen ⌀ ${avgDraw.toFixed(1)} ms, max ${Math.max(...draws).toFixed(1)} ms · ${window.devicePixelRatio}×`;
        if (moves.length) {
          const most = (k: 'gap' | 'jump' | 'delay') => Math.max(...moves.map((m) => m[k])).toFixed(0);
          const lateOnes = moves.filter((m) => m.gap > typical * 1.5);
          el.textContent += ` · 10 s: zu spät ${lateOnes.length}, davon beim Vorausmalen ${lateOnes.filter((m) => m.painted).length} (gemalt bei ${moves.filter((m) => m.painted).length} von ${moves.length} Bildern), längste Pause ${most('gap')} ms, größter Sprung ${most('jump')} ms, Tonverzögerung ${Math.min(...moves.map((m) => m.delay)).toFixed(0)}–${most('delay')} ms · ${activeView === 'roll' ? 'Pianoroll' : 'Noten'}, ${playbackSound}, fein ${evenMotion ? 'an' : 'aus'}`;
        }
      };
    })()
  : null;

// A hint when an energy saver caps the frames at 30 a second (powerHint.ts).
const powerHint = createPowerHint();

// Moving music is shown between device pixels (PianoRoll.musicX), which a device drawing without its
// graphics chip pays for. One that can't keep up frames goes without from then on: its steps are
// large anyway, and it needs the time. (For good: without it, it might just seem fast enough again.)
let evenMotion = true;
let frameGap = 16; // ms between frames, smoothed
let lastFrameMs = 0;
const TOO_SLOW_GAP_MS = 25;
function keepsUp(frameMs: number): boolean {
  const gap = frameMs - lastFrameMs;
  lastFrameMs = frameMs;
  if (gap > 0 && gap < 500) frameGap += (Math.min(gap, 60) - frameGap) * 0.05; // (longer: a pause between two plays)
  if (frameGap > TOO_SLOW_GAP_MS) evenMotion = false;
  return evenMotion;
}

let frameLag = 0; // ms from a frame's timestamp to its drawing, smoothed
function renderLoop(frameMs: number) {
  if (!audioEngine || !pianoRoll || !currentScore || !audioEngine.isPlaying()) {
    rafId = null; // stopped (e.g. by audioTick's own boundary check) since this frame was requested
    return;
  }
  // The position for this frame, on an even clock (see AudioEngine.visualBeat): the picture moves
  // the same distance every frame. Taken at the frame's own time plus the usual delay before it is
  // drawn (smoothed slowly: one late frame must not shift the picture): on a slow device that
  // delay is long, and the picture would trail the sound.
  frameLag += (Math.min(100, Math.max(0, performance.now() - frameMs)) - frameLag) * 0.02;
  const beat = audioEngine.visualBeat(frameMs + frameLag);
  const shown = beat + viewOffsetBeats + glideResidual();
  const t0 = performance.now();
  renderActiveView(shown, beat, keepsUp(frameMs), true);
  updatePositionDisplay(shown);
  const drawMs = performance.now() - t0;
  fpsProbe?.(frameMs, drawMs, beat);
  powerHint(frameMs, drawMs);
  if (import.meta.env.DEV) frameLog?.push({ t: t0, beat: shown, ms: performance.now() - t0, heard: audioEngine.getCurrentBeat() + viewOffsetBeats + glideResidual(), ...(pianoRoll?.debugInfo() ?? {}) });
  rafId = requestAnimationFrame(renderLoop);
}
function startRenderLoop() {
  pianoRoll?.resumeAutoFit();
  startAudioTick();
  if (rafId == null) rafId = requestAnimationFrame(renderLoop);
}
function stopRenderLoop() {
  stopAudioTick();
  if (rafId != null) {
    cancelAnimationFrame(rafId);
    rafId = null;
  }
}

function resizeCanvasMetrics() {
  pianoRoll?.resize();
  staffView?.resize();
  overview?.resize();
  updateCanvasRect();
}
function resizeCanvases() {
  resizeCanvasMetrics();
  renderNow();
}

window.addEventListener('resize', () => {
  resizeCanvases();
  drawMarks();
});

// The paper design's paper (paper.ts): on the CSS surfaces from the start; another one chosen on
// this device is painted everywhere at once.
initPaper();
initPrintMaterial();
subscribeRendererTheme({ score: () => currentScore, repaint: repaintForTheme, resize: resizeCanvasMetrics });
window.addEventListener('paperchange', () => {
  pianoRoll?.repaint();
  renderNow();
});

// Mobile browsers can change the canvas's laid-out size (address bar show/hide, dynamic toolbar,
// app-switcher return) without firing a window 'resize' event -- ResizeObserver watches the
// canvases' own boxes directly, so it catches every case.
// In device pixels where the browser reports them, so each canvas's backing store matches the
// screen exactly (pixels.ts) -- this also catches a change of the page's zoom.
const canvasResizeObserver = new ResizeObserver((entries) => {
  notePixelSizes(entries);
  resizeCanvases();
});
for (const c of [canvas, staffCanvas, overviewCanvas]) observePixelSize(canvasResizeObserver, c);

/** `going`: from the view shown now, before one's eyes (viewChange.ts); pressed again meanwhile, it is there at once. */
function setActiveView(view: 'roll' | 'staff', going = false) {
  const change = going && view !== activeView && !viewChange.active && !reducedMotion.matches && !!pianoRoll && !!staffView;
  viewChange.stop();
  activeView = view;
  zoomValueEl.textContent = `${Math.round(zoomOf[view] * 100)}%`;
  syncHeightButton();
  canvas.hidden = activeView !== 'roll';
  staffCanvas.hidden = activeView !== 'staff';
  document.querySelectorAll<HTMLButtonElement>('#view-seg [data-view]').forEach((b) => updateButton(b,{pressed:b.dataset.view===view}));
  if (change) viewChange.start(view, pianoRoll!, staffView!);
  // The just-shown canvas may not have had a correct backing-store size while hidden (hidden
  // elements report a zero layout box), so resize before rendering into it.
  resizeCanvases();
}

staffCanvas.addEventListener(
  'wheel',
  (e) => {
    if (!staffView) return;
    e.preventDefault();
    if (e.altKey || e.metaKey) {
      // As on the roll: the height by hand, around the pointer.
      const delta = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
      setStaffHeight(staffHeight * Math.exp(-delta * (e.ctrlKey ? 0.01 : 0.0015)), e.clientY - staffCanvas.getBoundingClientRect().top);
    } else if (e.ctrlKey) {
      applyZoom(Math.exp(-e.deltaY * 0.01));
    } else if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      panByBeats((e.shiftKey ? e.deltaY : e.deltaX) / staffView.getPixelsPerBeat());
    } else if (e.deltaY !== 0) {
      staffView.scrollByPixels(e.deltaY);
      scheduleRender();
    }
  },
  { passive: false },
);

// Grid-lock click-to-seek in the staff view's own ruler strip, mirroring the piano roll's ruler
// tap. A plain click suffices there (no drag/loop-region support in this ruler, by design).
staffCanvas.addEventListener('click', (e) => {
  if (!staffView || !currentScore) return;
  const rect = staffCanvas.getBoundingClientRect();
  if (e.clientY - rect.top >= staffView.rulerHeight()) return;
  const beat = staffView.xToBeat(e.clientX - rect.left, displayBeat());
  seekToBeat(measureAtBeat(currentScore, beat)?.startBeat ?? beat);
});

// Touch/pointer drag-to-scroll below the ruler strip (#staff sets touch-action:none, so this is the
// only way to scroll the stacked staves on a phone). Mirrors the piano roll's axis-locked drag.
let staffDragPointerId: number | null = null;
let staffDragStartX = 0;
let staffDragStartY = 0;
let staffDragLastX = 0;
let staffDragLastY = 0;
let staffDragAxis: 'x' | 'y' | null = null;

const staffPinch = new PinchZoomTracker();

staffCanvas.addEventListener('pointerdown', (e) => {
  if (!staffView) return;
  staffPinch.onPointerDown(e);
  if (staffPinch.activeCount >= 2) {
    staffDragPointerId = null;
    return;
  }
  const rect = staffCanvas.getBoundingClientRect();
  if (e.clientY - rect.top < staffView.rulerHeight()) return; // ruler strip stays tap-to-seek only
  staffDragPointerId = e.pointerId;
  staffDragStartX = e.clientX;
  staffDragStartY = e.clientY;
  staffDragLastX = e.clientX;
  staffDragLastY = e.clientY;
  staffDragAxis = null;
  staffCanvas.setPointerCapture(e.pointerId);
});
staffCanvas.addEventListener('pointermove', (e) => {
  const pinchRatio = staffPinch.onPointerMove(e);
  if (pinchRatio != null) {
    if (staffPinch.axis === 'y') setStaffHeight(staffHeight * pinchRatio, staffPinch.midY - staffCanvas.getBoundingClientRect().top);
    else applyZoom(pinchRatio);
    return;
  }
  if (staffDragPointerId !== e.pointerId || !staffView) return;
  const totalDx = e.clientX - staffDragStartX;
  const totalDy = e.clientY - staffDragStartY;
  if (staffDragAxis === null && Math.hypot(totalDx, totalDy) > CLICK_DRAG_THRESHOLD_PX) {
    staffDragAxis = Math.abs(totalDx) > Math.abs(totalDy) ? 'x' : 'y';
  }
  const dx = e.clientX - staffDragLastX;
  const dy = e.clientY - staffDragLastY;
  if (staffDragAxis !== 'y') panByBeats(-dx / staffView.getPixelsPerBeat());
  if (staffDragAxis !== 'x') {
    staffView.scrollByPixels(-dy);
    scheduleRender();
  }
  staffDragLastX = e.clientX;
  staffDragLastY = e.clientY;
});
function endStaffDrag(e: PointerEvent) {
  staffPinch.onPointerUp(e);
  if (staffDragPointerId !== e.pointerId) return;
  staffDragPointerId = null;
  staffDragAxis = null;
}
staffCanvas.addEventListener('pointerup', endStaffDrag);
staffCanvas.addEventListener('pointercancel', endStaffDrag);

// ---------------------------------------------------------------------------------------------
// Startup
// ---------------------------------------------------------------------------------------------

/**
 * Invoked once the app's mode (Solo vs. Ensemble, or "no backend at all") is resolved -- either
 * immediately at startup or from the title screen's
 * buttons. Sets up the shared song library (available in both modes) and, only in Ensemble mode,
 * the shared playback session.
 */
async function runBootstrap() {
  if (inPublicFolder()) {
    // The bundled samples only: nothing to load, nothing to add, nobody to rehearse with.
    importBtn.hidden = true;
    libraryState = 'ready';
    renderLibraryHead();
    renderSongList();
    void refreshEnsembleNames().then(renderLibraryHead).catch(() => {});
    return;
  }

  try {
    void refreshEnsembleNames().then(renderLibraryHead).catch(() => {});
    subscribeToSongs(
      (songs, fromCache) => {
        libraryState = 'ready';
        libraryFromCache = fromCache;
        importedSongs = songs.map((s) => ({
          id: s.id,
          title: s.title,
          xml: s.xml,
          contentHash:s.contentHash,
          format: s.format,
          imported: true,
          partNameOverrides: s.partNameOverrides,
          voiceNumbers: s.voiceNumbers,
          savedConfig: s.savedConfig,
          clefOverrides: s.clefOverrides,
          percussion: s.percussion,
          removedParts: s.removedParts,
          splitParts: s.splitParts,
          swing: s.swing,
          scanMarks: s.scanMarks,
          scanId: s.scanId,
          order: songOrder(s),
        }));
        renderSongList();
        comeBackToPlace(fromCache);
        // Clef changes and removed voices from another device apply to the open song too (once
        // it's paused -- reloading mid-playback would cut the music off).
        const fresh = currentSong && importedSongs.find((s) => s.id === currentSong!.id);
        if (fresh && currentSong && voiceSetupKey(fresh) !== voiceSetupKey(currentSong) && !audioEngine?.isPlaying() && !syncEnabled()) void reloadCurrentSong();
        // Places to check ticked off on another device.
        if(fresh && currentSong){songTitleEl.textContent=fresh.title;currentSong.title=fresh.title;}
        if (fresh && currentSong && fresh.scanMarks !== currentSong.scanMarks) {
          currentSong.scanMarks = fresh.scanMarks;
          renderScanMarks();
        }
        // A remote songId can arrive before this device's own library listener has caught up
        // with it (e.g. it was just imported elsewhere) -- re-apply the last state we got once
        // the library list might actually contain it.
        if (pendingSongId && lastReceivedPlaybackState && allSongs().some((s) => s.id === pendingSongId)) {
          void applyPlaybackState(lastReceivedPlaybackState);
        }
      },
      (err) => {
        libraryState = 'offline';
        libraryError = errorText(err);
        renderSongList();
      },
      currentEnsemble,
    );
    if (syncEnabled() && !playerSession) {
      sharedReadiness(false);
      playerSession=new PlayerSession(currentEnsemble,receiveSharedState,sharedReadiness,sharedNotice,recalibrateSharedAudio);
    }
  } catch (err) {
    libraryState = 'offline';
    libraryError = errorText(err);
    renderSongList();
  }
}

// The title screen greets a start after a while away: a reload, or coming back within half an
// hour, goes on where the app was -- in the mode last chosen, and in the song it had open (or in
// the repertoire), straight there. Practising alone: at the same place, tempo, key and view, zoomed
// as it was, with the same voices muted or soloed and the others at the same volume. Rehearsing
// together, the rehearsal's own song, place, tempo and key (shared: a device coming back must never
// move everyone to where it was) -- with this device's voices muted or soloed as they were, and the
// others at the same volume. Away counts from the last moment the app was on screen -- noted, with
// where it was, every half minute while it is, and whenever it is left.
const SEEN_KEY = 'ai-capella-seen';
const PLACE_KEY = `lightscore-place:${account?.id}`;
const TITLE_AFTER_MS = 30 * 60 * 1000;
type Place = {
  ensemble: string;
  mode?: 'solo' | 'ensemble'; // (noted before rehearsals had places too: alone)
  songId: string | null; // the song open in the player
  behind?: string | null; // rehearsing together: the song still loaded behind the repertoire
  beat: number;
  view: 'roll' | 'staff';
  bpm: number;
  transpose: number;
  zoom?: { roll: number; staff: number; staffHeight?: number };
  mix?: Record<string, PartMixState>; // the voices not at 'normal'
  duck?: number; // the others' volume while a voice is soloed
  last?: string | null; // the piece last opened
};
const recentlyHere = (() => {
  try {
    return Date.now() - Number(localStorage.getItem(SEEN_KEY) || 0) < TITLE_AFTER_MS;
  } catch {
    return false;
  }
})();
const lastPlace = ((): Place | null => {
  try {
    return JSON.parse(localStorage.getItem(PLACE_KEY) || 'null') as Place | null;
  } catch {
    return null;
  }
})();
openedBefore = lastPlace?.last ?? null;
function noteSeen() {
  if(leavingAccount)return;
  try {
    localStorage.setItem(SEEN_KEY, String(Date.now()));
    notePlace();
  } catch {
    /* no storage: the repertoire every time */
  }
}
/** Where the app is: in the repertoire, or in a song. */
function notePlace() {
  if(leavingAccount || offlineAccountId()!==account?.id)return;
  const inPlayer = app.classList.contains('mode-player');
  if (!inPlayer && !app.classList.contains('mode-library')) return;
  const song = inPlayer ? currentSong : null;
  const mix = Object.fromEntries([...partMix].filter(([, state]) => state !== 'normal'));
  const place: Place = {
    ensemble: currentEnsemble,
    mode: sessionMode,
    songId: song?.id ?? null,
    // (Alone, the repertoire is a fresh start; together, the rehearsal's song stays loaded.)
    behind: !inPlayer && sessionMode === 'ensemble' ? loadedSongId : null,
    beat: song ? engineBeat() : 0,
    view: activeView,
    bpm,
    transpose,
    zoom: { ...zoomOf, staffHeight },
    mix,
    duck: duckVolume,
    last: lastOpened(),
  };
  localStorage.setItem(PLACE_KEY, JSON.stringify(place));
}
// Alone: the song to open again once the repertoire has arrived (comeBackToPlace). Together: the
// song the rehearsal is at, when it arrives (applyPlaybackState). Until it stands at its place the
// app shows nothing ('arriving'), then the song appears as it was -- with no glimpse of the
// repertoire, no opening and no travel to the place in between (arriveDirectly, see travel()).
let placeToRestore: Place | null = null;
let arriveDirectly = false;
let arrivingAt: Place | null = null;
/** The song just loaded, arrived at: as it was left -- unless the rehearsal has gone on to another one. */
function arriveAt(place: Place) {
  if ((place.songId ?? place.behind) !== loadedSongId) return;
  restoreSongSettings(place);
  if (!place.songId) setViewMode('library');
}
/** The song as it was left: its zoom (alone), its voices muted or soloed, the others' volume. */
function restoreSongSettings(place: Place) {
  if (place.zoom && place.mode !== 'ensemble') {
    zoomOf.roll = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, place.zoom.roll));
    zoomOf.staff = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, place.zoom.staff));
    pianoRoll?.setZoom(zoomOf.roll);
    staffView?.setZoom(zoomOf.staff);
    setStaffHeight(place.zoom.staffHeight ?? 1);
    zoomValueEl.textContent = `${Math.round(zoomOf[activeView] * 100)}%`;
  }
  if (typeof place.duck === 'number') {
    duckVolume = place.duck;
    audioEngine?.setDuckedVolume(duckVolume);
  }
  for (const part of currentScore?.parts ?? []) {
    const state = place.mix?.[part.id];
    if (state === 'muted' || state === 'solo') setPartMixState(part.id, state);
  }
  applyMixToViews();
  clampViewOffset();
}
function endArrival() {
  arriveDirectly = false;
  arrivingAt = null;
  if (!app.classList.contains('arriving')) return;
  renderNow();
  requestAnimationFrame(() => app.classList.remove('arriving'));
}
function comeBackToPlace(fromCache: boolean) {
  if(syncEnabled())return;
  const place = placeToRestore;
  if (!place?.songId) return;
  const song = allSongs().find((s) => s.id === place.songId);
  // (The cached list may not have it yet; the server's has the final say.)
  if (!song && fromCache) return;
  placeToRestore = null;
  if (!song || app.classList.contains('mode-player')) {
    endArrival();
    return;
  }
  arriveDirectly = true;
  arrivingAt = place;
  setActiveView(place.view);
  void selectSong(song, { beat: place.beat, bpm: place.bpm, transpose: place.transpose }).catch(endArrival);
}
noteSeen();
setInterval(() => document.visibilityState === 'visible' && noteSeen(), 30_000);
document.addEventListener('visibilitychange', noteSeen);
window.addEventListener('pagehide', noteSeen);

// Where a start goes (D74): straight into the repertoire, practising alone -- unless the app was on
// screen less than half an hour ago (above), or this is the reload right after switching modes,
// ensembles or the look from inside the app: then it goes on in that mode. Rehearsing together after a
// longer while is a choice made in the header: nobody joins a rehearsal by opening the app.
const storedMode = localStorage.getItem(MODE_STORAGE_KEY);
const switchedMode = sessionStorage.getItem(MODE_SWITCH_KEY);
sessionStorage.removeItem(MODE_SWITCH_KEY);
if (storedMode === 'solo' || storedMode === 'ensemble') sessionMode = storedMode;
if (inPublicFolder() || isOffline()) sessionMode = 'solo';
const lastMode = storedMode === 'solo' || storedMode === 'ensemble' ? storedMode : inPublicFolder() ? 'solo' : null;
const comeBack = (chosen: 'solo' | 'ensemble') => {
  const mode = inPublicFolder() || isOffline() ? 'solo' : chosen; // (as chooseMode will have it)
  const place = recentlyHere && lastPlace?.ensemble === currentEnsemble && (lastPlace.mode ?? 'solo') === mode ? lastPlace : null;
  if (place && (mode === 'solo' ? place.songId : serverLibraryEnabled && (place.songId || place.behind))) {
    // Alone, the song is opened again (comeBackToPlace); together, it comes with the rehearsal's state.
    if (mode === 'solo') placeToRestore = place;
    else {
      arriveDirectly = true;
      arrivingAt = place;
    }
    app.classList.add(..."arriving".split(" "));
    // Should the song not come (offline, gone), the repertoire after all.
    setTimeout(() => {
      placeToRestore = null;
      endArrival();
    }, 8000);
  }
  chooseMode(mode);
};
if (serverLibraryEnabled && activeEnsemble()) {
  comeBack(switchedMode === 'solo' || switchedMode === 'ensemble' ? switchedMode : (recentlyHere && lastMode) || 'solo');
} else if (serverLibraryEnabled) {
  setViewMode('landing');
} else {
  setViewMode('library');

  void runBootstrap();
}
renderModeControls();
renderLibraryHead();
renderSongList();
refreshBindings();
requestAnimationFrame(drawMarks);
// The app came dark (routes/app.tsx) and shows itself as a whole (D74): once its faces are here and the
// repertoire lies on the table -- or after a moment without it.
const LAY_THE_TABLE_MS = 1200;
void Promise.all([
  facesReady(),
  app.classList.contains('mode-library') && Promise.race([tableIsLaid, new Promise((done) => setTimeout(done, LAY_THE_TABLE_MS))]),
]).then(() => app.classList.remove('entering'));
// The pen script of the gold-ink markings: draw again once it is in.
void loadScriptFont().then(() => renderNow());
window.addEventListener('online', renderSongList);
window.addEventListener('offline', renderSongList);

void registerOfflineWorker().catch(console.error);
function offlineControls() {
 const create=document.querySelector<HTMLButtonElement>('#landing-create');if(create){updateButton(create,{disabled:isOffline()});create.title=isOffline()?off('online'):'';}
 const entry=document.querySelector<HTMLButtonElement>('#transcription-entry')!;updateButton(entry,{disabled:isOffline(),attrs:{hidden:entry.hidden||undefined}});document.querySelector<HTMLButtonElement>('#transcription-entry')!.title=isOffline()?off('online'):'';
 renderLibraryHead();renderSongList();refreshBindings();
}
window.addEventListener('offline:changed',offlineControls);
window.addEventListener('offline',offlineControls);
window.addEventListener('online',()=>void checkMembership());
window.addEventListener('storage',async event=>{if(event.key==='lightscore-offline-account' && event.newValue!==account?.id){leavePlaybackSession();accountEvents.disconnect();audioEngine?.stop();clearPrivateContext();if(account)await purgeAccount(account.id);location.replace('/?state=expired');}});
queueMicrotask(offlineControls);


async function openAccountArea(anchor: HTMLElement) {
  const body = createAccountPart("div", "body");
  const email = createAccountPart("p", "email");
  email.textContent = account?.email ?? "";
  body.append(email);
  if(!offlineStorageAvailable()){const note=createAccountPart('p','note');note.textContent=lang==='de'?'Offline-Speicher nicht verfügbar':'Offline storage unavailable';body.append(note);}
  const sharedText = lang==='de'?'Dieses Gerät wird geteilt (24 h offline)':'This device is shared (24 h offline)';
  const sharedLabel = createSwitch({
    variant:'shared-device', mode:'checkbox', label:sharedText,
    checked:localStorage.getItem('lightscore-shared-device')==='1',
    onChange:checked=>{
      localStorage.setItem('lightscore-shared-device',checked?'1':'0');
      updateSwitch(sharedLabel,{variant:'shared-device',label:sharedText,checked});
    },
  });
  body.append(sharedLabel);

  void appendAdminAccountLink(body);
  const signout = createButton({text:t("accountSignOut"),intent:"primary"});
  signout.onclick = async () => {
    if(leavingAccount)return;
    sessionStorage.removeItem("lightscore-invite");
    leavingAccount = true;
    updateButton(signout,{busy:true});
    leavePlaybackSession();
    audioEngine?.stop();
    accountEvents.disconnect();
    localStorage.setItem('lightscore-pending-signout','1');
    clearPrivateContext();
    if(account)await purgeAccount(account.id);
    if(isOffline()) {location.replace('/app');return;}
    try {
    const r = await fetch("/api/auth/sign-out", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    if (r.ok) {
      localStorage.removeItem('lightscore-pending-signout');
      clearLibrary();
      if(account)await purgeAccount(account.id);
      localStorage.removeItem(PLACE_KEY);
      localStorage.removeItem(`lightscore-ensemble:${account?.id}`);
      sessionStorage.removeItem(MODE_SWITCH_KEY);
      location.replace("/?state=signed-out");
    } else {location.replace('/app');}
    } catch {location.replace('/app');}
  };
  body.append(signout);
  const remove = createButton({variant:"device-link",text:t("accountDelete"),disabled:isOffline(),attrs:{title:isOffline()?off("online"):""}});
  remove.onclick = async () => {
    const plan = await api("/account/deletion");
    const sheet = createAccountPart("div", "body");
    if (plan.deleteEnsembles.length) {
      const note = createAccountPart("p", "note");
      note.textContent = t("accountDeleteEnsembles");
      sheet.append(note);
    }
    for (const e of plan.deleteEnsembles) {
      const row = createAccountPart("p", "note");
      row.textContent = e.name;
      sheet.append(row);
    }
    if (plan.lastLead.length) {
      const warning = createAccountPart("p", "note");
      warning.textContent = pt("lastLead");
      sheet.append(warning);
    }
    const password = createInput({variant:"account-password",type:"password",attrs:{autocomplete:"current-password"}});
    const passwordField = createField({variant:"account-password",label:t("accountPassword"),control:password});
    sheet.append(passwordField);
    // The error belongs to the deletion sheet, outside the auth shell's selector scope.
    const inlineError = createStatus({variant:"account-delete",intent:"error",text:"",attrs:{role:"alert"}});
    sheet.append(inlineError);
    const confirm = createButton({variant:"standard",intent:"danger",text:t("accountDeleteConfirm"),disabled:!!plan.lastLead.length});
    confirm.onclick = async () => {
      if(leavingAccount)return;
      inlineError.textContent="";
      updateField(passwordField,{error:undefined});
      leavingAccount=true;
      updateButton(confirm,{busy:true});
      leavePlaybackSession();
    audioEngine?.stop();
    accountEvents.disconnect();
      try {
        await api("/account", "DELETE", {
          deleteEnsembleIds: plan.deleteEnsembles.map((e: any) => e.id),
          password: password.value,
        });
        clearLibrary();
        if(account)await purgeAccount(account.id);
        location.replace("/?state=signed-out");
      } catch (e) {
        leavingAccount=false;
        updateButton(confirm,{busy:false});
        if((e as Error).message === "SESSION_EXPIRED") {location.replace("/?state=expired");return;}
        accountEvents.connect();
        if ((e as Error).message === "recent_auth_required") {
          updateField(passwordField,{error:t("accountPasswordInvalid")});
          password.focus();
        } else inlineError.textContent = domainError((e as Error).message);
      }
    };
    sheet.append(confirm);
    openLibrarySheet(remove.textContent!, sheet, remove).element.focus({preventScroll:true});
  };
  body.append(remove);
  const accountSheet = openLibrarySheet(t("accountArea"), body, anchor);
  accountSheet.element.focus({preventScroll:true});
  const heading = createAccountPart("h3", "heading");
  heading.textContent = pt("devices");
  body.append(heading);
  if(isOffline()){const note=createAccountPart("p", "note");note.textContent=off("online");body.append(note);return;}
  const response = await fetch("/api/auth/list-sessions");
  if (!response.ok) {
    toast(pt("errorGeneric"), "error");
    return;
  }
  const sessions = await response.json();
  for (const session of sessions) {
    const row = createAccountPart("p", "note");
    row.textContent =
      deviceLabel(session.userAgent) +
      (session.current ? " · " + pt("thisDevice") : "");
    const revoke = createButton({variant:"device-link",text:t("accountRevoke")});
    revoke.onclick = async () => {
      const result = await fetch("/api/auth/revoke-session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: session.id }),
      });
      if (result.ok) row.remove();
      else toast(pt("errorGeneric"), "error");
    };
    if (!session.current) row.append(revoke);
    body.append(row);
  }
}

function deviceLabel(ua:string='') { const browser=/Edg/.test(ua)?'Edge':/Firefox/.test(ua)?'Firefox':/Chrome/.test(ua)?'Chrome':/Safari/.test(ua)?'Safari':t('accountDevice'); const os=/Android/.test(ua)?'Android':/iPhone|iPad/.test(ua)?'iOS':/Windows/.test(ua)?'Windows':/Mac/.test(ua)?'macOS':/Linux/.test(ua)?'Linux':'';return [browser,os].filter(Boolean).join(' · '); }
window.addEventListener('piece:conflict',()=>{toast(pt('conflict'));if(currentSong)void reloadCurrentSong();});
function clearPrivateContext() {
 clearLibrary();localLibrary.clear();audioEngine?.dispose();audioEngine=null;
 importedSongs=[];privateSongs=[];currentSong=null;currentScore=null;metaCache.clear();cards.clear();composers.clear();pictures.clear();notesByPart.clear();partMix.clear();
 pianoRoll=null;staffView=null;overview=null;songTitleEl.textContent='';songGridEl.replaceChildren();
}
function clearRevokedEnsemble(id: string) {
 if(id!==currentEnsemble)return;
 const name=ensembleById(id)?.name ?? libTitleEl.querySelector('.ens-switch')?.textContent ?? id;
 leavePlaybackSession();clearPrivateContext();renderSongList();forgetEnsemble(id);goOnWithout(name);
}
/** No longer a member: on with the next ensemble, or to the page that says how one gets into one. */
function goOnWithout(name:string) {
 const next=activeEnsemble();
 if(next){currentEnsemble=next;libraryState='loading';window.dispatchEvent(new Event('ensemble:changed'));chooseMode('solo');}
 else setViewMode('landing');
 toast(pt('removedMembership',{name}));
}
window.addEventListener('offline:ensemble-purged',event=>{const detail=(event as CustomEvent).detail;if(detail.revoked!==false && detail.user===account?.id)clearRevokedEnsemble(detail.ensemble);});
window.addEventListener('offline:refresh-failed',()=>toast(lang==='de'?'Offline-Kopie konnte nicht aktualisiert werden':'Could not update offline copy'));
window.addEventListener('offline:unavailable',()=>toast(lang==='de'?'Offline-Speicher nicht verfügbar':'Offline storage unavailable'));
let checkingMembership=false;
async function checkMembership(){if(checkingMembership || leavingAccount)return;checkingMembership=true;const name=ensembleName(currentEnsemble),previous=JSON.stringify(ensembleById(currentEnsemble));try{const me=await api('/me');if(leavingAccount)return;if(me.user.id!==account?.id){clearPrivateContext();if(account)await purgeAccount(account.id);location.reload();return;}await refreshEnsembleNames();window.dispatchEvent(new Event('membership:changed'));if(!inPublicFolder()&&!ensembleById(currentEnsemble)){leavePlaybackSession();audioEngine?.stop();clearLibrary();if(account)await purgeEnsemble(account.id,currentEnsemble);importedSongs=[];privateSongs=[];currentSong=null;currentScore=null;metaCache.clear();cards.clear();composers.clear();pictures.clear();notesByPart.clear();partMix.clear();audioEngine?.dispose();audioEngine=null;pianoRoll=null;staffView=null;overview=null;songTitleEl.textContent='';renderSongList();goOnWithout(name);}else if(previous!==JSON.stringify(ensembleById(currentEnsemble))){window.dispatchEvent(new Event('membership:changed'));renderLibraryHead();renderSongList();if(currentScore)void reloadCurrentSong();refreshBindings();}}catch{if(isOffline() && !(await restoreIdentity())){leavePlaybackSession();audioEngine?.stop();clearLibrary();location.replace('/?state=expired');}}finally{checkingMembership=false;}}
setInterval(()=>void checkMembership(),60000);
window.addEventListener('membership:refresh',()=>void checkMembership());

window.addEventListener('pagehide',leavePlaybackSession);
window.addEventListener('pageshow',event=>{
 if(event.persisted && !leavingAccount && syncEnabled() && currentEnsemble && !playerSession){
  sharedReadiness(false);
  playerSession=new PlayerSession(currentEnsemble,receiveSharedState,sharedReadiness,sharedNotice,recalibrateSharedAudio);
 }
});
window.addEventListener('domain:error', async (event)=>{const {status,code}=(event as CustomEvent).detail;if(code==='SESSION_EXPIRED' && !leavingAccount){leavePlaybackSession();audioEngine?.stop();clearPrivateContext();if(account)await purgeAccount(account.id);location.replace('/?state=expired');}if(status===403||status===404)void refreshEnsembleNames().then(()=>{renderLibraryHead();renderSongList();}).catch(()=>{});});

document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')void checkMembership();});

// Keep account/ensemble changes live even while the title has no library subscription.
const accountEvents = accountSocket({autoConnect:!isOffline(),withCredentials:true,transports:['websocket']});
accountEvents.on('connect',()=>{
  for(const id of unlockedEnsembles())accountEvents.emit('ensemble:join',id);
  void checkMembership();
});
accountEvents.on('membership:changed',()=>void checkMembership());
accountEvents.on('disconnect',(reason)=>{if(reason==='io server disconnect')void checkMembership();});

const transcriptionUi=installTranscription({
 // Listening while checking a scan happens on this device alone: only a rehearsal that is sounding has to be left first.
 beforeListen:()=>{
  if(!audioEngine?.isPlaying())return true;
  if(syncEnabled()&&playerSession){if(!confirm(tr('leaveRehearsal')))return false;leavePlaybackSession();sessionMode='solo';renderModeControls();updateSinging();}
  audioEngine.stop();return true;
 },
 socket:accountEvents,ensemble:()=>currentEnsemble,entry:document.querySelector('#transcription-entry')!,jobs:document.querySelector('#transcription-jobs')!,open:async(xml,title,id)=>{
 leavePlaybackSession();audioEngine?.stop();sessionMode='solo';renderModeControls();updateSinging();
 await scoreBody(id);const known=allSongs().find(s=>s.id===id);if(known){await selectSong(known);return;}
 const song:SongEntry={id,title,xml,format:'musicxml',imported:true};privateSongs.push(song);await selectSong(song);
}});
window.addEventListener('pagehide',()=>transcriptionUi.dispose(),{once:true});

window.addEventListener('offline',()=>accountEvents.disconnect());
window.addEventListener('online',()=>{if(!leavingAccount)accountEvents.connect();});
