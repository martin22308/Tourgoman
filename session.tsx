import React, { useEffect, useState } from "react";
let guest = "";
try {
  guest = sessionStorage.getItem("tj-guest") || "";
} catch {}
export function newGuest() {
  guest = Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
  try {
    sessionStorage.setItem("tj-guest", guest);
  } catch {}
}
export function guestHeaders(): Record<string, string> {
  return guest ? { "x-guest": guest } : {};
}
export async function downloadFile(url: string) {
  const res = await fetch(url, { headers: guestHeaders() });
  if (!res.ok) throw Error("تعذّر تنزيل الملف");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download =
    "tarjuman." + new URL(url, location.href).searchParams.get("format");
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
export function Preview({ src, ...props }) {
  const [url, show] = useState("");
  useEffect(() => {
    let live = true,
      blob = "";
    if (guest)
      fetch(src, { headers: guestHeaders() })
        .then((r) => {
          if (!r.ok) throw Error();
          return r.blob();
        })
        .then((b) => {
          if (live) {
            blob = URL.createObjectURL(b);
            show(blob);
          }
        })
        .catch(() => {});
    return () => {
      live = false;
      if (blob) URL.revokeObjectURL(blob);
    };
  }, [src]);
  return <img {...props} src={guest ? url || undefined : src} />;
}
