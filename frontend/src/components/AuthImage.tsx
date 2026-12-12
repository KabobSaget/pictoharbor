import { useEffect, useRef, useState } from "react";

import type { Api } from "../api";

/** Loads a protected image only when it scrolls into view, and frees it afterwards. */
export function AuthImage({ api, assetId, alt }: { api: Api; assetId: string; alt: string }) {
  const holder = useRef<HTMLDivElement>(null);
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const node = holder.current;
    if (!node) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    const load = () => {
      api
        .imageUrl(assetId)
        .then((url) => {
          if (cancelled) URL.revokeObjectURL(url);
          else {
            objectUrl = url;
            setSrc(url);
          }
        })
        .catch(() => !cancelled && setFailed(true));
    };
    if (typeof IntersectionObserver === "undefined") {
      load();
    } else {
      const observer = new IntersectionObserver((entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          observer.disconnect();
          load();
        }
      });
      observer.observe(node);
      return () => {
        cancelled = true;
        observer.disconnect();
        if (objectUrl) URL.revokeObjectURL(objectUrl);
      };
    }
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [api, assetId]);

  return (
    <div className="thumb" ref={holder}>
      {src && <img src={src} alt={alt} />}
      {failed && <span className="muted">Preview unavailable</span>}
    </div>
  );
}
