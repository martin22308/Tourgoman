import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

export type OcrLang = "ara" | "ara+eng" | "eng" | "spa";

export interface BrowserOcrProgress {
  done: number;
  total: number;
  ocrDone: number;
  phase: "loading" | "extracting" | "ocr" | "building";
}

export interface BrowserOcrResult {
  pages: string[];
  totalPages: number;
  ocrPages: number;
}

const AR_CHARS = /[\u0621-\u064A]/g;
const LATIN_CHARS = /[A-Za-zÀ-ÿ]/g;
const NOISE_PUNCT = /[;:,.`'"()[\]{}|\\/~^$#@*+=<>_!?]/g;

/**
 * Detect broken hidden OCR text layers embedded inside scanned PDFs
 * (e.g. English OCR previously run on an Arabic scan -> "a.i.t(ll a4,jJl :Jr-r':'l").
 */
function isGarbledNativeText(text: string, lang: OcrLang): boolean {
  const s = text.trim();
  if (!s || s.includes("\ufffd")) return true;

  const arCount = (s.match(AR_CHARS) || []).length;
  const latCount = (s.match(LATIN_CHARS) || []).length;
  const readable = arCount + latCount;
  if (readable < 50) return true;

  // If user selected Arabic-only OCR, a page with almost no Arabic is likely a broken Latin OCR layer
  if (lang === "ara" && arCount < 20) return true;

  // High punctuation/symbol ratio is a strong signature of garbled OCR text
  const nonSpace = s.replace(/\s+/g, "").length;
  const punctCount = (s.match(NOISE_PUNCT) || []).length;
  if (nonSpace > 30 && punctCount / nonSpace > 0.18) return true;

  // Mixed punctuation/digits inside Latin tokens (e.g. "a4,jJl", "e,bs.e'(,Jt")
  const tokens = s.split(/\s+/).filter((w) => w.length >= 3);
  if (tokens.length >= 8) {
    let weird = 0;
    for (const tok of tokens) {
      if (/[A-Za-z].*[;:,'"`()[\]{}|\\^~].*[A-Za-z]/.test(tok)) weird++;
      else if (/[a-z][A-Z]/.test(tok)) weird++;
    }
    if (weird / tokens.length > 0.15) return true;
  }

  return false;
}

const REAL_WORD = /[\u0621-\u064A]{2,}|[A-Za-zÀ-ÿ]{2,}/g;
const ANY_LETTER = /[\u0621-\u064AA-Za-zÀ-ÿ]/g;

/**
 * Strip Tesseract artifacts from decorative borders, drawings, and watermarks
 * (e.g. "191100115", "06011 .11511211119", "ال ١١١ اب", orphan diacritics).
 */
function cleanOcrText(raw: string): string {
  const out: string[] = [];
  for (let line of raw.split(/\r?\n/)) {
    // Remove orphan combining diacritics not attached to an Arabic letter
    line = line.replace(/(^|[^\u0621-\u064A])[\u064B-\u065F\u0670]+/g, "$1");
    // Remove common watermark / barcode digit noise (6+ digits/dots/slashes)
    line = line.replace(/\[?\b[\d٠-٩]{5,}[\d٠-٩./\-\s]*\]?/g, " ");
    line = line.replace(/christianlib\.com/gi, " ");
    line = line.replace(/[|_~^`©®]+/g, " ");
    line = line.replace(/\s+/g, " ").trim();
    if (!line) continue;

    const nonSpace = line.replace(/\s+/g, "").length;
    const letters = (line.match(ANY_LETTER) || []).length;
    const realWords = line.match(REAL_WORD) || [];

    // Drop lines with almost no real letters (borders, dots, random numbers)
    if (letters < 4 || realWords.length === 0) continue;
    // Drop lines dominated by punctuation/digits/symbols
    if (nonSpace > 6 && letters / nonSpace < 0.45) continue;

    // Drop lines made mostly of isolated 1-char fragments like "م ا لم 0" or "ا ٠ ب"
    const tokens = line.split(/\s+/);
    const singleCharTokens = tokens.filter((t) => t.replace(/[\u064B-\u065F]/g, "").length <= 1).length;
    if (tokens.length >= 3 && singleCharTokens / tokens.length > 0.55 && realWords.length < 3) {
      continue;
    }

    out.push(line);
  }
  return out.join("\n").trim();
}

/**
 * Convert rendered PDF page canvas to crisp high-contrast grayscale for Tesseract.
 */
function preprocessCanvasForOcr(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return;
  const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const d = img.data;
  for (let i = 0; i < d.length; i += 4) {
    // Perceived luminance
    let g = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    // Gentle S-curve contrast boost: whiten yellowed paper, darken faded ink
    if (g > 205) g = 255;
    else if (g < 95) g = Math.max(0, g * 0.7);
    else g = ((g - 95) / 110) * 255;
    d[i] = d[i + 1] = d[i + 2] = g;
  }
  ctx.putImageData(img, 0, 0);
}

function reconstructNativeText(items: any[]): string {
  const lines: string[] = [];
  let curLine = "";
  let lastY: number | null = null;
  for (const item of items) {
    const str: string = typeof item?.str === "string" ? item.str : "";
    const y: number | null =
      Array.isArray(item?.transform) && item.transform.length >= 6
        ? Math.round(item.transform[5])
        : null;
    if (lastY !== null && y !== null && Math.abs(y - lastY) > 4) {
      if (curLine.trim()) lines.push(curLine.trim());
      curLine = str;
    } else {
      curLine += (curLine && str && !curLine.endsWith(" ") && !str.startsWith(" ") ? " " : "") + str;
    }
    if (item?.hasEOL) {
      if (curLine.trim()) lines.push(curLine.trim());
      curLine = "";
      lastY = null;
    } else if (y !== null) {
      lastY = y;
    }
  }
  if (curLine.trim()) lines.push(curLine.trim());
  return lines.join("\n").replace(/\u0000/g, "").trim();
}

export async function extractPdfInBrowser(
  file: File,
  opts: {
    forceOcr: boolean;
    lang: OcrLang;
    signal?: AbortSignal;
    onProgress?: (p: BrowserOcrProgress) => void;
  },
): Promise<BrowserOcrResult> {
  opts.onProgress?.({ done: 0, total: 1, ocrDone: 0, phase: "loading" });

  const pdfjs = await import("pdfjs-dist");
  pdfjs.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

  const buf = await file.arrayBuffer();
  const loadingTask = pdfjs.getDocument({ data: new Uint8Array(buf) });
  const pdf = await loadingTask.promise;
  const total = pdf.numPages;

  if (total <= 0 || total > 2000) {
    await loadingTask.destroy();
    throw new Error("عدد صفحات الملف يجب أن يكون بين 1 و 2000 صفحة");
  }

  let worker: any = null;
  const pages: string[] = [];
  let ocrDone = 0;

  try {
    for (let i = 1; i <= total; i++) {
      if (opts.signal?.aborted) {
        throw new Error("تم إيقاف العملية");
      }
      const page = await pdf.getPage(i);
      let text = "";
      let needsOcr = opts.forceOcr;

      if (!needsOcr) {
        try {
          const tc = await page.getTextContent();
          text = reconstructNativeText(tc.items as any[]);
          if (isGarbledNativeText(text, opts.lang)) {
            needsOcr = true;
          }
        } catch {
          needsOcr = true;
        }
      }

      if (needsOcr) {
        opts.onProgress?.({ done: i - 1, total, ocrDone, phase: "ocr" });
        if (!worker) {
          const { createWorker } = await import("tesseract.js");
          worker = await createWorker(opts.lang);
        }
        const vp1 = page.getViewport({ scale: 1 });
        const scale = Math.min(2.6, 2200 / Math.max(vp1.width, vp1.height, 1));
        const vp = page.getViewport({ scale });
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.floor(vp.width));
        canvas.height = Math.max(1, Math.floor(vp.height));
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx) throw new Error("تعذر تهيئة Canvas لقراءة الصفحة");
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        await page.render({ canvasContext: ctx, viewport: vp, canvas }).promise;

        preprocessCanvasForOcr(canvas);

        const { data } = await worker.recognize(canvas);
        text = cleanOcrText(data?.text || "");
        ocrDone += 1;

        // Release canvas memory immediately for large books
        canvas.width = 0;
        canvas.height = 0;
      } else {
        opts.onProgress?.({ done: i - 1, total, ocrDone, phase: "extracting" });
      }

      pages.push(text);
      page.cleanup();
      opts.onProgress?.({ done: i, total, ocrDone, phase: needsOcr ? "ocr" : "extracting" });
    }
  } finally {
    if (worker) {
      try {
        await worker.terminate();
      } catch {}
    }
    try {
      await loadingTask.destroy();
    } catch {}
  }

  return { pages, totalPages: total, ocrPages: ocrDone };
}
