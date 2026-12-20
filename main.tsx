import React, { useState as state, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Languages,
  LibraryBig,
  BookOpenText,
  History,
  BrainCircuit,
  ListChecks,
  Settings,
  Bell,
  Moon,
  Sun,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ArrowLeft,
  ArrowRight,
  ClipboardPaste,
  Copy,
  Download,
  Maximize2,
  Minimize2,
  Volume2,
  Feather,
  SlidersHorizontal,
  Sparkles,
  X,
  Check,
  Plus,
  Trash2,
  Pencil,
  LoaderCircle,
  UploadCloud,
  Search,
  HelpCircle,
  UserRound,
  BookMarked,
  LayoutGrid,
  Globe,
  Play,
  FileText,
} from "lucide-react";
import "@fontsource-variable/noto-sans-arabic";
import "@fontsource-variable/inter";
import "@fontsource/amiri/700.css";
import "./style.css";
import Volumes from "./Volumes";
import { TheologySwitch, TheologyReview } from "./Theology";
import { guestHeaders, newGuest, downloadFile, Preview } from "./session";
import { I18N, STYLE_KEYS, UiLang } from "./i18n";
import { extractPdfInBrowser, OcrLang } from "./browserOcr";

const icons = [
  Languages,
  LibraryBig,
  BookOpenText,
  BrainCircuit,
  History,
  ListChecks,
  Settings,
  HelpCircle,
  BookMarked,
];
const styles = [...STYLE_KEYS];
const base = "/api/v1/";

const CHUNK_BYTES = Math.floor(2.5 * 1024 * 1024);

async function api(path, body?, method = body ? "POST" : "GET") {
  let payload = body;
  if (payload instanceof FormData && path !== "uploads/chunk") {
    const fileIn = payload.get("file_in");
    if (fileIn instanceof File && fileIn.size > CHUNK_BYTES) {
      const total = Math.ceil(fileIn.size / CHUNK_BYTES);
      let uploadId = "";
      for (let i = 0; i < total; i++) {
        const slice = fileIn.slice(i * CHUNK_BYTES, (i + 1) * CHUNK_BYTES);
        const cf = new FormData();
        cf.append("chunk", slice, fileIn.name);
        cf.append("index", String(i));
        cf.append("total", String(total));
        if (uploadId) cf.append("upload_id", uploadId);
        const r = await api("uploads/chunk", cf);
        uploadId = r.upload_id;
      }
      const next = new FormData();
      payload.forEach((v, k) => {
        if (k !== "file_in") next.append(k, v);
      });
      next.append("upload_id", uploadId);
      next.append("upload_chunks", String(total));
      next.append("filename", fileIn.name);
      payload = next;
    }
  }
  const form = payload instanceof FormData;
  const res = await fetch(base + path, {
    method,
    headers: {
      "x-tarjuman": "1",
      ...guestHeaders(),
      ...(!form && payload ? { "Content-Type": "application/json" } : {}),
    },
    body: form ? payload : JSON.stringify(payload),
  });
  const raw = await res.text();
  let data: any = {};
  try {
    data = raw ? JSON.parse(raw) : {};
  } catch {
    if (res.status === 413)
      throw Error("حجم الملف أكبر من حد Vercel المسموح به (4.5 ميغابايت). جرّب ملفًا أصغر أو مضغوطًا.");
    if (res.status === 504 || res.status === 502)
      throw Error("استغرقت معالجة الملف وقتًا أطول من حد الخادم. جرّب ملفًا أصغر.");
    throw Error(`خطأ من الخادم (${res.status}). تحقق من سجلات Vercel.`);
  }
  if (!res.ok) {
    const err: any = Error(
      typeof data.detail === "string" ? data.detail : "تحقق من الحقول المدخلة",
    );
    err.status = res.status;
    err.retryAfter = Number(data.retry_after || res.headers.get("retry-after") || 0);
    throw err;
  }
  return data;
}

const empty = {
  volumes: [],
  books: [],
  jobs: [],
  translations: [],
  glossary: [],
  tm: [],
};

function Logo({ uiLang }: { uiLang: UiLang }) {
  const t = I18N[uiLang];
  return (
    <div className="brand">
      <svg width="34" height="34" viewBox="0 0 44 44" fill="currentColor">
        <path d="M20 12Q11 5 3 6v27q10 0 17 6zM24 12q9-7 17-6v27q-10 0-17 6z" />
        <path
          d="M8 14l7 3m-7 4 7 3m14-7 7-3m-7 10 7-3"
          fill="none"
          stroke="#0d262b"
          strokeWidth="2.5"
          strokeLinecap="round"
        />
        <path fill="#eab754" d="M22 0l2 4 4 1-4 2-2 4-2-4-4-2 4-1z" />
      </svg>
      <span>{t.brandMain}</span>
      <small className="brandSub">{t.brandSub}</small>
    </div>
  );
}

function Btn({ icon: I, title, action, disabled = false }) {
  return (
    <button
      className="icon"
      title={title}
      aria-label={title}
      disabled={disabled}
      onClick={action}
    >
      <I size={19} />
    </button>
  );
}

function App() {
  const [uiLang, setUiLang] = state<UiLang>(() => {
    try {
      return localStorage.getItem("tj-ui-lang") === "en" ? "en" : "ar";
    } catch {
      return "ar";
    }
  });
  const [volumeId, focusVolume] = state(""),
    [page, sp] = state(0),
    [menu, sm] = state(false),
    [light, setLight] = state(false),
    [modal, show] = state(""),
    [toast, msg] = state(""),
    [db, set] = state(empty),
    [me, user] = state<any>({}),
    [text, st] = state(""),
    [lang, sl] = state("en"),
    [style, ss] = state<string>(styles[0]),
    [faith, setFaith] = state(false),
    [ids, si] = state<any>(null),
    [top, sk] = state(3),
    [full, sf] = state(false),
    [res, sr] = state<any>(null),
    [target, output] = state(""),
    [busy, wait] = state(false),
    [item, pick] = state<any>({}),
    [num, sn] = state(0),
    [edit, se] = state(""),
    [filter, query] = state(""),
    [files, selectFiles] = state<File[]>([]),
    [bookGoal, setBookGoal] = state(""),
    [bulkText, setBulkText] = state(""),
    [bulkLang, setBulkLang] = state("en"),
    [bulkBook, setBulkBook] = state(""),
    [refs, preview] = state([]),
    [error, err] = state("");

  const src = useRef<HTMLTextAreaElement>(null);
  const editorRef = useRef<HTMLElement>(null);
  const t = I18N[uiLang];
  const nav = t.nav;
  const labels = t.status;
  const kind = page == 2 ? "glossary" : "tm";
  const active = db.jobs.some((j) =>
    ["running", "queued", "pausing"].includes(j.status),
  );

  useEffect(() => {
    document.documentElement.lang = uiLang;
    document.documentElement.dir = uiLang === "ar" ? "rtl" : "ltr";
    document.title = t.title;
    try {
      localStorage.setItem("tj-ui-lang", uiLang);
    } catch {}
  }, [uiLang, t.title]);

  async function load() {
    let data = await Promise.all(Object.keys(empty).map((k) => api(k)));
    set(
      Object.fromEntries(Object.keys(empty).map((k, i) => [k, data[i]])) as any,
    );
  }
  async function start() {
    try {
      user(await api("auth/me"));
    } catch {
      await api("auth/guest", {});
      try {
        user(await api("auth/me"));
      } catch {
        newGuest();
        await api("auth/guest", {});
        user(await api("auth/me"));
      }
    }
    await load();
  }
  function safe(fn) {
    return async (...a) => {
      try {
        await fn(...a);
      } catch (e) {
        msg(e.message);
      }
    };
  }
  useEffect(() => {
    safe(start)();
  }, []);
  useEffect(() => {
    if (active) {
      let id = setInterval(safe(load), 1800);
      return () => clearInterval(id);
    }
  }, [active]);
  useEffect(() => {
    let id = setTimeout(() => msg(""), 4400);
    return () => clearTimeout(id);
  }, [toast]);
  useEffect(() => {
    const esc = (e) => {
      if (e.key == "Escape") {
        show("");
        sf(false);
        sm(false);
      }
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  function go(i) {
    sp(i);
    sm(false);
    sf(false);
    show("");
    query("");
    window.scrollTo(0, 0);
  }
  function change(v) {
    st(v);
    sr(null);
    output("");
    err("");
  }
  function opened(r) {
    sr(r);
    output(r.translation);
    st(r.text);
    sl(r.source_lang);
    ss(r.style_mode);
    setFaith(!!r.christian_theology);
    err("");
  }
  const request = {
    text,
    source_lang: lang,
    book_ids: ids,
    style_mode: style,
    christian_theology: faith,
    top_k: top,
    book_goal: bookGoal,
    consent: me.provider == "external",
  };
  async function run() {
    if (!text.trim()) {
      src.current?.focus();
      return msg(t.editor.enterTextFirst);
    }
    if (me.provider == "external" && !confirm(t.editor.externalConfirm)) return;
    wait(true);
    err("");
    output("");
    sr(null);
    try {
      const { job_id } = await api("translate", request);
      await load();
      for (let i = 0; i < 400; i++) {
        const j = await api("jobs/" + job_id);
        if (j.status == "failed") throw Error(j.error);
        if (j.status == "done") {
          opened(await api("translations/" + j.result));
          return;
        }
        await new Promise((r) => setTimeout(r, 1100));
      }
      throw Error(t.modals.jobTimeout);
    } catch (e) {
      err(e.message);
    } finally {
      wait(false);
      safe(load)();
    }
  }
  async function save(approve = false) {
    let r = await api(
      `translations/${res.id}?approve=${approve}`,
      { text: target },
      "PATCH",
    );
    sr(r);
    await load();
    if (approve) msg(t.review.approvedMsg);
  }
  function say(txt, l) {
    if (!window.speechSynthesis) return msg(t.editor.ttsUnsupported);
    if (speechSynthesis.speaking) return speechSynthesis.cancel();
    let s = new SpeechSynthesisUtterance(txt);
    s.lang = l;
    s.onerror = () => msg(t.editor.ttsFailed);
    speechSynthesis.speak(s);
  }
  const link = (i) => {
    let I = icons[i];
    return (
      <button key={i} className={page == i ? "on" : ""} onClick={() => go(i)}>
        <I size={19} />
        {nav[i]}
        {i === 5 && active && <i />}
      </button>
    );
  };
  const add = () => {
    pick({});
    selectFiles([]);
    show(page == 1 ? "upload" : "pair");
  };
  const data =
    [[], db.books, db.glossary, db.tm, db.translations, db.jobs][page] || [];
  const pg = item.pages?.[num];
  const choose = (n) => {
    sn(n);
    se(item.pages[n].body);
  };
  const actions = (x, k) => (
    <Btn
      title={t.lists.delete}
      icon={Trash2}
      action={safe(async () => {
        if (confirm(t.lists.confirmDelete)) {
          await api(k + "/" + x.id, undefined, "DELETE");
          si(null);
          await load();
        }
      })}
    />
  );
  const pageName = [t.pageTitleMain, ...nav.slice(1)][page];
  const cards = ["lib", "dict", "memory"].map((img, i) => (
    <button key={i} className="card" onClick={() => go(i + 1)}>
      <img src={"/" + img + ".webp"} alt="" />
      <div>
        <b>{nav[i + 1]}</b>
        <small>
          {
            [
              t.quick.books(db.books.length),
              t.quick.terms(db.glossary.length),
              t.quick.tm(db.tm.length),
            ][i]
          }
        </small>
      </div>
      {uiLang === "ar" ? <ChevronLeft size={18} /> : <ChevronRight size={18} />}
    </button>
  ));
  const referenceList = (a) =>
    a.map((r) => (
      <article key={r.id}>
        <b>
          {r.title} · {r.author} {r.chapter} · {t.review.page(r.page)}
        </b>
        <p>{r.text}</p>
        <small>
          {t.review.similarity(Math.round(r.score * 100))} · {r.id}
        </small>
      </article>
    ));

  const modalTitle =
    {
      library: t.modals.refLibrary,
      retrieval: t.modals.retrievalSettings,
      results: t.modals.retrievalResults,
      notifications: t.modals.notifications,
      export: t.modals.exportTitle,
      account: t.account.account,
      login: t.account.signIn,
      register: t.account.signUp,
      upload: t.modals.uploadTitle,
      reviewBook: t.modals.reviewBook,
      bulk: t.lists.bulkModal,
      pair: item.id
        ? t.lists.edit
        : page == 2
          ? t.lists.addTerm
          : t.lists.addTm,
    }[modal] || modal;

  return (
    <div
      className={
        "app " +
        (light ? "light " : "dark ") +
        (menu ? "menu " : "") +
        (uiLang === "en" ? "ltr" : "rtl")
      }
      dir={uiLang === "ar" ? "rtl" : "ltr"}
    >
      <div className="shade" onClick={() => sm(false)} />
      <aside>
        <div className="row drawerHead">
          <Logo uiLang={uiLang} />
          <Btn icon={X} title={t.modals.close} action={() => sm(false)} />
        </div>
        <div className="section">{t.sections.workspace}</div>
        {[0, 8, 1, 2, 3].map(link)}
        <div className="section">{t.sections.activity}</div>
        {[4, 5].map(link)}
        <div className="spacer" />
        {link(6)}
        {link(7)}
        <button
          className="account"
          onClick={() => show(me.email ? "account" : "login")}
        >
          <span className="avatar">
            {me.email?.[0]?.toUpperCase() || <UserRound size={20} />}
          </span>
          <div>
            {me.email?.split("@")[0] || t.account.guest}
            <small>{me.email || t.account.signIn}</small>
          </div>
          {uiLang === "ar" ? (
            <ChevronLeft size={17} />
          ) : (
            <ChevronRight size={17} />
          )}
        </button>
      </aside>

      <main>
        <div className="studioShell">
          <header>
            <Btn
              icon={LayoutGrid}
              title={t.header.menu}
              action={() => sm(!menu)}
            />
            <button className="brandLink" onClick={() => go(0)}>
              <Logo uiLang={uiLang} />
            </button>
            <nav className="topNav" aria-label={t.sections.workspace}>
              {t.topLinks.map((i) => (
                <button
                  key={i}
                  className={page === i ? "on" : ""}
                  onClick={() => go(i)}
                >
                  {nav[i]}
                </button>
              ))}
            </nav>
            <div className="spacer" />
            <button className="job" onClick={() => go(5)}>
              <span className="dot" />
              {active ? t.header.activeJob : t.header.noJobs}
            </button>
            <button
              className="langBtn"
              title={t.header.langTitle}
              onClick={() => setUiLang(uiLang === "ar" ? "en" : "ar")}
            >
              <Globe size={15} />
              <span>{t.header.langSwitch}</span>
            </button>
            <Btn
              icon={light ? Moon : Sun}
              title={t.header.theme}
              action={() => setLight(!light)}
            />
            <Btn
              icon={Bell}
              title={t.header.notifications}
              action={() => show("notifications")}
            />
            <button
              className="topAvatar"
              title={me.email || t.account.signIn}
              onClick={() => show(me.email ? "account" : "login")}
            >
              {me.email?.[0]?.toUpperCase() || <UserRound size={17} />}
            </button>
          </header>

          <div className="content">
            {page === 8 ? (
              <Volumes
                {...{
                  db,
                  me,
                  api,
                  load,
                  styles,
                  labels,
                  msg,
                  referenceList,
                  faith,
                  setFaith,
                  lang,
                  style,
                  ids,
                  top,
                  volumeId,
                  focusVolume,
                  go,
                  uiLang,
                }}
              />
            ) : page == 0 ? (
              <>
                <section className="hero-showcase">
                  <div className="hero-atmosphere" />
                  <div className="hero-body">
                    <div className="hero-copy">
                      <div className="hero-eyebrow">
                        <span className="gold-rule" />
                        <span>{t.hero.eyebrow}</span>
                      </div>
                      <h1>
                        <span className="gold-title">
                          {t.hero.headlineGold}
                        </span>
                        <span className="white-title">
                          {t.hero.headlineWhite}
                        </span>
                      </h1>
                      <p>{t.hero.desc}</p>
                      <div className="hero-actions">
                        <button
                          className="primary"
                          onClick={() => {
                            editorRef.current?.scrollIntoView({
                              behavior: "smooth",
                            });
                            src.current?.focus();
                          }}
                        >
                          <Sparkles size={17} />
                          {t.hero.ctaHex}
                        </button>
                        <button className="control" onClick={() => go(8)}>
                          <BookMarked size={17} />
                          {t.hero.ctaBook}
                        </button>
                      </div>
                    </div>

                    <div className="hero-mosaic">
                      <div
                        className="hex hex-sm hex-top"
                        onClick={() => go(1)}
                        title={nav[1]}
                      >
                        <img src="/lib.webp" alt={nav[1]} />
                        <span>{nav[1]}</span>
                      </div>
                      <div
                        className="hex hex-sm hex-mid"
                        onClick={() => go(2)}
                        title={nav[2]}
                      >
                        <img src="/dict.webp" alt={nav[2]} />
                        <span>{nav[2]}</span>
                      </div>
                      <div
                        className="hex hex-lg hex-main"
                        onClick={() => {
                          editorRef.current?.scrollIntoView({
                            behavior: "smooth",
                          });
                          src.current?.focus();
                        }}
                      >
                        <img src="/book.webp" alt={t.brandMain} />
                      </div>
                      <button
                        className="hex hex-cta"
                        onClick={() => {
                          editorRef.current?.scrollIntoView({
                            behavior: "smooth",
                          });
                          src.current?.focus();
                        }}
                      >
                        <Play size={16} fill="currentColor" />
                        <b>{t.hero.ctaHex}</b>
                      </button>
                      <div
                        className="hex hex-sm hex-bot"
                        onClick={() => go(3)}
                        title={nav[3]}
                      >
                        <img src="/memory.webp" alt={nav[3]} />
                        <span>{nav[3]}</span>
                      </div>
                      <div
                        className="hex hex-sm hex-side"
                        onClick={() => go(8)}
                        title={nav[8]}
                      >
                        <img src="/volumes.webp" alt={nav[8]} />
                        <span>{nav[8]}</span>
                      </div>
                    </div>
                  </div>

                  <div className="hero-strip">
                    <span className="strip-arrows" aria-hidden="true">
                      <ChevronLeft size={15} />
                      <ChevronRight size={15} />
                    </span>
                    <button onClick={() => go(1)}>{nav[1]}</button>
                    <button onClick={() => go(2)}>{nav[2]}</button>
                    <button onClick={() => go(3)}>{nav[3]}</button>
                    <button onClick={() => go(8)}>{nav[8]}</button>
                    <button onClick={() => go(4)}>{nav[4]}</button>
                    <button onClick={() => go(7)}>{nav[7]}</button>
                  </div>
                </section>

                <section
                  ref={editorRef}
                  className={"editor " + (full ? "full" : "")}
                >
                  <div className="languages">
                    <div>
                      <img
                        className="flag"
                        alt=""
                        src={lang == "en" ? "/gb.svg" : "/es.svg"}
                      />{" "}
                      <label>
                        {lang == "en" ? t.editor.en : t.editor.es}
                        <ChevronDown size={16} />
                        <select
                          aria-label={t.editor.sourceLabel}
                          value={lang}
                          disabled={busy}
                          onChange={(e) => {
                            sl(e.target.value);
                            change("");
                          }}
                        >
                          <option value="en">{t.editor.en}</option>
                          <option value="es">{t.editor.es}</option>
                        </select>
                      </label>
                    </div>
                    <span className="arrow">
                      {uiLang === "ar" ? (
                        <ArrowLeft size={19} />
                      ) : (
                        <ArrowRight size={19} />
                      )}
                    </span>
                    <div>
                      <img className="flag" alt="" src="/sa.svg" />
                      {t.editor.arTarget}
                      <div className="spacer" />
                      <Btn
                        title={t.editor.expand}
                        icon={full ? Minimize2 : Maximize2}
                        action={() => sf(!full)}
                      />
                    </div>
                  </div>
                  <div className="fields">
                    <div className="field">
                      <textarea
                        ref={src}
                        dir="ltr"
                        lang={lang}
                        value={text}
                        disabled={busy}
                        onChange={(e) => change(e.target.value)}
                        maxLength={5000}
                        placeholder={
                          lang == "en"
                            ? t.editor.placeholderEn
                            : t.editor.placeholderEs
                        }
                        onKeyDown={(e) => {
                          if (e.ctrlKey && e.key == "Enter") run();
                        }}
                      />
                      {!text && (
                        <button
                          className="paste"
                          onClick={async () => {
                            try {
                              change(
                                (await navigator.clipboard.readText()).slice(
                                  0,
                                  5000,
                                ),
                              );
                            } catch {
                              src.current?.focus();
                              msg(t.editor.pasteHint);
                            }
                          }}
                        >
                          <ClipboardPaste size={17} />
                          {t.editor.paste}
                        </button>
                      )}
                      {!text && (
                        <button
                          className="paste whole"
                          onClick={() => go(8)}
                        >
                          <BookMarked size={17} />
                          {t.editor.wholeBook}
                        </button>
                      )}
                      <div className="bar">
                        <Btn
                          icon={Volume2}
                          title={t.editor.listen}
                          disabled={!text}
                          action={() => say(text, lang)}
                        />
                        {text && !busy && (
                          <Btn
                            icon={X}
                            title={t.editor.clear}
                            action={() => change("")}
                          />
                        )}
                        <div className="spacer" />
                        <small dir="ltr">
                          {text.length.toLocaleString("en")} / 5,000
                        </small>
                      </div>
                    </div>
                    <div className="field output">
                      <textarea
                        dir="rtl"
                        value={target}
                        readOnly={!res}
                        onChange={(e) => output(e.target.value)}
                        placeholder={
                          busy
                            ? t.editor.outputBusy
                            : error
                              ? ""
                              : t.editor.outputIdle
                        }
                      />
                      {error && <p className="error">{error}</p>}
                      <div className="bar">
                        <Btn
                          icon={Volume2}
                          title={t.editor.listenAr}
                          disabled={!target}
                          action={() => say(target, "ar")}
                        />
                        <div className="spacer" />
                        <Btn
                          icon={Copy}
                          title={t.editor.copy}
                          disabled={!target}
                          action={safe(async () => {
                            await navigator.clipboard.writeText(target);
                            msg(t.editor.copied);
                          })}
                        />
                        <Btn
                          icon={Download}
                          title={t.editor.export}
                          disabled={!target}
                          action={() => show("export")}
                        />
                      </div>
                    </div>
                  </div>
                  <footer>
                    <button
                      className="control"
                      onClick={() => show("library")}
                    >
                      <LibraryBig size={18} />
                      {ids === null
                        ? t.editor.allLibrary
                        : ids.length
                          ? t.editor.booksCount(ids.length)
                          : t.editor.noRefs}
                      <ChevronDown size={15} />
                    </button>
                    <label className="control">
                      <Feather size={18} />
                      {t.styles[style] || style}
                      <ChevronDown size={15} />
                      <select
                        aria-label={t.editor.styleLabel}
                        value={style}
                        onChange={(e) => ss(e.target.value)}
                      >
                        {styles.map((x) => (
                          <option key={x} value={x}>
                            {t.styles[x] || x}
                          </option>
                        ))}
                      </select>
                    </label>
                    <TheologySwitch
                      enabled={faith}
                      change={setFaith}
                      disabled={busy}
                      compact
                      uiLang={uiLang}
                    />
                    <button
                      className="control tune"
                      title={t.editor.tuneTitle}
                      onClick={() => show("retrieval")}
                    >
                      <SlidersHorizontal size={18} />
                    </button>
                    <div className="spacer" />
                    <button
                      className="primary translate"
                      disabled={busy}
                      onClick={run}
                    >
                      {busy ? (
                        <LoaderCircle className="spin" />
                      ) : (
                        <Sparkles size={20} />
                      )}{" "}
                      {busy ? t.editor.translating : t.editor.translate}
                    </button>
                  </footer>
                </section>

                {res && (
                  <section className="panel">
                    <div className="row">
                      <b>{t.review.title}</b>
                      <div className="spacer" />
                      <button
                        className="control"
                        onClick={safe(() =>
                          save().then(() => msg(t.review.saved)),
                        )}
                      >
                        {t.review.save}
                      </button>
                      <button
                        className="primary"
                        onClick={safe(() => save(true))}
                      >
                        <Check size={18} />
                        {t.review.approve}
                      </button>
                    </div>
                    <p>
                      {res.model} ·{" "}
                      {res.approved
                        ? t.review.approvedTag
                        : t.review.draftTag}{" "}
                      · {t.review.chunksCount(res.retrieved_chunks.length)}
                    </p>
                    {res.notes.map((n) => (
                      <p className="warn" key={n}>
                        {n}
                      </p>
                    ))}
                    {["glossary_used", "tm_used"].map((k) =>
                      Object.entries(res[k]).map(([s, val]) => (
                        <p key={s}>
                          {k == "tm_used"
                            ? t.review.memory
                            : t.review.glossary}
                          : {s} ← {String(val)}
                        </p>
                      )),
                    )}
                    <TheologyReview
                      key={res.id}
                      result={res}
                      {...{ api, load, msg }}
                      uiLang={uiLang}
                    />
                    {res.style_memory && (
                      <section className="stylelink">
                        <b>{t.review.styleTitle}</b>
                        <small>
                          {res.style_memory.cadence}
                          {res.style_memory.average_words &&
                            ` · ${t.review.avgWords(res.style_memory.average_words)}`}
                        </small>
                        {res.style_memory.phrases?.length > 0 && (
                          <small>
                            {t.review.phrases}:{" "}
                            {res.style_memory.phrases.join(" · ")}
                          </small>
                        )}
                        {res.style_memory.patterns?.map((p) => (
                          <small key={p.form}>
                            {p.kind}: {p.form} ({p.title} ·{" "}
                            {t.review.page(p.page)})
                          </small>
                        ))}
                      </section>
                    )}
                    {referenceList(res.retrieved_chunks)}
                  </section>
                )}

                <h3>{t.quick.title}</h3>
                <div className="cards">{cards}</div>

                <PdfToWordCard uiLang={uiLang} />
              </>
            ) : (
              <>
                <div className="row title">
                  <h2>{pageName}</h2>
                  <div className="spacer" />
                  {(page == 2 || page == 3) && (
                    <button
                      className="control"
                      onClick={() => {
                        setBulkText("");
                        setBulkLang(lang);
                        setBulkBook("");
                        show("bulk");
                      }}
                    >
                      <UploadCloud size={18} />
                      {t.lists.bulkImport}
                    </button>
                  )}
                  {page < 4 && (
                    <button className="primary" onClick={add}>
                      <Plus size={18} />
                      {page == 1
                        ? t.lists.addBook
                        : page == 2
                          ? t.lists.addTerm
                          : t.lists.addTm}
                    </button>
                  )}
                </div>
                {page < 6 && (
                  <section className="panel">
                    {page < 5 && (
                      <input
                        placeholder={t.lists.search}
                        value={filter}
                        onChange={(e) => query(e.target.value)}
                      />
                    )}
                    {!data.length && (
                      <div className="empty">
                        {page < 4 ? (
                          <img
                            src={
                              "/" +
                              ["", "lib", "dict", "memory"][page] +
                              ".webp"
                            }
                            alt=""
                          />
                        ) : (
                          <History />
                        )}
                        <h3>{t.lists.empty[page]}</h3>
                        <button
                          className="control"
                          onClick={page < 4 ? add : () => go(0)}
                        >
                          {page < 4
                            ? t.lists.addNow
                            : t.lists.startTranslating}
                        </button>
                      </div>
                    )}
                    {data
                      .filter((x) =>
                        JSON.stringify(x)
                          .toLowerCase()
                          .includes(filter.toLowerCase()),
                      )
                      .map((x) => (
                        <article key={x.id}>
                          {page == 1 ? (
                            <div className="row">
                              <BookMarked />
                              <div className="spacer">
                                <b>{x.title}</b>
                                <small>
                                  {x.author} · {x.count} · {labels[x.status]}
                                </small>
                                {x.style_memory && (
                                  <details className="bookstyle">
                                    <summary>
                                      {t.lists.styleSummary(
                                        x.style_memory.patterns.length,
                                      )}
                                    </summary>
                                    <small>
                                      {t.lists.styleStats(
                                        x.style_memory.sentences,
                                        Math.round(
                                          x.style_memory.words /
                                            Math.max(
                                              1,
                                              x.style_memory.sentences,
                                            ),
                                        ),
                                      )}
                                    </small>
                                    <div className="forms">
                                      {x.style_memory.patterns.map((p) => (
                                        <span key={p.form}>
                                          {p.form} · {t.review.page(p.page)} ·{" "}
                                          {t.lists.times(p.count)}
                                        </span>
                                      ))}
                                    </div>
                                  </details>
                                )}
                              </div>
                              <button
                                className="control"
                                disabled={x.status == "processing"}
                                onClick={safe(async () => {
                                  let b = await api("books/" + x.id);
                                  pick(b);
                                  sn(0);
                                  se(b.pages[0]?.body || "");
                                  show("reviewBook");
                                })}
                              >
                                {t.lists.reviewBtn}
                              </button>
                              {actions(x, "books")}
                            </div>
                          ) : page < 4 ? (
                            <div className="row">
                              <div className="spacer">
                                <b dir="auto">{x.source}</b>
                                <p>{x.target}</p>
                                <small>
                                  {x.lang} ·{" "}
                                  {db.books.find((b) => b.id == x.book)?.title ||
                                    t.lists.allBooks}
                                </small>
                              </div>
                              <Btn
                                icon={Pencil}
                                title={t.lists.edit}
                                action={() => {
                                  pick(x);
                                  show("pair");
                                }}
                              />
                              {actions(x, kind)}
                            </div>
                          ) : page == 4 ? (
                            <button
                              className="history"
                              onClick={() => {
                                opened(x);
                                go(0);
                              }}
                            >
                              <b dir="ltr">{x.text}</b>
                              <p>{x.translation}</p>
                              <small>
                                {x.approved ? t.lists.approved : t.lists.draft}{" "}
                                · {t.lists.openTranslation}
                              </small>
                            </button>
                          ) : (
                            <>
                              <div className="row">
                                <b>
                                  {x.kind == "translation"
                                    ? t.lists.jobText
                                    : x.kind === "volume"
                                      ? t.lists.jobVolume +
                                        " · " +
                                        (db.volumes.find((v) => v.id === x.id)
                                          ?.title || "")
                                      : t.lists.jobBook}
                                </b>
                                <div className="spacer" />
                                {labels[x.status]} · {x.progress}%
                                {(x.status == "done" ||
                                  x.kind === "volume") && (
                                  <button
                                    className="control"
                                    onClick={safe(async () => {
                                      if (x.kind == "translation") {
                                        opened(
                                          await api(
                                            "translations/" + x.result,
                                          ),
                                        );
                                        go(0);
                                      } else if (x.kind === "volume") {
                                        focusVolume(x.id);
                                        go(8);
                                      } else go(1);
                                    })}
                                  >
                                    {t.lists.open}
                                  </button>
                                )}
                              </div>
                              <progress max={100} value={x.progress} />
                              <p className="error">{x.error}</p>
                            </>
                          )}
                        </article>
                      ))}
                  </section>
                )}
                {page == 6 && (
                  <section className="panel">
                    <p>
                      {t.settings.provider}:{" "}
                      {me.provider == "local"
                        ? t.settings.local
                        : me.provider == "external"
                          ? t.settings.external
                          : t.settings.none}
                    </p>
                    <p>{t.settings.refsCount(top)}</p>
                    <input
                      type="range"
                      min={1}
                      max={25}
                      value={top}
                      onChange={(e) => sk(+e.target.value)}
                    />
                    <div className="row">
                      <button
                        className="control"
                        onClick={() => setLight(!light)}
                      >
                        {t.settings.toggleTheme}
                      </button>
                      <button
                        className="control"
                        onClick={() =>
                          setUiLang(uiLang === "ar" ? "en" : "ar")
                        }
                      >
                        <Globe size={16} />
                        {t.header.langSwitch}
                      </button>
                    </div>
                  </section>
                )}
                {page == 7 && (
                  <section className="panel">
                    <h3>{t.help.heading}</h3>
                    {t.help.steps.map((s, idx) => (
                      <p key={idx}>{s}</p>
                    ))}
                  </section>
                )}
              </>
            )}
          </div>
        </div>
      </main>

      {modal && (
        <div
          className="overlay"
          onMouseDown={(e) => {
            if (e.target == e.currentTarget) show("");
          }}
        >
          <div
            role="dialog"
            className={"modal " + (modal == "reviewBook" ? "review" : "")}
          >
            <div className="row">
              <h3>{modalTitle}</h3>
              <div className="spacer" />
              <Btn icon={X} title={t.modals.close} action={() => show("")} />
            </div>
            {modal == "library" ? (
              <>
                <button className="control" onClick={() => si(null)}>
                  {t.editor.allLibrary} {ids === null && "✓"}
                </button>
                <button className="control" onClick={() => si([])}>
                  {t.editor.noRefs} {ids?.length === 0 && "✓"}
                </button>
                {db.books.map((x) => (
                  <label className="row" key={x.id}>
                    <input
                      type="checkbox"
                      checked={!!ids?.includes(x.id)}
                      onChange={(e) =>
                        si(
                          e.target.checked
                            ? [...(ids || []), x.id]
                            : ids.filter((y) => y != x.id),
                        )
                      }
                    />
                    {x.title} · {labels[x.status]}
                  </label>
                ))}
                <button
                  className="control"
                  onClick={() => {
                    go(1);
                    selectFiles([]);
                    show("upload");
                  }}
                >
                  <Plus size={16} />
                  {t.lists.addBook}
                </button>
                <button className="primary" onClick={() => show("")}>
                  {t.modals.done}
                </button>
              </>
            ) : modal == "retrieval" ? (
              <>
                <p>{t.settings.refsCount(top)}</p>
                <input
                  type="range"
                  min={1}
                  max={25}
                  value={top}
                  onChange={(e) => sk(+e.target.value)}
                />
                <label>
                  {t.modals.goalLabel}
                  <textarea
                    rows={3}
                    placeholder={t.modals.goalPlaceholder}
                    value={bookGoal}
                    onChange={(e) => setBookGoal(e.target.value)}
                  />
                </label>
                <button
                  className="control"
                  disabled={!text}
                  onClick={safe(async () => {
                    preview(await api("retrieve", request));
                    show("results");
                  })}
                >
                  <Search size={17} />
                  {t.modals.testRetrieval}
                </button>
                <button className="primary" onClick={() => show("")}>
                  {t.modals.done}
                </button>
              </>
            ) : modal == "results" ? (
              refs.length ? (
                referenceList(refs)
              ) : (
                t.modals.noMatch
              )
            ) : modal == "notifications" ? (
              <>
                <p>
                  {db.jobs[0]
                    ? labels[db.jobs[0].status] + " " + db.jobs[0].error
                    : t.modals.noNotifications}
                </p>
                <button className="control" onClick={() => go(5)}>
                  {t.modals.allJobs}
                </button>
              </>
            ) : modal == "export" ? (
              ["docx", "txt", "json"].map((f) => (
                <button
                  className="control"
                  key={f}
                  onClick={safe(async () => {
                    if (target !== res.translation) await save();
                    await downloadFile(
                      base + "export/" + res.id + "?format=" + f,
                    );
                    show("");
                  })}
                >
                  <Download size={17} />
                  {f.toUpperCase()}
                </button>
              ))
            ) : modal == "account" ? (
              <>
                <p>{me.email}</p>
                <button
                  className="primary"
                  onClick={safe(async () => {
                    await api("auth/logout", {});
                    location.reload();
                  })}
                >
                  {t.account.logout}
                </button>
              </>
            ) : modal == "login" || modal == "register" ? (
              <form
                onSubmit={safe(async (e) => {
                  e.preventDefault();
                  await api(
                    "auth/" + modal,
                    Object.fromEntries(new FormData(e.target)),
                  );
                  location.reload();
                })}
              >
                <small>{t.account.guestNote}</small>
                <input
                  type="email"
                  name="email"
                  placeholder={t.account.email}
                  required
                />
                <input
                  type="password"
                  name="password"
                  placeholder={t.account.password}
                  minLength={8}
                  required
                />
                <button className="primary">{modalTitle}</button>
                <button
                  type="button"
                  onClick={() =>
                    show(modal == "login" ? "register" : "login")
                  }
                >
                  {modal == "login" ? t.account.signUp : t.account.signIn}
                </button>
              </form>
            ) : modal == "upload" ? (
              <form
                onSubmit={safe(async (e) => {
                  e.preventDefault();
                  if (!files.length) return msg(t.modals.pickFile);
                  const meta = Object.fromEntries(new FormData(e.target));
                  for (const f of files) {
                    const form = new FormData();
                    if (files.length === 1 && meta.title)
                      form.set("title", String(meta.title));
                    if (meta.author) form.set("author", String(meta.author));
                    if (meta.genre) form.set("genre", String(meta.genre));
                    form.set("file_in", f);
                    await api("books/upload", form);
                  }
                  show("");
                  await load();
                  msg(t.modals.uploadStarted(files.length));
                })}
              >
                <label
                  className="drop"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    selectFiles(Array.from(e.dataTransfer.files || []));
                  }}
                >
                  <UploadCloud />
                  {files.length > 1
                    ? t.modals.multiSelected(files.length)
                    : files[0]?.name || t.modals.dropPrompt}
                  <small>{t.modals.dropSub}</small>
                  <input
                    hidden
                    multiple
                    type="file"
                    accept=".pdf,.docx,.txt,.jpg,.jpeg,.png,.tif,.tiff"
                    onChange={(e) =>
                      selectFiles(Array.from(e.target.files || []))
                    }
                  />
                </label>
                {files.length <= 1 && (
                  <input name="title" placeholder={t.modals.bookTitle} />
                )}
                <input name="author" placeholder={t.modals.author} />
                <input name="genre" placeholder={t.modals.genre} />
                <button className="primary">{t.modals.uploadAndIndex}</button>
              </form>
            ) : modal == "bulk" ? (
              <form
                onSubmit={safe(async (e) => {
                  e.preventDefault();
                  const r = await api(kind + "/bulk", {
                    text: bulkText,
                    lang: bulkLang,
                    book: bulkBook,
                  });
                  show("");
                  await load();
                  msg(t.modals.bulkResult(r.added, r.skipped));
                })}
              >
                <small>{t.modals.bulkHint}</small>
                <select
                  value={bulkLang}
                  onChange={(e) => setBulkLang(e.target.value)}
                >
                  <option value="en">{t.editor.en}</option>
                  <option value="es">{t.editor.es}</option>
                </select>
                <textarea
                  required
                  rows={8}
                  dir="auto"
                  placeholder={"grace | النعمة\ncovenant | العهد"}
                  value={bulkText}
                  onChange={(e) => setBulkText(e.target.value)}
                />
                <label className="control">
                  <UploadCloud size={17} />
                  {t.modals.bulkPickFile}
                  <input
                    hidden
                    type="file"
                    accept=".txt,.csv,.tsv"
                    onChange={async (e) => {
                      const f = e.target.files?.[0];
                      if (f) setBulkText(await f.text());
                    }}
                  />
                </label>
                <select
                  value={bulkBook}
                  onChange={(e) => setBulkBook(e.target.value)}
                >
                  <option value="">{t.lists.allBooks}</option>
                  {db.books.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.title}
                    </option>
                  ))}
                </select>
                <button className="primary">{t.modals.importBtn}</button>
              </form>
            ) : modal == "reviewBook" ? (
              pg ? (
                <>
                  <select value={num} onChange={(e) => choose(+e.target.value)}>
                    {item.pages.map((p, i) => (
                      <option value={i} key={i}>
                        {t.modals.pageOption(p.num, !!p.approved)}
                      </option>
                    ))}
                  </select>
                  {pg.confidence !== null && (
                    <small>{t.modals.ocrConf(pg.confidence)}</small>
                  )}
                  <div className="reviewPages">
                    {!["docx", "txt"].includes(item.ext) && (
                      <Preview
                        alt={t.volumes.viewOriginalPage}
                        src={base + "books/" + item.id + "/preview/" + pg.num}
                      />
                    )}
                    <textarea
                      dir="rtl"
                      rows={12}
                      value={edit}
                      onChange={(e) => se(e.target.value)}
                    />
                  </div>
                  <button
                    className="primary"
                    onClick={safe(async () => {
                      await api(
                        `books/${item.id}/pages/${pg.id}`,
                        { text: edit },
                        "PATCH",
                      );
                      show("");
                      await load();
                    })}
                  >
                    {t.modals.approveReindex}
                  </button>
                </>
              ) : (
                t.modals.noPages
              )
            ) : (
              <form
                onSubmit={safe(async (e) => {
                  e.preventDefault();
                  await api(
                    kind + (item.id ? "?id=" + item.id : ""),
                    Object.fromEntries(new FormData(e.target)),
                  );
                  show("");
                  await load();
                })}
              >
                <select name="lang" defaultValue={item.lang || lang}>
                  <option value="en">{t.editor.en}</option>
                  <option value="es">{t.editor.es}</option>
                </select>
                <textarea
                  required
                  name="source"
                  dir="ltr"
                  placeholder={t.modals.sourceText}
                  defaultValue={item.source}
                />
                <textarea
                  required
                  name="target"
                  dir="rtl"
                  placeholder={t.modals.targetArabic}
                  defaultValue={item.target}
                />
                <select name="book" defaultValue={item.book}>
                  <option value="">{t.lists.allBooks}</option>
                  {db.books.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.title}
                    </option>
                  ))}
                </select>
                <button className="primary">{t.modals.saveBtn}</button>
              </form>
            )}
          </div>
        </div>
      )}
      {toast && (
        <div role="alert" className="toast">
          {toast}
        </div>
      )}
    </div>
  );
}
function PdfToWordCard({ uiLang }: { uiLang: UiLang }) {
  const ar = uiLang === "ar";
  const [pdfFile, setPdfFile] = state<File | null>(null);
  const [ocrMode, setOcrMode] = state<"local" | "cloud">("local");
  const [ocrLang, setOcrLang] = state<OcrLang>("ara");
  const [forceOcr, setForceOcr] = state(false);
  const [busy, setBusy] = state(false);
  const [status, setStatus] = state("");
  const [pct, setPct] = state(0);
  const [err, setErr] = state("");
  const [doneUrl, setDoneUrl] = state("");
  const [doneName, setDoneName] = state("");
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  function pick(f?: File | null) {
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".pdf")) {
      setErr(ar ? "يرجى اختيار ملف PDF فقط" : "Please choose a PDF file");
      return;
    }
    setPdfFile(f);
    setErr("");
    setStatus("");
    setPct(0);
    if (doneUrl) {
      URL.revokeObjectURL(doneUrl);
      setDoneUrl("");
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  async function convert() {
    if (!pdfFile || busy) return;
    setBusy(true);
    setErr("");
    setPct(3);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      if (ocrMode === "local") {
        setStatus(ar ? "جاري تجهيز محرّك الـ OCR المحلي في المتصفح..." : "Loading local browser OCR engine...");
        const res = await extractPdfInBrowser(pdfFile, {
          forceOcr,
          lang: ocrLang,
          signal: ctrl.signal,
          onProgress: (p) => {
            const ratio = p.total ? p.done / p.total : 0;
            setPct(Math.max(5, Math.min(92, Math.round(5 + ratio * 87))));
            if (p.phase === "loading") {
              setStatus(ar ? "جاري فتح ملف PDF على جهازك..." : "Opening PDF locally...");
            } else if (p.phase === "ocr") {
              setStatus(
                ar
                  ? `قراءة OCR محلي بدون حدود — صفحة ${Math.min(p.done + 1, p.total)} من ${p.total}...`
                  : `Local unlimited OCR — page ${Math.min(p.done + 1, p.total)} of ${p.total}...`,
              );
            } else {
              setStatus(
                ar
                  ? `استخراج النص — صفحة ${Math.min(p.done + 1, p.total)} من ${p.total}...`
                  : `Extracting text — page ${Math.min(p.done + 1, p.total)} of ${p.total}...`,
              );
            }
          },
        });

        setStatus(ar ? "جاري إنشاء ملف Word (.docx)..." : "Building Word (.docx) document...");
        setPct(95);
        const fname = pdfFile.name.replace(/\.pdf$/i, "");
        const dlRes = await fetch(`${base}pdf2word/build`, {
          method: "POST",
          headers: {
            "x-tarjuman": "1",
            "Content-Type": "application/json",
            ...guestHeaders(),
          },
          body: JSON.stringify({ filename: fname, pages: res.pages }),
        });
        if (!dlRes.ok) {
          let detail = ar ? "تعذّر إنشاء ملف Word" : "Failed to build Word file";
          try {
            const j = await dlRes.json();
            if (typeof j.detail === "string") detail = j.detail;
          } catch {}
          throw Error(detail);
        }
        const blob = await dlRes.blob();
        const url = URL.createObjectURL(blob);
        const outName = fname + ".docx";
        setDoneUrl(url);
        setDoneName(outName);
        setPct(100);
        setStatus(
          ar
            ? `تم التحويل بنجاح محليًا (${res.totalPages} صفحة${res.ocrPages > 0 ? ` — منها ${res.ocrPages} صفحة OCR` : ""})`
            : `Converted locally (${res.totalPages} pages${res.ocrPages > 0 ? ` — ${res.ocrPages} OCR` : ""})`,
        );
        const a = document.createElement("a");
        a.href = url;
        a.download = outName;
        document.body.append(a);
        a.click();
        a.remove();
        return;
      }

      setStatus(ar ? "جاري رفع وفحص صفحات الملف..." : "Uploading and scanning PDF pages...");
      const form = new FormData();
      form.append("file_in", pdfFile);
      form.append("force_ocr", forceOcr ? "1" : "0");
      const init = await api("pdf2word/init", form);
      const total = Number(init.total_pages || 1);
      let ocrPages = 0;
      let start = 0;
      while (start < total) {
        if (ctrl.signal.aborted) throw Error(ar ? "تم إيقاف العملية" : "Cancelled");
        setStatus(
          ar
            ? `جاري قراءة الصفحات (${start + 1} من ${total})${forceOcr ? " — OCR سحابي" : ""}...`
            : `Extracting pages (${start + 1} of ${total})${forceOcr ? " — Cloud OCR" : ""}...`,
        );
        const bf = new FormData();
        bf.append("start", String(start));
        bf.append("count", forceOcr ? "1" : "15");
        let r: any;
        try {
          r = await api(`pdf2word/${init.doc_id}/batch`, bf);
        } catch (e: any) {
          if (e?.status === 429) {
            const waitSec = Math.max(5, Math.min(Math.ceil(e.retryAfter || 15), 65));
            for (let s = waitSec; s > 0; s--) {
              if (ctrl.signal.aborted) throw Error(ar ? "تم إيقاف العملية" : "Cancelled");
              setStatus(
                ar
                  ? `حد السرعة المؤقت في المزوّد — استكمال تلقائي خلال ${s} ثانية (الصفحة ${start + 1} من ${total})...`
                  : `Provider rate limit — auto-resuming in ${s}s (page ${start + 1} of ${total})...`,
              );
              await new Promise((ok) => setTimeout(ok, 1000));
            }
            continue;
          }
          throw e;
        }
        ocrPages = Number(r.ocr_done || 0);
        const next = Number(r.next || start + 1);
        start = next > start ? next : start + 1;
        setPct(10 + Math.round((80 * Number(r.done || start)) / total));
        if (r.used_ocr && start < total) {
          await new Promise((ok) => setTimeout(ok, 1200));
        }
      }

      setStatus(ar ? "جاري إنشاء ملف Word (.docx)..." : "Building Word (.docx) document...");
      setPct(95);
      const res = await fetch(`${base}pdf2word/${init.doc_id}/download`, {
        headers: { "x-tarjuman": "1", ...guestHeaders() },
      });
      if (!res.ok) throw Error(ar ? "تعذّر تنزيل ملف Word" : "Failed to download Word file");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const outName = (init.filename || pdfFile.name.replace(/\.pdf$/i, "")) + ".docx";
      setDoneUrl(url);
      setDoneName(outName);
      setPct(100);
      setStatus(
        ar
          ? `تم التحويل بنجاح (${total} صفحة${ocrPages > 0 ? ` — منها ${ocrPages} صفحة OCR` : ""})`
          : `Converted successfully (${total} pages${ocrPages > 0 ? ` — ${ocrPages} OCR` : ""})`,
      );
      const a = document.createElement("a");
      a.href = url;
      a.download = outName;
      document.body.append(a);
      a.click();
      a.remove();
    } catch (e: any) {
      setErr(e?.message || (ar ? "تعذّر تحويل الملف" : "Conversion failed"));
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  }

  return (
    <section className="p2w-card">
      <div className="p2w-head">
        <div className="p2w-icon">
          <FileText size={22} />
        </div>
        <div>
          <h3>{ar ? "تحويل PDF إلى Word (مع OCR ذكي)" : "PDF to Word (Smart OCR)"}</h3>
          <small>
            {ar
              ? "ارفع أي ملف PDF — نصي أو مصوّر (Scanned) — ليقرأه الموقع ويكتبه في ملف Word قابل للتعديل بكل تفاصيله وتنسيقه."
              : "Upload any text or scanned PDF to extract its full text, headings, and tables into an editable Word (.docx) file."}
          </small>
        </div>
      </div>

      <div
        className="p2w-drop"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          pick(e.dataTransfer.files?.[0]);
        }}
        onClick={() => !busy && inputRef.current?.click()}
      >
        <UploadCloud size={22} />
        <span>
          {pdfFile
            ? `${pdfFile.name} (${(pdfFile.size / 1024 / 1024).toFixed(2)} MB)`
            : ar
              ? "اسحب ملف PDF هنا أو اضغط لاختيار ملف"
              : "Drop a PDF file here or click to browse"}
        </span>
        <input
          ref={inputRef}
          hidden
          type="file"
          accept=".pdf,application/pdf"
          onChange={(e) => pick(e.target.files?.[0])}
        />
      </div>

      <div className="p2w-controls">
        <div className="p2w-modes">
          <button
            type="button"
            className={"control" + (ocrMode === "local" ? " p2w-active" : "")}
            disabled={busy}
            onClick={() => setOcrMode("local")}
          >
            {ar ? "OCR محلي في المتصفح (مجاني وبدون حدود)" : "Local Browser OCR (Free & Unlimited)"}
          </button>
          <button
            type="button"
            className={"control" + (ocrMode === "cloud" ? " p2w-active" : "")}
            disabled={busy}
            onClick={() => setOcrMode("cloud")}
          >
            {ar ? "OCR سحابي (AI Vision)" : "Cloud AI Vision OCR"}
          </button>
        </div>

        {ocrMode === "local" && (
          <label className="p2w-lang">
            <span>{ar ? "لغة القراءة:" : "OCR Language:"}</span>
            <select
              value={ocrLang}
              disabled={busy}
              onChange={(e) => setOcrLang(e.target.value as OcrLang)}
            >
              <option value="ara">{ar ? "عربي فقط (الأفضل للكتب العربية)" : "Arabic only (Best for Arabic books)"}</option>
              <option value="ara+eng">{ar ? "عربي + إنجليزي" : "Arabic + English"}</option>
              <option value="eng">{ar ? "إنجليزي فقط" : "English only"}</option>
              <option value="spa">{ar ? "إسباني" : "Spanish"}</option>
            </select>
          </label>
        )}
      </div>

      {busy && (
        <div className="p2w-progress">
          <div className="p2w-bar">
            <div className="p2w-fill" style={{ width: `${pct}%` }} />
          </div>
          <small>{status}</small>
        </div>
      )}

      {!busy && status && !err && <div className="p2w-ok">{status}</div>}
      {err && <div className="p2w-err">{err}</div>}

      <label className="p2w-opt">
        <input
          type="checkbox"
          checked={forceOcr}
          disabled={busy}
          onChange={(e) => setForceOcr(e.target.checked)}
        />
        <span>
          {ar
            ? "قراءة كل الصفحات والصور بالـ OCR (مناسب للكتب المصوّرة أو الصفحات التي تحتوي على صور بنصوص)"
            : "Force OCR on all pages (best for scanned books or pages with embedded text images)"}
        </span>
      </label>

      <div className="p2w-actions">
        <button className="primary" disabled={!pdfFile || busy} onClick={convert}>
          {busy ? <LoaderCircle size={17} className="spin" /> : <Sparkles size={17} />}
          {busy
            ? ar
              ? "جاري التحويل..."
              : "Converting..."
            : ar
              ? "تحويل إلى Word"
              : "Convert to Word"}
        </button>
        {busy && (
          <button type="button" className="control" onClick={stop}>
            <X size={16} />
            {ar ? "إيقاف" : "Stop"}
          </button>
        )}
        {doneUrl && (
          <a className="control p2w-dl" href={doneUrl} download={doneName}>
            <Download size={16} />
            {ar ? "تنزيل ملف Word مرة أخرى" : "Download Word again"}
          </a>
        )}
      </div>
    </section>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
