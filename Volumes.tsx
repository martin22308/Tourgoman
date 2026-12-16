import React, { useState, useEffect, useRef } from "react";
import {
  FileText,
  Sparkles,
  Trash2,
  Pause,
  Play,
  BookOpen,
  Download,
  Check,
  ChevronLeft,
  ChevronRight,
  UploadCloud,
  Plus,
  LoaderCircle,
  X,
  BookMarked,
  BrainCircuit,
  Link2,
} from "lucide-react";
import "./volumes.css";
import { TheologySwitch, TheologyReview } from "./Theology";
import { downloadFile, Preview } from "./session";
import { I18N, UiLang } from "./i18n";

const running = (s) => ["running", "queued", "pausing"].includes(s);

function StyleLink({
  library,
  ids,
  enabled,
  toggle,
  go,
  uiLang = "ar" as UiLang,
}: {
  library: any[];
  ids: string[] | null;
  enabled: boolean;
  toggle?: (x: boolean) => void;
  go?: (x: number) => void;
  uiLang?: UiLang;
}) {
  const tv = I18N[uiLang].volumes;
  const picked = library.filter(
    (b) => b.style_memory && (!ids || ids.includes(b.id)),
  );
  const forms = Array.from(
    new Set<string>(
      picked.flatMap((b) => b.style_memory.patterns.map((x) => x.form)),
    ),
  );
  return (
    <section className="stylelink">
      <div className="row">
        <BrainCircuit size={20} />
        <b>{tv.styleTitle}</b>
        <div className="spacer" />
        {toggle ? (
          <button
            disabled={!picked.length}
            type="button"
            role="switch"
            aria-label={tv.styleSwitchAria}
            aria-checked={!!picked.length && enabled}
            onClick={() => toggle(!enabled)}
          >
            <span />
          </button>
        ) : (
          <small>{enabled && picked.length ? tv.linked : tv.unlinked}</small>
        )}
      </div>
      {!picked.length ? (
        <small>
          {ids?.length === 0 ? tv.needRefsEmpty : tv.noIndexedRefs}{" "}
          {go && (
            <button className="inline" onClick={() => go(1)}>
              {tv.openLibrary}
            </button>
          )}
        </small>
      ) : enabled ? (
        <>
          <small>{tv.styleDesc}</small>
          <details>
            <summary>{tv.linkedSummary(picked.length, forms.length)}</summary>
            {picked.map((b) => (
              <div className="stylerow" key={b.id}>
                <b>{b.title}</b>
                <small>
                  {tv.bookStats(
                    b.style_memory.sentences,
                    b.style_memory.patterns.length,
                  )}
                </small>
                <div className="forms">
                  {b.style_memory.patterns.map((x) => (
                    <span key={x.form} title={tv.pageNum(x.page)}>
                      {x.form} × {x.count}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </details>
        </>
      ) : (
        <small>{tv.styleDisabled}</small>
      )}
    </section>
  );
}

export default function Volumes({
  db,
  me,
  api,
  load,
  styles,
  labels,
  msg,
  lang,
  style,
  ids,
  top,
  referenceList,
  faith,
  setFaith,
  volumeId,
  focusVolume,
  go,
  uiLang = "ar" as UiLang,
}) {
  const tr = I18N[uiLang];
  const tv = tr.volumes;
  const [file, choose] = useState<File>(),
    [source, setSource] = useState(lang),
    [tone, setTone] = useState(style),
    [books, setBooks] = useState(ids),
    [useStyle, enableStyle] = useState(true),
    [binding, bind] = useState<any>(null),
    [k, setK] = useState(top),
    [goal, setGoal] = useState(""),
    [busy, wait] = useState(false),
    [consent, agree] = useState(false),
    [drag, setDrag] = useState(false),
    [seq, jump] = useState(1),
    [part, setPart] = useState<any>(),
    [draft, edit] = useState(""),
    [open, setOpen] = useState(!db.volumes.length && !volumeId),
    [problem, fail] = useState("");
  const active = db.volumes.find((x) => x.id === volumeId);
  const ref = useRef<HTMLInputElement>(null);
  const path = "volumes/" + volumeId + "/sections/" + seq;
  const dirty = part && draft !== (part.result?.translation ?? part.source);
  const readable = active && active.total >= seq;
  const completed = active && active.finished >= seq;
  function showPart(p) {
    setPart(p);
    edit(p.result?.translation ?? p.source);
  }
  useEffect(() => {
    let current = true;
    setPart(null);
    if (readable)
      api(path)
        .then((p) => {
          if (current) showPart(p);
        })
        .catch((e) => msg(e.message));
    return () => {
      current = false;
    };
  }, [path, readable, completed, active?.total]);
  function select(f) {
    if (!f) return;
    fail("");
    if (
      !/\.(pdf|docx|txt|epub)$/i.test(f.name) ||
      f.size > 100 * 1024 ** 2 ||
      !f.size
    ) {
      choose(undefined);
      return fail(tv.invalidFileErr);
    }
    choose(f);
  }
  async function act(fn) {
    wait(true);
    fail("");
    try {
      await fn();
      await load();
    } catch (e) {
      fail(e.message);
      msg(e.message);
    } finally {
      wait(false);
    }
  }
  function move(n) {
    if (!dirty || confirm(tv.leaveConfirm)) jump(Number(n));
  }
  function view(id) {
    bind(null);
    focusVolume(id);
    jump(1);
    setOpen(false);
    fail("");
    window.scrollTo(0, 0);
  }
  async function start() {
    if (!file) return fail(tv.pickBookErr);
    if (me.provider === "external" && !consent) return fail(tv.consentErr);
    await act(async () => {
      let form = new FormData();
      form.append("file_in", file);
      form.append(
        "options",
        JSON.stringify({
          source_lang: source,
          book_ids: books,
          use_style_memory: useStyle,
          christian_theology: faith,
          top_k: k,
          style_mode: tone,
          book_goal: goal,
          consent,
        }),
      );
      const r = await api("volumes", form);
      choose(undefined);
      setGoal("");
      agree(false);
      view(r.id);
      msg(tv.addedMsg);
    });
  }
  function save(approve = false) {
    act(async () => {
      let p = await api(path, { text: draft, approve }, "PATCH");
      showPart(p);
      msg(approve ? tv.approvedSectionMsg : tv.savedEditMsg);
    });
  }
  const controls = (v) => (
    <div className="row vcontrols">
      {v.status != "done" && (
        <button
          disabled={
            busy || v.status === "pausing" || (!!dirty && v.id === volumeId)
          }
          className="control"
          onClick={() =>
            act(() =>
              api(
                "volumes/" + v.id + (running(v.status) ? "/pause" : "/resume"),
                {},
              ),
            )
          }
        >
          {running(v.status) ? (
            <>
              <Pause size={16} />
              {tv.pause}
            </>
          ) : (
            <>
              <Play size={16} />
              {v.status === "review" ? tv.approveStart : tv.resume}
            </>
          )}
        </button>
      )}
      {v.status === "done" &&
        ["docx", "txt", "json"].map((f) => (
          <a
            key={f}
            className="control"
            href={"/api/v1/volumes/" + v.id + "/export?format=" + f}
            download
            onClick={(e) => {
              e.preventDefault();
              downloadFile(e.currentTarget.href).catch((e) => msg(e.message));
            }}
          >
            <Download size={16} />
            {f.toUpperCase()}
          </a>
        ))}
      {!running(v.status) && (
        <button
          title={tv.deleteBook}
          className="icon"
          disabled={busy}
          onClick={() => {
            if (confirm(tv.confirmDelete))
              act(async () => {
                await api("volumes/" + v.id, undefined, "DELETE");
                if (volumeId === v.id) view("");
              });
          }}
        >
          <Trash2 size={17} />
        </button>
      )}
    </div>
  );
  function status(v) {
    return (
      <div className="vstatus">
        <div className="row">
          <span>
            {v.total
              ? tv.progressText(
                  v.finished,
                  v.total,
                  v.words.toLocaleString("en"),
                )
              : running(v.status)
                ? tv.extracting
                : tv.extract}
          </span>
          <span className="spacer" />
          <b>
            {labels[v.status]} · {v.progress}%
          </b>
        </div>
        <progress value={v.progress} max={100} />
        {v.error && <p className="error">{v.error}</p>}
        {v.status === "review" && <p className="warn">{tv.ocrWarn}</p>}
      </div>
    );
  }
  return (
    <div className="volumes">
      <div className="row">
        <h2>{active ? tv.headingReview : tv.headingCreate}</h2>
        <div className="spacer" />
        {active ? (
          <button className="control" onClick={() => view("")}>
            {tv.allBooksBtn} <ChevronLeft size={16} />
          </button>
        ) : (
          db.volumes.length > 0 && (
            <button className="control" onClick={() => setOpen(!open)}>
              {open ? <X size={16} /> : <Plus size={16} />}
              {open ? tv.close : tv.newBook}
            </button>
          )
        )}
      </div>
      {problem && <p className="error">{problem}</p>}
      {!active && open && (
        <section className="panel vupload">
          <div
            className={"vdrop " + (drag ? "drag" : "")}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              select(e.dataTransfer.files[0]);
            }}
          >
            <img alt="" src="/volumes.webp" />
            <h3>{file ? file.name : tv.dropBook}</h3>
            <small dir="ltr">
              {file
                ? (file.size / 1024 / 1024).toFixed(2) + " MB"
                : "PDF · EPUB · DOCX · TXT  |  100 MB"}
            </small>
            <input
              type="file"
              ref={ref}
              hidden
              accept=".pdf,.docx,.epub,.txt"
              onChange={(e) => select(e.target.files?.[0])}
            />
            <button className="control" onClick={() => ref.current.click()}>
              <UploadCloud size={18} />
              {file ? tv.changeFile : tv.chooseBook}
            </button>
          </div>
          <div className="voptions">
            <h3>{tv.settingsTitle}</h3>
            <div className="vgrid">
              <label>
                {tv.bookLang}
                <select
                  value={source}
                  onChange={(e) => setSource(e.target.value)}
                >
                  <option value="en">{tr.editor.en}</option>
                  <option value="es">{tr.editor.es}</option>
                </select>
              </label>
              <label>
                {tv.style}
                <select value={tone} onChange={(e) => setTone(e.target.value)}>
                  {styles.map((s) => (
                    <option key={s} value={s}>
                      {tr.styles[s] || s}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <TheologySwitch
              enabled={faith}
              change={setFaith}
              uiLang={uiLang}
            />
            <label>
              {tv.arabicRefs}
              <select
                value={
                  books === null ? "all" : books.length ? "selected" : "none"
                }
                onChange={(e) =>
                  setBooks(
                    e.target.value == "all"
                      ? null
                      : e.target.value == "none"
                        ? []
                        : db.books
                            .filter((b) => b.style_memory)
                            .map((x) => x.id),
                  )
                }
              >
                <option value="all">{tr.editor.allLibrary}</option>
                <option value="none">{tr.editor.noRefs}</option>
                {db.books.some((b) => b.style_memory) && (
                  <option value="selected">{tv.selectFromLib}</option>
                )}
              </select>
            </label>
            {books?.length > 0 && (
              <div className="bookchecks">
                {db.books
                  .filter((b) => b.style_memory)
                  .map((b) => (
                    <label key={b.id}>
                      <input
                        type="checkbox"
                        checked={books.includes(b.id)}
                        onChange={(e) =>
                          setBooks(
                            e.target.checked
                              ? [...books, b.id]
                              : books.filter((id) => id !== b.id),
                          )
                        }
                      />
                      {b.title}
                    </label>
                  ))}
              </div>
            )}
            {(books === null || books.length > 0) && db.books.length > 0 && (
              <label>
                {tv.chunksPerReq(k)}
                <input
                  type="range"
                  min="1"
                  max="25"
                  value={k}
                  onChange={(e) => setK(+e.target.value)}
                />
              </label>
            )}
            <label>
              {tv.goalLabel}
              <textarea
                rows={2}
                placeholder={tv.goalPlaceholder}
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
              />
            </label>
            <StyleLink
              library={db.books}
              ids={books}
              enabled={useStyle}
              toggle={enableStyle}
              go={go}
              uiLang={uiLang}
            />
            {!me.email && <small>{tv.guestWarn}</small>}
            <small>{tv.batchInfo}</small>
            {me.provider === "external" && (
              <label>
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => agree(e.target.checked)}
                />{" "}
                {tv.externalConsent}
              </label>
            )}
            <button
              className="primary"
              disabled={
                busy || !file || (me.provider === "external" && !consent)
              }
              onClick={start}
            >
              {busy ? (
                <LoaderCircle className="spin" />
              ) : (
                <Sparkles size={19} />
              )}
              {tv.startBtn}
            </button>
          </div>
        </section>
      )}
      {active ? (
        <>
          <section className="panel">
            <h3 dir="auto">{active.title}</h3>
            <small>
              {active.options.source_lang === "en"
                ? tr.editor.en
                : tr.editor.es}{" "}
              ← {tr.editor.arTarget} ·{" "}
              {tr.styles[active.options.style_mode] || active.options.style_mode}{" "}
              · {active.ext.toUpperCase()}
              {active.options.christian_theology ? ` · ${tv.theologyTag}` : ""}
            </small>
            <StyleLink
              library={db.books}
              ids={active.options.book_ids}
              enabled={active.options.use_style_memory !== false}
              uiLang={uiLang}
            />
            {status(active)}
            {!binding && controls(active)}
            {["paused", "review", "failed"].includes(active.status) &&
              (!binding ? (
                <button
                  className="inline"
                  onClick={() =>
                    bind({
                      book_ids: db.books
                        .filter(
                          (b) =>
                            b.style_memory &&
                            (!active.options.book_ids ||
                              active.options.book_ids.includes(b.id)),
                        )
                        .map((b) => b.id),
                      use_style_memory:
                        active.options.use_style_memory !== false,
                      christian_theology: !!active.options.christian_theology,
                      book_goal: active.options.book_goal || "",
                    })
                  }
                >
                  <Link2 size={16} />
                  {tv.relinkBtn}
                </button>
              ) : (
                <div className="stylerow">
                  <small>{tv.relinkHint}</small>
                  {db.books
                    .filter((b) => b.style_memory)
                    .map((b) => (
                      <label key={b.id} style={{ display: "block" }}>
                        <input
                          type="checkbox"
                          checked={binding.book_ids.includes(b.id)}
                          onChange={(e) =>
                            bind({
                              ...binding,
                              book_ids: e.target.checked
                                ? [...binding.book_ids, b.id]
                                : binding.book_ids.filter((id) => id !== b.id),
                            })
                          }
                        />
                        {b.title}
                      </label>
                    ))}
                  <TheologySwitch
                    enabled={binding.christian_theology}
                    change={(v) => bind({ ...binding, christian_theology: v })}
                    uiLang={uiLang}
                  />
                  <label style={{ display: "block", marginTop: 8 }}>
                    {tv.goalLabel}
                    <textarea
                      rows={2}
                      value={binding.book_goal || ""}
                      onChange={(e) =>
                        bind({ ...binding, book_goal: e.target.value })
                      }
                    />
                  </label>
                  <StyleLink
                    library={db.books}
                    ids={binding.book_ids}
                    enabled={binding.use_style_memory}
                    toggle={(value) =>
                      bind({ ...binding, use_style_memory: value })
                    }
                    uiLang={uiLang}
                  />
                  <div className="row">
                    <button
                      className="primary"
                      disabled={busy}
                      onClick={() =>
                        act(async () => {
                          if (
                            me.provider === "external" &&
                            !confirm(tv.relinkConfirm)
                          )
                            return;
                          await api(
                            "volumes/" + active.id + "/memory",
                            { ...binding, consent: me.provider === "external" },
                            "PATCH",
                          );
                          bind(null);
                          msg(tv.relinkSaved);
                        })
                      }
                    >
                      {tv.saveLink}
                    </button>
                    <button className="control" onClick={() => bind(null)}>
                      {tv.cancel}
                    </button>
                  </div>
                </div>
              ))}
          </section>
          {part && (
            <section className="panel">
              <div className="row vnav">
                <button
                  className="icon"
                  title={tv.prev}
                  disabled={seq <= 1 || busy}
                  onClick={() => move(seq - 1)}
                >
                  <ChevronRight />
                </button>
                <select
                  aria-label={tv.selectSection}
                  value={seq}
                  onChange={(e) => move(e.target.value)}
                >
                  {Array.from({ length: active.total }, (_, n) => (
                    <option key={n} value={n + 1}>
                      {tv.sectionOpt(n + 1, n < active.finished)}
                    </option>
                  ))}
                </select>
                <button
                  className="icon"
                  title={tv.next}
                  disabled={seq >= active.total || busy}
                  onClick={() => move(seq + 1)}
                >
                  <ChevronLeft />
                </button>
                <div className="spacer" />
                {active.ext === "pdf" && <small>{tv.pageNum(part.page)}</small>}
                <small dir="auto">{part.chapter}</small>
                {part.confidence !== null && (
                  <small>{tv.ocrScore(part.confidence)}</small>
                )}
              </div>
              {active.ext === "pdf" && (
                <details key={part.page} className="vscan">
                  <summary>{tv.viewOriginalPage}</summary>
                  <Preview
                    src={`/api/v1/volumes/${volumeId}/page/${part.page}`}
                    loading="lazy"
                    alt={tv.viewOriginalPage}
                  />
                </details>
              )}
              <div className="vgrid vreader">
                <div>
                  <b>{tv.originalText}</b>
                  <textarea
                    dir="ltr"
                    readOnly={!!part.result || running(active.status)}
                    value={part.result ? part.source : draft}
                    onChange={(e) => edit(e.target.value)}
                  />
                </div>
                <div>
                  <b>
                    {part.result?.approved
                      ? tv.approvedTrans
                      : tv.arabicTrans}
                  </b>
                  <textarea
                    dir="rtl"
                    readOnly={!part.result}
                    placeholder={tv.transPlaceholder}
                    value={part.result ? draft : ""}
                    onChange={(e) => edit(e.target.value)}
                  />
                </div>
              </div>
              <div className="row vcontrols">
                {(part.result || !running(active.status)) && (
                  <button
                    className="control"
                    disabled={!dirty || busy}
                    onClick={() => save()}
                  >
                    {tv.saveEdit}
                  </button>
                )}
                {part.result && (
                  <button
                    disabled={busy}
                    className="primary"
                    onClick={() => save(true)}
                  >
                    <Check size={16} />
                    {tv.approveInMemory}
                  </button>
                )}
              </div>
              {part.result && (
                <>
                  <small>
                    {part.result.model} ·{" "}
                    {tr.review.chunksCount(part.result.retrieved_chunks.length)}
                  </small>
                  {part.result.notes.map((n, i) => (
                    <p key={i} className="warn">
                      {n}
                    </p>
                  ))}
                  {Object.entries(part.result.glossary_used).map(([s, t]) => (
                    <p key={s}>
                      {tv.termUsed}: {s} ← {String(t)}
                    </p>
                  ))}
                  <TheologyReview
                    key={path}
                    result={part.result}
                    {...{ api, load, msg }}
                    uiLang={uiLang}
                  />
                  {part.result.style_memory && (
                    <section className="stylelink">
                      <b>{tv.sentGuide}</b>
                      <small>
                        {part.result.style_memory.sources
                          .map((x) => x.title)
                          .join("، ")}
                      </small>
                      <small>
                        {part.result.style_memory.cadence}{" "}
                        {part.result.style_memory.average_words &&
                          `· ${tr.review.avgWords(part.result.style_memory.average_words)}`}
                      </small>
                      {part.result.style_memory.phrases?.length > 0 && (
                        <small>
                          {tv.phrasesLabel}:{" "}
                          {part.result.style_memory.phrases.join(" · ")}
                        </small>
                      )}
                      {part.result.style_memory.patterns.map((p) => (
                        <div className="stylerow" key={p.form}>
                          <b>
                            {p.kind}: {p.form}
                          </b>
                          <small>
                            {p.title} · {tv.occurrences(p.page, p.count)}
                          </small>
                        </div>
                      ))}
                    </section>
                  )}
                  {part.result.model === "TM" && <small>{tv.tmDirect}</small>}
                  {referenceList(part.result.retrieved_chunks)}
                </>
              )}
            </section>
          )}
        </>
      ) : (
        <>
          <h3>{tv.projectsTitle}</h3>
          {db.volumes.length === 0 ? (
            <div className="panel row">
              <BookMarked size={22} />
              {tv.projectsEmpty}
            </div>
          ) : (
            db.volumes.map((v) => (
              <section className="panel" key={v.id}>
                <div className="row">
                  <FileText size={20} />
                  <b className="spacer" dir="auto">
                    {v.title}
                  </b>
                  <button className="control" onClick={() => view(v.id)}>
                    <BookOpen size={16} />
                    {tv.openBook}
                  </button>
                </div>
                {status(v)}
                {controls(v)}
              </section>
            ))
          )}
        </>
      )}
    </div>
  );
}
