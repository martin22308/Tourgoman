import pdfWorkerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

export type OcrLang = "ara+eng" | "ara" | "eng" | "spa";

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

const AR_OR_LATIN = /[\u0621-\u064A A-Za-zÀ-ÿ]/g;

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
          const readable = (text.match(AR_OR_LATIN) || []).length;
          if (readable < 50 || text.includes("\ufffd")) {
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
        const scale = Math.min(2.0, 1700 / Math.max(vp1.width, vp1.height, 1));
        const vp = page.getViewport({ scale });
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.floor(vp.width));
        canvas.height = Math.max(1, Math.floor(vp.height));
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx) throw new Error("تعذر تهيئة Canvas لقراءة الصفحة");
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        await page.render({ canvasContext: ctx, viewport: vp, canvas }).promise;

        const { data } = await worker.recognize(canvas);
        text = (data?.text || "").trim();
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
