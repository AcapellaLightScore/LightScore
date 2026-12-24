// The parts of Verovio's JavaScript toolkit this app uses (exportPdf.ts, transcription.ts); the package ships none.
declare module 'verovio/wasm' {
  const createVerovioModule: () => Promise<unknown>;
  export default createVerovioModule;
}
declare module 'verovio/esm' {
  export class VerovioToolkit {
    constructor(module: unknown);
    setOptions(options: Record<string, unknown>): void;
    loadData(data: string): boolean;
    getPageCount(): number;
    renderToSVG(page: number): string;
    renderToTimemap(options?: Record<string, unknown>): { qstamp?: number; on?: string[]; off?: string[]; restsOn?: string[]; measureOn?: string }[];
    getLog(): string;
  }
}
