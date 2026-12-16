import React, { useState } from "react";
import { BookOpenText, Check, BookmarkPlus } from "lucide-react";
import { I18N, UiLang } from "./i18n";
import "./theology.css";

export function TheologySwitch({
  enabled,
  change,
  disabled = false,
  compact = false,
  uiLang = "ar" as UiLang,
}) {
  const tr = I18N[uiLang].theology;
  return (
    <button
      type="button"
      role="switch"
      aria-checked={enabled}
      aria-label={tr.title}
      disabled={disabled}
      title={tr.tooltip}
      className={"control theologyToggle " + (compact ? "brief" : "")}
      onClick={() => change(!enabled)}
    >
      <BookOpenText size={18} />
      <span>
        {tr.title}
        {!compact && <small>{tr.sub}</small>}
      </span>
      <i />
    </button>
  );
}

export function TheologyReview({
  result,
  api,
  load,
  msg,
  uiLang = "ar" as UiLang,
}) {
  const [key, pick] = useState(""),
    [value, set] = useState(""),
    [busy, wait] = useState(false);
  const tr = I18N[uiLang].theology;
  const hints = result.theology;
  if (!hints) return null;
  async function approve() {
    if (!value.trim() || !confirm(tr.confirmSave)) return;
    wait(true);
    try {
      await api("glossary", {
        source: key,
        target: value.trim(),
        lang: result.source_lang,
      });
      await load();
      pick("");
      msg(tr.savedToast);
    } catch (e) {
      msg(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="faithReview">
      <div className="row">
        <BookOpenText size={20} />
        <b>{tr.sectionTitle}</b>
      </div>
      {hints.citations.length > 0 && (
        <div className="faithRefs">
          {hints.citations.map((r, i) => (
            <div key={i}>
              <bdi dir="ltr">{r.source}</bdi> ← <bdi dir="rtl">{r.target}</bdi>
            </div>
          ))}
        </div>
      )}
      {hints.terms.map((r, i) => (
        <div className="faithRow" key={i}>
          <div className="row">
            <strong dir="ltr">{r.source}</strong>
            <span>←</span>
            <strong>{r.target || tr.needsReview}</strong>
            <div className="spacer" />
            <button
              className="icon"
              aria-label={tr.setTermAria(r.source)}
              title={tr.setTermTitle}
              onClick={() => {
                pick(key === r.source ? "" : r.source);
                set(r.target || "");
              }}
            >
              <BookmarkPlus size={18} />
            </button>
          </div>
          <small>
            {r.origin} · {r.reason}
          </small>
          {key === r.source && (
            <div className="row saveFaith">
              <input
                aria-label={tr.arabicPlaceholder}
                placeholder={tr.arabicPlaceholder}
                value={value}
                onChange={(e) => set(e.target.value)}
              />
              <button
                className="control"
                disabled={!value.trim() || busy}
                onClick={approve}
              >
                <Check size={17} />
                {tr.saveGlossary}
              </button>
            </div>
          )}
        </div>
      ))}
      <small>
        {!hints.terms.length && !hints.citations.length ? tr.emptyHint : ""}
        {tr.disclaimer}
      </small>
    </section>
  );
}
